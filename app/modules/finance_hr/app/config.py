from pathlib import Path
from dotenv import load_dotenv
import os

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
# Lite model for Q&A and tool routing. Money math stays in code.
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip()

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_PUBLISHABLE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip()
SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY", "").strip()

SCHOOL_ID = os.getenv("SCHOOL_ID", "SCH-ROJESH").strip()
SCHOOL_SLUG = os.getenv("SCHOOL_SLUG", "rojesh").strip()
HOST = os.getenv("HOST", "127.0.0.1").strip()
PORT = int(os.getenv("PORT", "8765"))
APP_ENV = os.getenv("APP_ENV", "local").strip()
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://127.0.0.1:8767,http://localhost:8000").split(",")
    if o.strip()
]

LOCAL_DATA = ROOT / ".local_data"
LOCAL_DATA.mkdir(exist_ok=True)
