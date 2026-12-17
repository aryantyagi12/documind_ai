import os
from dotenv import load_dotenv
from google import genai

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL")

DATABASE_PATH = os.getenv(
    "DATABASE_PATH",
    "data/documents.duckdb"
)

if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY is missing")

if not GEMINI_MODEL:
    raise ValueError("GEMINI_MODEL is missing")

client = genai.Client(api_key=GEMINI_API_KEY)