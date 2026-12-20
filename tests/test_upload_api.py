from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import zipfile

from fastapi.testclient import TestClient

from app.main import app
from app.services.document_service import (
    DocumentService,
    EmptyDocumentError,
    LLMServiceError,
)


class TestUploadAPI(unittest.TestCase):

    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.upload_dir = Path(self._tmp_dir.name)
        self.mock_service = MagicMock()

        self.upload_dir_patch = patch("app.api.document_routes.UPLOAD_DIR", self.upload_dir)
        self.service_patch = patch(
            "app.api.document_routes.get_document_service",
            return_value=self.mock_service,
        )
        self.upload_dir_patch.start()
        self.service_patch.start()
        self.client = TestClient(app)

    def tearDown(self):
        self.upload_dir_patch.stop()
        self.service_patch.stop()
        self._tmp_dir.cleanup()

    def _assert_no_leftover_files(self):
        self.assertEqual(list(self.upload_dir.iterdir()), [])

    def test_rejects_unsupported_extension(self):
        response = self.client.post(
            "/api/v1/documents/upload",
            files={"file": ("notes.txt", b"hello world", "text/plain")},
        )
        self.assertEqual(response.status_code, 415)
        self._assert_no_leftover_files()

    def test_rejects_empty_file(self):
        response = self.client.post(
            "/api/v1/documents/upload",
            files={"file": ("empty.pdf", b"", "application/pdf")},
        )
        self.assertEqual(response.status_code, 400)
        self._assert_no_leftover_files()

    def test_rejects_fake_pdf_magic_bytes(self):
        response = self.client.post(
            "/api/v1/documents/upload",
            files={"file": ("fake.pdf", b"not really a pdf", "application/pdf")},
        )
        self.assertEqual(response.status_code, 415)
        self._assert_no_leftover_files()

    def test_rejects_invalid_docx_archive(self):
        buf = BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("random.txt", "not a docx")
        response = self.client.post(
            "/api/v1/documents/upload",
            files={
                "file": (
                    "broken.docx",
                    buf.getvalue(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        self.assertEqual(response.status_code, 400)
        self._assert_no_leftover_files()

    def test_rejects_oversized_file_and_cleans_up(self):
        with patch("app.api.document_routes.MAX_UPLOAD_SIZE_BYTES", 50):
            response = self.client.post(
                "/api/v1/documents/upload",
                files={"file": ("big.pdf", b"%PDF-1.4\n" + b"A" * 100, "application/pdf")},
            )
        self.assertEqual(response.status_code, 413)
        self._assert_no_leftover_files()

    def test_duplicate_upload_cleans_up_staging_file(self):
        self.mock_service.process_document.return_value = {
            "is_duplicate": True,
            "document_id": "doc-123",
            "status": "completed",
        }
        response = self.client.post(
            "/api/v1/documents/upload",
            files={"file": ("dup.pdf", b"%PDF-1.4\n%content", "application/pdf")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["is_duplicate"])
        self._assert_no_leftover_files()

    def test_empty_document_returns_422_and_cleans_up(self):
        self.mock_service.process_document.side_effect = EmptyDocumentError(
            "No extractable text found in the uploaded document."
        )
        response = self.client.post(
            "/api/v1/documents/upload",
            files={"file": ("scan.pdf", b"%PDF-1.4\n%content", "application/pdf")},
        )
        self.assertEqual(response.status_code, 422)
        self._assert_no_leftover_files()

    def test_llm_error_returns_502_with_message_and_cleans_up(self):
        self.mock_service.process_document.side_effect = LLMServiceError(
            "LLM error: Gemini API quota or token limit exceeded."
        )
        response = self.client.post(
            "/api/v1/documents/upload",
            files={"file": ("quota.pdf", b"%PDF-1.4\n%content", "application/pdf")},
        )
        self.assertEqual(response.status_code, 502)
        self.assertIn("LLM error:", response.json()["detail"])
        self._assert_no_leftover_files()

    def test_document_service_raises_llm_error_when_all_chunks_fail(self):
        svc = DocumentService.__new__(DocumentService)
        svc.database = MagicMock()
        svc.database.register_document.return_value = {
            "is_duplicate": False,
            "document_id": "doc-llm-fail",
            "status": "uploaded",
        }
        svc.parser = MagicMock()
        svc.parser.parse_document.return_value = {
            "pages": [{"page_number": 1, "text": "Contract text"}]
        }
        svc.processor = MagicMock()
        svc.processor.process_pages.return_value = [
            {"chunk_number": 1, "page_number": 1, "text": "Contract text"}
        ]
        svc.extractor = MagicMock()
        svc.extractor.extract_all_chunks.return_value = {
            "fields": {},
            "validation_errors": [
                {"chunk_number": 1, "page_number": 1, "error": "429 RESOURCE_EXHAUSTED"}
            ],
            "total_chunks_attempted": 1,
            "successful_chunks": 0,
            "failed_chunks": 1,
        }

        with self.assertRaises(LLMServiceError) as ctx:
            svc.process_document("dummy.pdf")

        self.assertIn("LLM error: Gemini API quota", str(ctx.exception))
        svc.database.delete_document.assert_called_once_with("doc-llm-fail")

    def test_unexpected_error_returns_sanitized_500_and_cleans_up(self):
        self.mock_service.process_document.side_effect = RuntimeError(
            "internal secret connection string"
        )
        response = self.client.post(
            "/api/v1/documents/upload",
            files={"file": ("err.pdf", b"%PDF-1.4\n%content", "application/pdf")},
        )
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret", response.json()["detail"])
        self._assert_no_leftover_files()

    def test_valid_new_pdf_upload_succeeds_and_keeps_file(self):
        self.mock_service.process_document.return_value = {
            "is_duplicate": False,
            "document_id": "doc-456",
            "status": "completed",
            "run_id": "run-789",
            "filename": "contract.pdf",
            "total_chunks": 1,
            "successful_chunks": 1,
            "failed_chunks": 0,
            "fields": {},
            "performance": {"total_processing": 0.5},
        }
        response = self.client.post(
            "/api/v1/documents/upload",
            files={"file": ("../weird path/contract.pdf", b"%PDF-1.4\n%content", "application/pdf")},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["document_id"], "doc-456")
        saved_files = list(self.upload_dir.rglob("*.pdf"))
        self.assertEqual(len(saved_files), 1)
        self.assertEqual(saved_files[0].name, "contract.pdf")


if __name__ == "__main__":
    unittest.main()
