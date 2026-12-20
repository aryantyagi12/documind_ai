from pydantic import BaseModel
from typing import Any, Optional


class DocumentUploadResponse(BaseModel):
    is_duplicate: bool = False
    document_id: str
    status: Optional[str] = None
    run_id: Optional[str] = None
    filename: Optional[str] = None
    total_chunks: Optional[int] = None
    successful_chunks: Optional[int] = None
    failed_chunks: Optional[int] = None
    fields: Optional[dict[str, Any]] = None
    performance: Optional[dict[str, float]] = None
    llm_error: Optional[str] = None