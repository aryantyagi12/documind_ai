
from fastapi import FastAPI
from app.api.document_routes import (
    router as document_router,
    extraction_router
)


app = FastAPI(
    title="AI-Powered Document Intelligence API",
    version="1.0.0"
)

app.include_router(document_router)
app.include_router(extraction_router)

@app.get("/")
def home():
    return {
        "message": "Document Intelligence API is running"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy"
    }
