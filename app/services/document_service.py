
from pathlib import Path
import re
import time

from app.services.document_parser import DocumentParser
from app.services.text_processor import TextProcessor
from app.services.contract_extractor import ContractExtractor
from app.database.database import DatabaseManager


class EmptyDocumentError(ValueError):
    """Raised when a document contains no extractable text."""


class LLMServiceError(RuntimeError):
    """Raised when the LLM fails to process the document (e.g. invalid/expired token or quota)."""


def _classify_llm_error(validation_errors: list[dict]) -> str:
    """Map raw Gemini API errors into a clear, safe user-facing LLM error message."""
    combined = " ".join(str(err.get("error", "")) for err in validation_errors).upper()

    if re.search(r"\b401\b", combined) or any(
        tok in combined
        for tok in ("UNAUTHENTICATED", "API_KEY_INVALID", "API KEY NOT VALID", "EXPIRED")
    ):
        return "LLM error: Gemini API key is invalid or expired."

    if re.search(r"\b429\b", combined) or any(
        tok in combined for tok in ("RESOURCE_EXHAUSTED", "QUOTA", "BILLING")
    ):
        return "LLM error: Gemini API quota or token limit exceeded."

    if re.search(r"\b403\b", combined) or "PERMISSION_DENIED" in combined:
        return "LLM error: Gemini API access denied or key lacks permission."

    if re.search(r"\b(?:400|404)\b", combined) or any(
        tok in combined for tok in ("INVALID_ARGUMENT", "NOT_FOUND")
    ):
        return "LLM error: Gemini API rejected the request (check model name or request)."

    if re.search(r"\b(?:500|502|503|504)\b", combined) or any(
        tok in combined
        for tok in ("UNAVAILABLE", "TIMEOUT", "TIMED OUT", "CONNECTERROR", "GETADDRINFO")
    ):
        return "LLM error: Gemini API is temporarily unavailable or unreachable."

    return "LLM error: Gemini extraction failed."


class DocumentService:

    def __init__(self):
        self.parser = DocumentParser()
        self.processor = TextProcessor()
        self.extractor = ContractExtractor()
        self.database = DatabaseManager()

    
    def process_document(self, file_path: str):

        total_start = time.perf_counter()
        timings = {}

        # 1. Register document
        start = time.perf_counter()

        document = self.database.register_document(file_path)

        timings["database_registration"] = (
            time.perf_counter() - start
        )

        if document["is_duplicate"]:
            return {
                "is_duplicate": True,
                "document_id": document["document_id"],
                "status": document["status"]
            }

        try:
            # 2. Parse document
            start = time.perf_counter()

            parsed = self.parser.parse_document(file_path)

            timings["document_parsing"] = (
                time.perf_counter() - start
            )

            if not parsed.get("pages"):
                raise EmptyDocumentError(
                    "No extractable text found in the uploaded document."
                )

            # 3. Create chunks
            start = time.perf_counter()

            chunks = self.processor.process_pages(
                parsed["pages"]
            )

            timings["chunking"] = (
                time.perf_counter() - start
            )

            if not chunks:
                raise EmptyDocumentError(
                    "No text chunks could be created from the uploaded document."
                )

            # 4. Gemini extraction
            start = time.perf_counter()

            result = self.extractor.extract_all_chunks(chunks)

            timings["gemini_extraction"] = (
                time.perf_counter() - start
            )

            chunk_errors = [
                err for err in result.get("validation_errors", [])
                if "field" not in err
            ]

            if result["successful_chunks"] == 0 and result["failed_chunks"] > 0:
                raise LLMServiceError(_classify_llm_error(chunk_errors))

            llm_warning = None
            if result["failed_chunks"] > 0:
                llm_warning = _classify_llm_error(chunk_errors)

            # 5. Save results
            start = time.perf_counter()

            run_id = self.database.save_extraction(
                document_id=document["document_id"],
                result=result
            )

            timings["database_saving"] = (
                time.perf_counter() - start
            )

            timings["total_processing"] = (
                time.perf_counter() - total_start
            )

            print("\n========== PERFORMANCE REPORT ==========")

            for stage, duration in timings.items():
                print(f"{stage}: {duration:.2f} seconds")

            print("Total chunks:", len(chunks))
            print("Successful chunks:", result["successful_chunks"])
            print("Failed chunks:", result["failed_chunks"])

            print("=========================================\n")

            return {
                "is_duplicate": False,
                "document_id": document["document_id"],
                "status": "partial" if result["failed_chunks"] > 0 else "completed",
                "run_id": run_id,
                "filename": Path(file_path).name,
                "total_chunks": len(chunks),
                "successful_chunks": result["successful_chunks"],
                "failed_chunks": result["failed_chunks"],
                "fields": result["fields"],
                "performance": timings,
                "llm_error": llm_warning,
            }

        except Exception:
            self.database.delete_document(document["document_id"])
            raise
