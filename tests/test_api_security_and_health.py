from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.database.database import DatabaseManager
from app.main import app


class TestApiSecurityAndHealth(unittest.TestCase):

    def setUp(self):
        self.mock_service = MagicMock()
        self.mock_service.database.health_check.return_value = True
        self.mock_service.database.get_all_documents.return_value = []
        self.mock_service.database.get_extraction_run.return_value = None

        self.service_patch = patch(
            "app.api.document_routes.get_document_service",
            return_value=self.mock_service,
        )
        self.main_service_patch = patch(
            "app.main.get_document_service",
            return_value=self.mock_service,
        )
        self.service_patch.start()
        self.main_service_patch.start()
        self.client = TestClient(app)

    def tearDown(self):
        self.service_patch.stop()
        self.main_service_patch.stop()

    def test_health_returns_200_when_database_is_ok(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "healthy", "database": "ok"})

    def test_health_returns_503_when_database_fails(self):
        self.mock_service.database.health_check.side_effect = RuntimeError("db locked")
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 503)

    def test_home_serves_frontend_when_built_or_json_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            dist_dir = Path(tmp)
            with patch("app.main.FRONTEND_DIST_DIR", dist_dir):
                res_json = self.client.get("/")
                self.assertEqual(res_json.status_code, 200)
                self.assertEqual(
                    res_json.json(),
                    {"message": "Document Intelligence API is running"},
                )

                (dist_dir / "index.html").write_text("<html><body>UI</body></html>", encoding="utf-8")
                res_html = self.client.get("/")
                self.assertEqual(res_html.status_code, 200)
                self.assertIn("text/html", res_html.headers["content-type"])
                self.assertIn("UI", res_html.text)

    def test_api_key_protects_v1_endpoints_when_configured(self):
        with patch("app.api.document_routes.config.API_KEY", "super-secret-key"):
            # Missing key -> 401
            self.assertEqual(self.client.get("/api/v1/documents/").status_code, 401)
            self.assertEqual(
                self.client.get("/api/v1/extractions/run-1").status_code, 401
            )

            # Wrong key -> 401
            self.assertEqual(
                self.client.get(
                    "/api/v1/documents/", headers={"X-API-Key": "wrong"}
                ).status_code,
                401,
            )

            # Valid key -> 200 (and 404 for nonexistent run)
            ok = self.client.get(
                "/api/v1/documents/", headers={"X-API-Key": "super-secret-key"}
            )
            self.assertEqual(ok.status_code, 200)

            not_found = self.client.get(
                "/api/v1/extractions/run-1",
                headers={"X-API-Key": "super-secret-key"},
            )
            self.assertEqual(not_found.status_code, 404)

    def test_database_manager_concurrent_thread_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "concurrent.duckdb"
            sample_pdf = Path(tmp) / "doc.pdf"
            sample_pdf.write_bytes(b"%PDF-1.4\n%test")

            db = DatabaseManager.__new__(DatabaseManager)
            db.db_path = db_path
            import threading

            db._lock = threading.RLock()
            db.initialize_database()

            def task(_):
                reg = db.register_document(str(sample_pdf))
                docs = db.get_all_documents()
                latest = db.get_latest_run_id(reg["document_id"])
                return reg["document_id"], len(docs), latest

            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(task, range(8)))

            self.assertEqual(len(results), 8)
            self.assertEqual(len({r[0] for r in results}), 1)


if __name__ == "__main__":
    unittest.main()
