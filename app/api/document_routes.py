
import hmac
import json
import logging
from pathlib import Path
import re
import shutil
import threading
import uuid
import zipfile

from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from fastapi.security import APIKeyHeader

from app.core import config
from app.core.config import MAX_UPLOAD_SIZE_BYTES, MAX_UPLOAD_SIZE_MB
from app.services.document_service import (
    DocumentService,
    EmptyDocumentError,
    LLMServiceError,
)
from app.schemas.api_schemas import DocumentUploadResponse

logger = logging.getLogger(__name__)

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(api_key: str | None = Depends(_api_key_header)) -> None:
    """Enforce X-API-Key authentication whenever API_KEY is configured."""
    expected_key = config.API_KEY
    if not expected_key:
        return
    if not api_key or not hmac.compare_digest(api_key, expected_key):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key.",
        )


router = APIRouter(
    prefix="/api/v1/documents",
    tags=["Documents"],
    dependencies=[Depends(require_api_key)],
)


extraction_router = APIRouter(
    prefix="/api/v1/extractions",
    tags=["Extractions"],
    dependencies=[Depends(require_api_key)],
)

ALLOWED_EXTENSIONS = {".pdf", ".docx"}
UPLOAD_CHUNK_SIZE = 65536
_ZIP_MAGIC_PREFIXES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")

UPLOAD_DIR = Path("data/raw")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

_document_service = None
_service_lock = threading.Lock()


def get_document_service() -> DocumentService:
    """Lazily reuse a single DocumentService instance across API requests."""
    global _document_service
    if _document_service is None:
        with _service_lock:
            if _document_service is None:
                _document_service = DocumentService()
    return _document_service


def _sanitize_filename(raw_filename: str | None) -> tuple[str, str]:
    """Validate and sanitize an uploaded filename, returning (safe_filename, extension)."""
    if not raw_filename or not raw_filename.strip():
        raise HTTPException(
            status_code=400,
            detail="Uploaded file must have a valid filename.",
        )

    base_name = Path(raw_filename).name
    if base_name in {"", ".", ".."}:
        raise HTTPException(
            status_code=400,
            detail="Invalid filename.",
        )

    ext = Path(base_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail="Only PDF and DOCX files are supported.",
        )

    safe_stem = re.sub(r"[^A-Za-z0-9._-]", "_", Path(base_name).stem).strip("._")
    if not safe_stem:
        safe_stem = "document"

    return f"{safe_stem}{ext}", ext


def _validate_file_signature(header: bytes, ext: str, file_path: Path) -> None:
    """Verify file magic bytes (and DOCX zip structure) match the declared extension."""
    if ext == ".pdf":
        if b"%PDF-" not in header[:1024]:
            raise HTTPException(
                status_code=415,
                detail="File content does not match a valid PDF signature.",
            )
    elif ext == ".docx":
        if not header.startswith(_ZIP_MAGIC_PREFIXES):
            raise HTTPException(
                status_code=415,
                detail="File content does not match a valid DOCX signature.",
            )
        try:
            with zipfile.ZipFile(file_path, "r") as archive:
                if "word/document.xml" not in archive.namelist():
                    raise HTTPException(
                        status_code=400,
                        detail="Uploaded DOCX archive is missing word/document.xml.",
                    )
        except zipfile.BadZipFile:
            raise HTTPException(
                status_code=400,
                detail="Uploaded DOCX file is corrupted.",
            )


def _save_validated_upload(upload: UploadFile, target_path: Path, ext: str) -> None:
    """Stream upload to disk while enforcing size limits and validating file contents."""
    total_bytes = 0
    header = bytearray()

    with target_path.open("wb") as buffer:
        while True:
            chunk = upload.file.read(UPLOAD_CHUNK_SIZE)
            if not chunk:
                break

            total_bytes += len(chunk)
            if total_bytes > MAX_UPLOAD_SIZE_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"File exceeds maximum allowed size of {MAX_UPLOAD_SIZE_MB} MB.",
                )

            if len(header) < 1024:
                needed = 1024 - len(header)
                header.extend(chunk[:needed])

            buffer.write(chunk)

    if total_bytes == 0:
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty.",
        )

    _validate_file_signature(bytes(header), ext, target_path)


@router.post(
    "/upload",
    response_model=DocumentUploadResponse
)
def upload_document(file: UploadFile = File(...)):
    safe_filename, ext = _sanitize_filename(file.filename)
    staging_dir = UPLOAD_DIR / uuid.uuid4().hex
    staging_dir.mkdir(parents=True, exist_ok=True)
    file_path = staging_dir / safe_filename

    if not file_path.resolve().is_relative_to(UPLOAD_DIR.resolve()):
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail="Invalid file path.")

    cleanup_needed = True

    try:
        _save_validated_upload(file, file_path, ext)

        service = get_document_service()
        result = service.process_document(str(file_path))

        # Keep stored file only when this upload created a new document record.
        cleanup_needed = bool(result.get("is_duplicate"))
        return result

    except HTTPException:
        raise

    except EmptyDocumentError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )

    except LLMServiceError as error:
        logger.error("LLM extraction error for '%s': %s", safe_filename, error)
        raise HTTPException(
            status_code=502,
            detail=str(error),
        )

    except Exception:
        logger.exception("Failed to process uploaded document '%s'", safe_filename)
        raise HTTPException(
            status_code=500,
            detail="Internal server error while processing the document.",
        )

    finally:
        file.file.close()
        if cleanup_needed:
            shutil.rmtree(staging_dir, ignore_errors=True)

@router.get("/")
def get_all_documents(
    limit: int = 20,
    offset: int = 0
):

    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(
            status_code=400,
            detail="Invalid pagination parameters."
        )

    service = get_document_service()

    documents = service.database.get_all_documents(
        limit=limit,
        offset=offset
    )

    return {
        "total_returned": len(documents),
        "documents": documents
    }

@router.get("/{document_id}")
def get_document(document_id: str):

    service = get_document_service()

    document = service.database.get_document(
        document_id
    )

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found."
        )

    return document



@router.get("/{document_id}/results")
def get_document_results(document_id: str):

    service = get_document_service()

    document = service.database.get_document(
        document_id
    )

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found."
        )

    run_id = service.database.get_latest_run_id(document_id)

    if not run_id:
        raise HTTPException(
            status_code=404,
            detail="No extraction results found."
        )

    fields = service.database.get_fields_for_run(run_id)

    return {
        "document_id": document_id,
        "run_id": run_id,
        "fields": fields
    }



@extraction_router.get("/{run_id}")
def get_extraction(run_id: str):

    service = get_document_service()

    run = service.database.get_extraction_run(run_id)

    if not run:
        raise HTTPException(
            status_code=404,
            detail="Extraction run not found."
        )

    run["result"] = (
        json.loads(run["result_json"])
        if run["result_json"]
        else None
    )

    run.pop("result_json", None)
    run.pop("errors_json", None)

    return run
