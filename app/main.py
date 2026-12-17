from fastapi import FastAPI

app = FastAPI(
    title="Document Intelligence API",
    description="AI-powered document extraction system",
    version="1.0.0"
)


@app.get("/")
async def home():
    return {
        "message": "Document Intelligence API is running"
    }


@app.get("/health")
async def health():
    return {
        "status": "healthy"
    }