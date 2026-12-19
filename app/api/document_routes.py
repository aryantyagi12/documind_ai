
from fastapi import APIRouter, UploadFile, File, HTTPException
from pathlib import Path
import shutil

from app.services.document_service import DocumentService
from app.schemas.api_schemas import DocumentUploadResponse

router = APIRouter(
    prefix="/api/v1/documents",
    tags=["Documents"]
)


extraction_router = APIRouter(
    prefix="/api/v1/extractions",
    tags=["Extractions"]
)

UPLOAD_DIR = Path("data/raw")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

_document_service = None


def get_document_service() -> DocumentService:
    """Lazily reuse a single DocumentService instance across API requests."""
    global _document_service
    if _document_service is None:
        _document_service = DocumentService()
    return _document_service


@router.post(
    "/upload",
    response_model=DocumentUploadResponse
)
def upload_document(file: UploadFile = File(...)):

    if not file.filename.lower().endswith(
        (".pdf", ".docx")
    ):
        raise HTTPException(
            status_code=400,
            detail="Only PDF and DOCX files are supported."
        )

    file_path = UPLOAD_DIR / file.filename

    try:
        with file_path.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        service = get_document_service()
        result = service.process_document(str(file_path))

        return result

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=str(error)
        )

    finally:
        file.file.close()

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

    connection = service.database.get_connection()

    try:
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

    finally:
        connection.close()

    if not row:
        raise HTTPException(
            status_code=404,
            detail="No extraction results found."
        )

    fields = service.database.get_fields_for_run(row[0])

    return {
        "document_id": document_id,
        "run_id": row[0],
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
        __import__("json").loads(run["result_json"])
        if run["result_json"]
        else None
    )

    run.pop("result_json", None)
    run.pop("errors_json", None)

    return run
