from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import threading
import uuid

import duckdb

from app.core.config import DATABASE_PATH


class DatabaseManager:

    def __init__(self):
        self.db_path = Path(DATABASE_PATH)
        self._lock = threading.RLock()

        # Create the database directory if it doesn't exist
        self.db_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.initialize_database()

    def get_connection(self):
        return duckdb.connect(str(self.db_path))

    @contextmanager
    def _locked_connection(self):
        """Serialize DuckDB read/write access across threads in a single-worker process."""
        with self._lock:
            connection = self.get_connection()
            try:
                yield connection
            finally:
                connection.close()

    def health_check(self) -> bool:
        """Verify DuckDB is accessible and responsive."""
        with self._locked_connection() as connection:
            connection.execute("SELECT 1").fetchone()
            return True

    def initialize_database(self):
        with self._locked_connection() as connection:
            # Table 1: Uploaded documents
            connection.execute("""
                CREATE TABLE IF NOT EXISTS documents (
                    document_id VARCHAR PRIMARY KEY,
                    filename VARCHAR NOT NULL,
                    file_path VARCHAR NOT NULL,
                    file_hash VARCHAR UNIQUE NOT NULL,
                    status VARCHAR DEFAULT 'uploaded',
                    total_chunks INTEGER DEFAULT 0,
                    successful_chunks INTEGER DEFAULT 0,
                    failed_chunks INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Table 2: Extraction attempts
            connection.execute("""
                CREATE TABLE IF NOT EXISTS extraction_runs (
                    run_id VARCHAR PRIMARY KEY,
                    document_id VARCHAR NOT NULL,
                    run_status VARCHAR NOT NULL,
                    total_chunks INTEGER,
                    successful_chunks INTEGER,
                    failed_chunks INTEGER,
                    result_json VARCHAR,
                    errors_json VARCHAR,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (document_id)
                    REFERENCES documents(document_id)
                )
            """)

            # Table 3: Extracted fields
            connection.execute("""
                CREATE TABLE IF NOT EXISTS extracted_fields (
                    id VARCHAR PRIMARY KEY,
                    run_id VARCHAR NOT NULL,
                    field_name VARCHAR NOT NULL,
                    status VARCHAR NOT NULL,
                    value VARCHAR,
                    evidence VARCHAR,
                    page_number INTEGER,
                    chunk_number INTEGER,
                    candidate_index INTEGER DEFAULT 0,
                    FOREIGN KEY (run_id)
                    REFERENCES extraction_runs(run_id)
                )
            """)

            # Warm up DuckDB's parameter-binding converter once at startup so the
            # first parameterized query does not pay the lazy import cost.
            connection.execute("SELECT ?", [1]).fetchone()

            print("DuckDB database initialized successfully!")

    def calculate_file_hash(self, file_path: str) -> str:
        sha256 = hashlib.sha256()

        with open(file_path, "rb") as file:
            for block in iter(lambda: file.read(65536), b""):
                sha256.update(block)

        return sha256.hexdigest()

    def register_document(self, file_path: str) -> dict:
        path = Path(file_path)

        if not path.exists():
            raise FileNotFoundError(file_path)

        file_hash = self.calculate_file_hash(str(path))

        with self._locked_connection() as connection:
            existing = connection.execute(
                """
                SELECT document_id, status
                FROM documents
                WHERE file_hash = ?
                """,
                [file_hash]
            ).fetchone()

            if existing:
                return {
                    "document_id": existing[0],
                    "status": existing[1],
                    "is_duplicate": True
                }

            document_id = str(uuid.uuid4())

            connection.execute(
                """
                INSERT INTO documents (
                    document_id,
                    filename,
                    file_path,
                    file_hash
                )
                VALUES (?, ?, ?, ?)
                """,
                [
                    document_id,
                    path.name,
                    str(path.resolve()),
                    file_hash
                ]
            )

            return {
                "document_id": document_id,
                "status": "uploaded",
                "is_duplicate": False
            }

    def get_all_documents(self, limit: int = 20, offset: int = 0):
        with self._locked_connection() as connection:
            rows = connection.execute(
                """
                SELECT *
                FROM documents
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?
                """,
                [limit, offset]
            ).fetchall()

            columns = [
                description[0]
                for description in connection.description
            ]

            return [
                dict(zip(columns, row))
                for row in rows
            ]

    def get_extraction_run(self, run_id: str):
        with self._locked_connection() as connection:
            row = connection.execute(
                """
                SELECT *
                FROM extraction_runs
                WHERE run_id = ?
                """,
                [run_id]
            ).fetchone()

            if not row:
                return None

            columns = [
                description[0]
                for description in connection.description
            ]

            return dict(zip(columns, row))

    def save_extraction(self, document_id: str, result: dict) -> str:
        run_id = str(uuid.uuid4())

        total_chunks = result.get(
            "total_chunks_attempted",
            result.get("total_chunks_processed", 0)
        )

        successful = result.get("successful_chunks", 0)
        failed = result.get("failed_chunks", 0)

        run_status = "partial" if failed > 0 else "completed"

        with self._locked_connection() as connection:
            try:
                connection.execute("BEGIN TRANSACTION")

                connection.execute(
                    """
                    INSERT INTO extraction_runs (
                        run_id,
                        document_id,
                        run_status,
                        total_chunks,
                        successful_chunks,
                        failed_chunks,
                        result_json,
                        errors_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        run_id,
                        document_id,
                        run_status,
                        total_chunks,
                        successful,
                        failed,
                        json.dumps(result, ensure_ascii=False),
                        json.dumps(
                            result.get("validation_errors", []),
                            ensure_ascii=False
                        )
                    ]
                )

                field_rows = []
                for field_name, field_data in result["fields"].items():
                    status = field_data["status"]

                    if status == "extracted":
                        candidates = [field_data["result"]]
                    elif status == "needs_review":
                        candidates = field_data.get("candidates", [])
                    else:
                        candidates = [None]

                    for index, candidate in enumerate(candidates):
                        if candidate is None:
                            value = None
                            evidence = None
                            page_number = None
                            chunk_number = None
                        else:
                            value = candidate.get("value")
                            evidence = candidate.get("evidence")
                            page_number = candidate.get("page_number")
                            chunk_number = candidate.get("chunk_number")

                        field_rows.append([
                            str(uuid.uuid4()),
                            run_id,
                            field_name,
                            status,
                            value,
                            evidence,
                            page_number,
                            chunk_number,
                            index
                        ])

                if field_rows:
                    connection.executemany(
                        """
                        INSERT INTO extracted_fields (
                            id,
                            run_id,
                            field_name,
                            status,
                            value,
                            evidence,
                            page_number,
                            chunk_number,
                            candidate_index
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        field_rows
                    )

                connection.execute(
                    """
                    UPDATE documents
                    SET status = ?,
                        total_chunks = ?,
                        successful_chunks = ?,
                        failed_chunks = ?
                    WHERE document_id = ?
                    """,
                    [
                        run_status,
                        total_chunks,
                        successful,
                        failed,
                        document_id
                    ]
                )

                connection.execute("COMMIT")
                return run_id

            except Exception:
                connection.execute("ROLLBACK")
                raise

    def get_document(self, document_id: str):
        with self._locked_connection() as connection:
            row = connection.execute(
                """
                SELECT *
                FROM documents
                WHERE document_id = ?
                """,
                [document_id]
            ).fetchone()

            if not row:
                return None

            columns = [
                description[0]
                for description in connection.description
            ]

            return dict(zip(columns, row))

    def get_fields_for_run(self, run_id: str):
        with self._locked_connection() as connection:
            rows = connection.execute(
                """
                SELECT
                    field_name,
                    status,
                    value,
                    evidence,
                    page_number,
                    chunk_number,
                    candidate_index
                FROM extracted_fields
                WHERE run_id = ?
                ORDER BY field_name, candidate_index
                """,
                [run_id]
            ).fetchall()

            columns = [
                description[0]
                for description in connection.description
            ]

            return [
                dict(zip(columns, row))
                for row in rows
            ]

    def get_latest_run_id(self, document_id: str):
        """Return the latest extraction run_id for a document, or None."""
        with self._locked_connection() as connection:
            row = connection.execute(
                """
                SELECT run_id
                FROM extraction_runs
                WHERE document_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                [document_id]
            ).fetchone()
            return row[0] if row else None

    def delete_document(self, document_id: str) -> None:
        """Remove an orphaned document row that has no saved extraction runs."""
        with self._locked_connection() as connection:
            connection.execute(
                """
                DELETE FROM documents
                WHERE document_id = ?
                  AND NOT EXISTS (
                      SELECT 1 FROM extraction_runs WHERE document_id = ?
                  )
                """,
                [document_id, document_id]
            )
