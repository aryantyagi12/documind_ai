
from pathlib import Path

from app.services.document_parser import DocumentParser
from app.services.text_processor import TextProcessor
from app.services.contract_extractor import ContractExtractor
from app.database.database import DatabaseManager


class DocumentService:

    def __init__(self):
        self.parser = DocumentParser()
        self.processor = TextProcessor()
        self.extractor = ContractExtractor()
        self.database = DatabaseManager()

    def process_document(self, file_path: str):

        # 1. Register document in database
        document = self.database.register_document(file_path)

        if document["is_duplicate"]:
            return {
                "is_duplicate": True,
                "document_id": document["document_id"],
                "status": document["status"]
            }

        try:
            # 2. Parse PDF/DOCX
            parsed = self.parser.parse_document(file_path)

            # 3. Create text chunks
            chunks = self.processor.process_pages(
                parsed["pages"]
            )

            # 4. Extract information using Gemini
            result = self.extractor.extract_all_chunks(chunks)

            # 5. Save extraction results
            run_id = self.database.save_extraction(
                document_id=document["document_id"],
                result=result
            )

            return {
                "is_duplicate": False,
                "document_id": document["document_id"],
                "run_id": run_id,
                "filename": Path(file_path).name,
                "total_chunks": len(chunks),
                "successful_chunks": result["successful_chunks"],
                "failed_chunks": result["failed_chunks"],
                "fields": result["fields"]
            }

        except Exception:
            raise
