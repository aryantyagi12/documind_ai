
from collections import deque
import random
import re
import threading
import time
from google.genai import types
import httpx

from app.core.config import (
    client,
    GEMINI_MODEL,
    GEMINI_MIN_INTERVAL,
    GEMINI_RPM_LIMIT,
)
from app.schemas.extraction import ContractExtraction

SYSTEM_INSTRUCTION = """You are an expert commercial contract information extraction system.

Extract these five fields as lists of supported items (return [] when a field is not supported in the provided text):
1. parties
2. agreement_date
3. effective_date
4. expiration_date
5. governing_law

RULES:
1. Use only the provided contract text. Never invent information. Return [] when unsupported.
2. Evidence must be copied verbatim from the source text.
3. Use the supplied PDF page number.
4. AGREEMENT DATE: The date THIS agreement was entered into, signed, or executed (including partially blank execution date templates if explicitly written as the agreement date). Do NOT treat "Last Updated", "Last Revised", amendment dates, or dates of prior/referenced agreements (e.g., an "Original Agreement") as this agreement's date. Do not confuse agreement date and effective date.
5. EFFECTIVE DATE: Extract explicit effective dates, event-based commencement dates (e.g., delivery of goods, completion of installation, receipt of payment, signing), or clauses stating the agreement becomes effective immediately. Do NOT extract bare placeholder labels like "Effective Date" without an actual date, condition, or effective clause.
6. EXPIRATION DATE: Extract every distinct fixed calendar expiration date, defined contractual duration (e.g., a term of five years, ten years, renewal term, or period starting on an event), unlimited/perpetual/indefinite duration, event-based end condition (expiration of another agreement/license/operating term or completion of an event), or termination condition only when it defines when the natural contractual term ends. Do not confuse early termination rights with natural expiration, and do not calculate dates unless explicitly supported.
7. GOVERNING LAW: Extract only from explicit governing-law / choice-of-law / construction clauses specifying which state or country's laws govern or interpret the agreement. Do NOT extract incidental mentions of states/places (such as addresses, store rules, or program terms).
8. PARTIES: Identify contracting parties from the introductory paragraph, agreement opening statement, explicitly labelled parties section, or signature block (only if not already defined in the intro). Do not extract parties merely because names or short aliases appear in body clauses (such as termination, indemnification, or payment). Preserve exact legal entity names; if a party is identified only as "you" or "Affiliate", preserve that generic description. Do not return the same parties in different orders as separate candidates."""


class SynchronizedRateLimiter:
    """Thread-safe rate limiter that atomically reserves send slots under a lock."""

    def __init__(self, min_interval: float = 0.5, rpm_limit: int = 12):
        self.min_interval = max(0.0, min_interval)
        self.rpm_limit = max(0, rpm_limit)
        self._lock = threading.Lock()
        self._next_allowed_time = 0.0
        self._cooldown_until = 0.0
        self._request_times: deque[float] = deque()

    def acquire(self) -> float:
        """Reserve the next valid send timestamp and sleep outside the lock until ready."""
        with self._lock:
            now = time.monotonic()
            send_at = max(now, self._next_allowed_time, self._cooldown_until)

            if self.rpm_limit > 0:
                window_start = send_at - 60.0
                while self._request_times and self._request_times[0] <= window_start:
                    self._request_times.popleft()

                if len(self._request_times) >= self.rpm_limit:
                    send_at = max(send_at, self._request_times[0] + 60.0)
                    window_start = send_at - 60.0
                    while self._request_times and self._request_times[0] <= window_start:
                        self._request_times.popleft()

                self._request_times.append(send_at)

            if self.min_interval > 0:
                self._next_allowed_time = send_at + self.min_interval

        delay = send_at - time.monotonic()
        if delay > 0:
            time.sleep(delay)

        return send_at

    def trigger_cooldown(self, seconds: float):
        """Push all threads' next allowed request forward after a 429/503 response."""
        if seconds <= 0:
            return
        with self._lock:
            target = time.monotonic() + seconds
            if target > self._cooldown_until:
                self._cooldown_until = target


_DEFAULT_RATE_LIMITER = SynchronizedRateLimiter(
    min_interval=GEMINI_MIN_INTERVAL,
    rpm_limit=GEMINI_RPM_LIMIT,
)


_PERMANENT_STATUS_CODES = {400, 401, 403, 404}
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
_PERMANENT_ERROR_PATTERN = re.compile(
    r"\b(?:400|401|403|404)\b|INVALID_ARGUMENT|UNAUTHENTICATED|PERMISSION_DENIED|NOT_FOUND|API KEY NOT VALID|API_KEY_INVALID",
    re.IGNORECASE,
)
_RETRYABLE_ERROR_PATTERN = re.compile(
    r"\b(?:429|500|502|503|504)\b|RESOURCE_EXHAUSTED|UNAVAILABLE|INTERNAL|DEADLINE_EXCEEDED|BAD_GATEWAY|TIMEOUT|TIMED OUT|CONNECTION",
    re.IGNORECASE,
)


def _is_retryable_error(error: Exception) -> bool:
    """Return True only for temporary Gemini API/network errors, never permanent ones."""
    if isinstance(error, (TimeoutError, ConnectionError, httpx.TransportError)):
        return True

    status_code = getattr(error, "code", None)
    if isinstance(status_code, int):
        if status_code in _PERMANENT_STATUS_CODES:
            return False
        if status_code in _RETRYABLE_STATUS_CODES:
            return True

    error_message = str(error)
    if _PERMANENT_ERROR_PATTERN.search(error_message):
        return False

    return bool(_RETRYABLE_ERROR_PATTERN.search(error_message))


def _extract_retry_delay_seconds(error_text: str) -> float | None:
    """Parse server-suggested retry delay (e.g. 'retry in 4.2s' or 'retryDelay': '5s')."""
    match = re.search(
        r"retry(?:\s+in\s+|Delay['\":\s]+)(\d+(?:\.\d+)?)\s*s",
        error_text,
        re.IGNORECASE,
    )
    return float(match.group(1)) if match else None


class GeminiExtractor:

    def __init__(
        self,
        min_interval: float | None = None,
        rpm_limit: int | None = None,
    ):
        self.client = client
        self.model = GEMINI_MODEL
        if min_interval is None and rpm_limit is None:
            self._rate_limiter = _DEFAULT_RATE_LIMITER
        else:
            self._rate_limiter = SynchronizedRateLimiter(
                min_interval=(
                    GEMINI_MIN_INTERVAL if min_interval is None else min_interval
                ),
                rpm_limit=(
                    GEMINI_RPM_LIMIT if rpm_limit is None else rpm_limit
                ),
            )

    def wait_for_rate_limit(self):
        """Acquire the next synchronized rate-limit slot before calling Gemini."""
        self._rate_limiter.acquire()

    def extract_from_chunk(self, chunk: dict) -> ContractExtraction:
        page_numbers = chunk.get("page_numbers") or [chunk["page_number"]]
        page_label = (
            str(page_numbers[0])
            if len(page_numbers) == 1
            else f"{page_numbers[0]}-{page_numbers[-1]}"
        )
        text = chunk["text"]

        prompt = f"CURRENT PDF PAGE(S): {page_label}\n\nCONTRACT TEXT:\n{text}"

        max_attempts = 3
        base_backoff = 2.0
        previous_wait = 0.0

        for attempt in range(max_attempts):
            try:
                self.wait_for_rate_limit()

                request_start = time.perf_counter()
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_INSTRUCTION,
                        response_mime_type="application/json",
                        response_schema=ContractExtraction,
                        temperature=0,
                    ),
                )
                request_time = time.perf_counter() - request_start

                print(
                    f"Gemini API response time: {request_time:.2f} seconds "
                    f"| Page(s): {page_label}"
                )

                if not response.text:
                    raise ValueError("Gemini returned an empty response")

                return ContractExtraction.model_validate_json(response.text)

            except Exception as error:
                if not _is_retryable_error(error) or attempt == max_attempts - 1:
                    raise

                backoff = base_backoff * (2 ** attempt)
                server_delay = _extract_retry_delay_seconds(str(error)) or 0.0
                wait_time = max(backoff, server_delay, previous_wait * 2.0) + random.uniform(
                    0.1, 0.4
                )
                previous_wait = wait_time

                self._rate_limiter.trigger_cooldown(wait_time)
                print(
                    f"Temporary Gemini API error. "
                    f"Waiting {wait_time:.2f} seconds before retry "
                    f"{attempt + 1}/{max_attempts - 1}"
                )

        raise RuntimeError("Gemini extraction failed after retries")
