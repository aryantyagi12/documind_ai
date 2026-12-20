
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import re
import unicodedata

from app.core.config import GEMINI_MAX_CONCURRENCY
from app.services.gemini_extractor import GeminiExtractor

_WHITESPACE_RE = re.compile(r"\s+")
_LINE_WRAP_HYPHEN_RE = re.compile(r"([A-Za-z])-\s*\n\s*([A-Za-z])")
_NON_WORD_RE = re.compile(r"[^\w\s]")
_ORDINAL_RE = re.compile(r"\b(\d{1,2})(st|nd|rd|th)\b", re.IGNORECASE)

_PLACEHOLDER_VALUES = {
    "none",
    "null",
    "n/a",
    "na",
    "unknown",
    "not specified",
    "not found",
    "tbd",
    "effective date",
    "agreement date",
    "expiration date",
    "governing law",
    "parties",
}

_PARTY_STOPWORDS = {"and", "or", "the", "of", "a", "an", "as", "by", "between"}

_DATE_FORMATS = (
    "%B %d %Y",
    "%b %d %Y",
    "%d %B %Y",
    "%d %b %Y",
    "%m/%d/%Y",
    "%Y-%m-%d",
)


def _normalize_quotes_and_dashes(text: str) -> str:
    """Normalize unicode ligatures, smart quotes, dashes, and line-wrap hyphens."""
    text = unicodedata.normalize("NFKC", text)
    text = (
        text.replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u201e", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201a", "'")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u2212", "-")
        .replace("\u00ad", "")
    )
    text = _LINE_WRAP_HYPHEN_RE.sub(r"\1\2", text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def _relax_punctuation(text: str) -> str:
    """Strip non-word punctuation for fallback matching of PDF encoding artifacts."""
    return _WHITESPACE_RE.sub(" ", _NON_WORD_RE.sub(" ", text.casefold())).strip()


def _is_placeholder_value(value: str) -> bool:
    cleaned = _WHITESPACE_RE.sub(" ", value).strip().casefold()
    return not cleaned or cleaned in _PLACEHOLDER_VALUES


def _canonical_date_key(value: str) -> str:
    cleaned = _ORDINAL_RE.sub(r"\1", value)
    cleaned = re.sub(r"\b(day of|this)\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = _NON_WORD_RE.sub(" ", cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return cleaned.casefold()


def _canonical_governing_law_key(value: str) -> str:
    cleaned = _NON_WORD_RE.sub(" ", value.casefold())
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    cleaned = re.sub(
        r"^(?:the\s+)?(?:laws\s+of\s+(?:the\s+)?)?(?:state\s+of\s+|commonwealth\s+of\s+)?",
        "",
        cleaned,
    ).strip()
    return cleaned or value.casefold().strip()


def _party_tokens(value: str) -> set[str]:
    normalized = _NON_WORD_RE.sub(" ", unicodedata.normalize("NFKC", value).casefold())
    return {
        tok
        for tok in normalized.split()
        if len(tok) >= 2 and tok not in _PARTY_STOPWORDS
    }


def _canonical_field_key(field_name: str, value: str) -> str:
    if field_name in {"agreement_date", "effective_date"}:
        return _canonical_date_key(value)
    if field_name == "governing_law":
        return _canonical_governing_law_key(value)
    if field_name == "parties":
        tokens = sorted(_party_tokens(value))
        return " ".join(tokens) if tokens else value.casefold().strip()
    return _WHITESPACE_RE.sub(" ", value).strip().casefold()


class ContractExtractor:

    def __init__(self, max_workers: int | None = None):
        self.gemini = GeminiExtractor()
        self.max_workers = (
            GEMINI_MAX_CONCURRENCY if max_workers is None else max(1, max_workers)
        )

    def normalize_text(self, text: str) -> str:
        """Normalize whitespace, unicode ligatures, quotes, dashes, and line-wrap hyphens."""
        return _normalize_quotes_and_dashes(text)

    def validate_evidence(self, evidence: str, source_text: str) -> bool:
        """Check whether the evidence exists in the original source text."""
        if not evidence:
            return False

        normalized_evidence = self.normalize_text(evidence)
        normalized_source = self.normalize_text(source_text)
        if normalized_evidence in normalized_source:
            return True

        # Fallback for PDF encoding glitches (e.g. smart quotes decoded as '?') on multi-word snippets.
        relaxed_evidence = _relax_punctuation(normalized_evidence)
        if len(relaxed_evidence.split()) >= 4:
            return relaxed_evidence in _relax_punctuation(normalized_source)

        return False

    def _build_normalized_pages(
        self, chunk: dict
    ) -> tuple[list[tuple[int, str, str]], str, str]:
        """Pre-normalize chunk page texts once for reuse across all extracted fields."""
        normalized_pages = []
        for page_no, page_text in chunk.get("page_texts", []):
            norm = self.normalize_text(page_text)
            normalized_pages.append((page_no, norm, _relax_punctuation(norm)))

        norm_full = self.normalize_text(chunk["text"])
        return normalized_pages, norm_full, _relax_punctuation(norm_full)

    def _resolve_evidence_page(
        self,
        evidence: str,
        chunk: dict,
        normalized_pages: list[tuple[int, str, str]] | None = None,
        normalized_full: str | None = None,
        relaxed_full: str | None = None,
    ) -> int | None:
        """
        Validate evidence against the chunk and return the exact page number
        where the evidence appears (or None if not found).
        """
        if not evidence:
            return None

        normalized_evidence = self.normalize_text(evidence)
        relaxed_evidence = _relax_punctuation(normalized_evidence)
        allow_relaxed = len(relaxed_evidence.split()) >= 4

        pages = (
            normalized_pages
            if normalized_pages is not None
            else [
                (page_no, norm := self.normalize_text(page_text), _relax_punctuation(norm))
                for page_no, page_text in chunk.get("page_texts", [])
            ]
        )

        for page_no, norm_page_text, _relaxed_page in pages:
            if normalized_evidence in norm_page_text:
                return page_no

        if allow_relaxed:
            for page_no, _norm_page, relaxed_page in pages:
                if relaxed_evidence in relaxed_page:
                    return page_no

        full_text = (
            normalized_full
            if normalized_full is not None
            else self.normalize_text(chunk["text"])
        )
        if normalized_evidence in full_text:
            return chunk["page_number"]

        if allow_relaxed:
            full_relaxed = (
                relaxed_full
                if relaxed_full is not None
                else _relax_punctuation(full_text)
            )
            if relaxed_evidence in full_relaxed:
                return chunk["page_number"]

        return None

    def _consolidate_candidates(
        self, field_name: str, field_candidates: list[dict]
    ) -> list[dict]:
        """Deduplicate candidates semantically and prune redundant later-page party echoes."""
        unique_candidates: dict[str, dict] = {}

        for candidate in field_candidates:
            key = _canonical_field_key(field_name, candidate["value"])
            existing = unique_candidates.get(key)
            if existing is None or (
                candidate["page_number"] == existing["page_number"]
                and len(candidate["value"]) > len(existing["value"])
            ):
                unique_candidates[key] = candidate

        deduped = list(unique_candidates.values())

        if field_name == "parties" and len(deduped) > 1:
            earliest_page = min(c["page_number"] for c in deduped)
            early_token_sets = [
                _party_tokens(c["value"])
                for c in deduped
                if c["page_number"] == earliest_page
            ]
            filtered = []
            for candidate in deduped:
                if candidate["page_number"] > earliest_page:
                    tokens = _party_tokens(candidate["value"])
                    if tokens and any(
                        tokens.issubset(early_tokens)
                        for early_tokens in early_token_sets
                    ):
                        continue
                filtered.append(candidate)
            if filtered:
                deduped = filtered

        return deduped

    def _process_chunk(self, chunk: dict) -> tuple[dict, object | None, Exception | None]:
        print(
            f"Processing chunk {chunk['chunk_number']} "
            f"from page {chunk['page_number']}"
        )
        try:
            return chunk, self.gemini.extract_from_chunk(chunk), None
        except Exception as error:
            return chunk, None, error

    def extract_all_chunks(self, chunks: list) -> dict:
        field_names = [
            "parties",
            "agreement_date",
            "effective_date",
            "expiration_date",
            "governing_law",
        ]

        candidates = {field: [] for field in field_names}
        validation_errors = []
        successful_chunks = 0
        failed_chunks = 0

        if chunks:
            worker_count = min(self.max_workers, len(chunks))
            if worker_count == 1:
                chunk_results = [self._process_chunk(chunk) for chunk in chunks]
            else:
                with ThreadPoolExecutor(max_workers=worker_count) as executor:
                    # executor.map preserves input chunk order for deterministic results.
                    chunk_results = list(executor.map(self._process_chunk, chunks))
        else:
            chunk_results = []

        for chunk, result, error in chunk_results:
            if error is not None:
                failed_chunks += 1
                validation_errors.append({
                    "chunk_number": chunk["chunk_number"],
                    "page_number": chunk["page_number"],
                    "error": str(error),
                })
                continue

            successful_chunks += 1
            result_data = result.model_dump()
            normalized_pages, normalized_full, relaxed_full = (
                self._build_normalized_pages(chunk)
            )

            for field_name in field_names:
                raw_items = result_data.get(field_name) or []
                if isinstance(raw_items, dict):
                    raw_items = [raw_items]

                for extracted in raw_items:
                    value = (extracted.get("value") or "").strip()
                    evidence = extracted.get("evidence")

                    if not value or _is_placeholder_value(value):
                        continue

                    matched_page = self._resolve_evidence_page(
                        evidence,
                        chunk,
                        normalized_pages=normalized_pages,
                        normalized_full=normalized_full,
                        relaxed_full=relaxed_full,
                    )
                    if matched_page is None:
                        validation_errors.append({
                            "field": field_name,
                            "chunk_number": chunk["chunk_number"],
                            "page_number": chunk["page_number"],
                            "error": "Evidence not found in source text",
                        })
                        continue

                    candidates[field_name].append({
                        "value": value,
                        "evidence": evidence,
                        "page_number": matched_page,
                        "chunk_number": chunk["chunk_number"],
                    })

        final_result = {}
        for field_name, field_candidates in candidates.items():
            deduped = self._consolidate_candidates(field_name, field_candidates)
            if len(deduped) == 0:
                final_result[field_name] = {
                    "status": "not_found",
                    "candidates": [],
                }
            elif len(deduped) == 1:
                final_result[field_name] = {
                    "status": "extracted",
                    "result": deduped[0],
                }
            else:
                final_result[field_name] = {
                    "status": "needs_review",
                    "candidates": deduped,
                }

        return {
            "fields": final_result,
            "validation_errors": validation_errors,
            "total_chunks_attempted": len(chunks),
            "successful_chunks": successful_chunks,
            "failed_chunks": failed_chunks,
        }
