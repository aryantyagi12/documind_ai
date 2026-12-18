
from pydantic import BaseModel
from typing import Any


class DocumentUploadResponse(BaseModel):
    document_id: str
    run_id: str
    filename: str
    total_chunks: int
    successful_chunks: int
    failed_chunks: int
    fields: dict[str, Any]
