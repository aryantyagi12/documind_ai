
from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.document_routes import (
    router as document_router,
    extraction_router,
    get_document_service,
)
from app.core import config

if not logging.getLogger().handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Pre-initialize services and warm up DuckDB before serving the first request.
    get_document_service()
    if not config.API_KEY:
        logger.warning(
            "API_KEY is not set; /api/v1/* endpoints are running without authentication."
        )
    yield


app = FastAPI(
    title="AI-Powered Document Intelligence API",
    version="1.0.0",
    lifespan=lifespan,
)

if config.CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(document_router)
app.include_router(extraction_router)


FRONTEND_DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
_ASSETS_DIR = FRONTEND_DIST_DIR / "assets"
if _ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(_ASSETS_DIR)), name="assets")


@app.get("/")
def home():
    index_file = FRONTEND_DIST_DIR / "index.html"
    if index_file.is_file():
        return FileResponse(str(index_file))
    return {
        "message": "Document Intelligence API is running"
    }


@app.get("/health")
def health():
    try:
        get_document_service().database.health_check()
        return {
            "status": "healthy",
            "database": "ok",
        }
    except Exception:
        logger.exception("Health check failed")
        raise HTTPException(
            status_code=503,
            detail="Service unhealthy: database unavailable.",
        )
