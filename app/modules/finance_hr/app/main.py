from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import db
from .agent import run_assistant
from .config import CORS_ORIGINS, HOST, PORT, SCHOOL_ID, SCHOOL_SLUG, GEMINI_MODEL, SUPABASE_URL
from .tests_suite import run_tests

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT

app = FastAPI(title="Vidyro Finance & HR Draft Helper", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
class AskBody(BaseModel):
    role: str = "accountant"
    message: str = Field(default="", max_length=2000)


class DecideBody(BaseModel):
    id: str
    role: str = "accountant"
    action: str
    note: str = ""


class RoleBody(BaseModel):
    role: str = "accountant"


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    tables = {"ai_drafts": False, "ai_request_logs": False}
    table_error = None
    if db.supabase_ready():
        try:
            client = db._client()
            for name in tables:
                client.table(name).select("*").limit(1).execute()
                tables[name] = True
        except Exception as exc:
            table_error = str(exc)
    return {
        "ok": True,
        "school_id": SCHOOL_ID,
        "school_slug": SCHOOL_SLUG,
        "model": GEMINI_MODEL,
        "supabase_url": SUPABASE_URL,
        "storage": db.storage_mode(),
        "supabase_tables": tables,
        "supabase_table_error": table_error,
        "note": (
            "Vidyro live pages exist, but school master data is still empty. "
            "Tools use mock_vidyro.py until real APIs are wired (see TODO(REAL_VIDYRO)). "
            "If supabase tables are missing, run sql/schema.sql in the SQL editor."
        ),
    }


@app.post("/api/ask")
def ask(body: AskBody):
    return run_assistant(body.role, body.message)


@app.post("/api/drafts")
def drafts(body: RoleBody):
    return {"drafts": db.list_drafts(body.role), "storage": db.storage_mode()}


@app.post("/api/decide")
def decide(body: DecideBody):
    return db.decide_draft(body.id, body.role, body.action, body.note)


@app.post("/api/logs")
def logs(body: RoleBody):
    if body.role == "teacher":
        return {"logs": []}
    return {"logs": db.list_logs(), "storage": db.storage_mode()}


@app.get("/api/tests")
def tests():
    rows = run_tests()
    return {
        "passed": sum(1 for r in rows if r["passed"]),
        "total": len(rows),
        "results": rows,
    }


def run():
    import uvicorn

    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=False)


if __name__ == "__main__":
    run()
