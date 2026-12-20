
from pathlib import Path
import time

from app.services.document_parser import DocumentParser
from app.services.text_processor import TextProcessor
from app.services.contract_extractor import ContractExtractor
from app.database.database import DatabaseManager


class EmptyDocumentError(ValueError):
    """Raised when a document contains no extractable text."""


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
                "performance": timings
            }

        except Exception:
            self.database.delete_document(document["document_id"])
            raise
