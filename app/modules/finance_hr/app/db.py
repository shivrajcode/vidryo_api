"""
Drafts + AI request logs.

Uses Supabase when SUPABASE_URL is set.
Falls back to local JSON files so the demo still works for the test lead.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from .config import (
    LOCAL_DATA,
    SCHOOL_ID,
    SUPABASE_SECRET_KEY,
    SUPABASE_URL,
)

DRAFTS_FILE = LOCAL_DATA / "drafts.json"
LOGS_FILE = LOCAL_DATA / "ai_logs.json"


def _read_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def _write_json(path: Path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def supabase_ready() -> bool:
    return bool(SUPABASE_URL and SUPABASE_SECRET_KEY)


def _client():
    # Only import when needed so local demo runs without network.
    from supabase import create_client

    # Uses project "vidyro": https://uyneqeqaerepffmnfizh.supabase.co
    # Needs tables from sql/schema.sql (run once in the SQL editor).
    return create_client(SUPABASE_URL, SUPABASE_SECRET_KEY)


def storage_mode() -> str:
    return "supabase" if supabase_ready() else "local_json"


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def save_draft(draft: dict, asked_by: str) -> dict:
    item = {
        "id": new_id("D"),
        "school_id": SCHOOL_ID,
        "draft_type": draft.get("type") or "unknown",
        "asked_by": asked_by,
        "status": "waiting",
        "payload": draft,
        "decided_by": None,
        "note": "",
        "posted": False,
        "sent": False,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    if supabase_ready():
        try:
            row = {
                "id": item["id"],
                "school_id": item["school_id"],
                "draft_type": item["draft_type"],
                "asked_by": item["asked_by"],
                "status": item["status"],
                "payload": item["payload"],
                "posted": False,
                "sent": False,
            }
            _client().table("ai_drafts").insert(row).execute()
            item["_storage"] = "supabase"
            return item
        except Exception as exc:
            item["_storage_error"] = str(exc)
            # Fall through to local so the demo never breaks during review.

    rows = _read_json(DRAFTS_FILE, [])
    rows.append(item)
    _write_json(DRAFTS_FILE, rows)
    item["_storage"] = "local_json"
    return item


def list_drafts(role: str) -> list[dict]:
    if supabase_ready():
        try:
            res = (
                _client()
                .table("ai_drafts")
                .select("*")
                .eq("school_id", SCHOOL_ID)
                .order("created_at", desc=True)
                .execute()
            )
            rows = []
            for r in res.data or []:
                rows.append({
                    "id": r["id"],
                    "school_id": r.get("school_id"),
                    "draft_type": r.get("draft_type"),
                    "asked_by": r.get("asked_by"),
                    "status": r.get("status"),
                    "payload": r.get("payload") or {},
                    "decided_by": r.get("decided_by"),
                    "note": r.get("note") or "",
                    "posted": r.get("posted", False),
                    "sent": r.get("sent", False),
                    "type": (r.get("payload") or {}).get("type") or r.get("draft_type"),
                    **(r.get("payload") or {}),
                })
            return _filter_for_role(rows, role)
        except Exception:
            pass

    rows = _read_json(DRAFTS_FILE, [])
    # newest first
    rows = list(reversed(rows))
    out = []
    for r in rows:
        merged = {
            **(r.get("payload") or {}),
            "id": r["id"],
            "status": r.get("status"),
            "asked_by": r.get("asked_by"),
            "decided_by": r.get("decided_by"),
            "note": r.get("note") or "",
            "posted": r.get("posted", False),
            "sent": r.get("sent", False),
            "type": (r.get("payload") or {}).get("type") or r.get("draft_type"),
        }
        out.append(merged)
    return _filter_for_role(out, role)


def _filter_for_role(rows: list[dict], role: str) -> list[dict]:
    if role == "teacher":
        return []
    return rows


def decide_draft(draft_id: str, role: str, action: str, note: str = "") -> dict:
    from .tools import APPROVE_ROLES

    rows = _read_json(DRAFTS_FILE, [])
    found = None
    for r in rows:
        if r["id"] == draft_id:
            found = r
            break

    # Also try supabase
    remote = None
    if supabase_ready():
        try:
            res = _client().table("ai_drafts").select("*").eq("id", draft_id).limit(1).execute()
            if res.data:
                remote = res.data[0]
        except Exception:
            remote = None

    source = found or (
        {
            "id": remote["id"],
            "payload": remote.get("payload") or {},
            "status": remote.get("status"),
            "asked_by": remote.get("asked_by"),
        }
        if remote
        else None
    )
    if source is None:
        return {"ok": False, "message": "That draft is not here."}

    draft_type = (source.get("payload") or {}).get("type") or source.get("draft_type")
    if action == "reject":
        source["status"] = "rejected"
        source["decided_by"] = role
        source["note"] = note
        source["posted"] = False
        source["sent"] = False
        _persist_decision(source, rows, remote is not None)
        return {"ok": True, "draft": _public(source), "message": "Rejected. Nothing was posted or sent."}

    if action != "approve":
        return {"ok": False, "message": "Choose agree or reject."}

    allowed = APPROVE_ROLES.get(draft_type, set())
    if role not in allowed:
        return {
            "ok": False,
            "draft": _public(source),
            "message": "You can read this draft, but you are not the person who agrees to it.",
        }

    source["status"] = "agreed"
    source["decided_by"] = role
    source["note"] = note
    # Still draft-only for real ledger/send.
    source["posted"] = False
    source["sent"] = False
    _persist_decision(source, rows, remote is not None)

    extra = {
        "payroll": " The Principal agreed. It is still not in the account book.",
        "reminder": " Agreed. It has not been sent.",
        "leave": " Agreed as a suggestion. Leave status was not changed.",
    }.get(draft_type, " Agreed. It is still not in the account book.")

    return {"ok": True, "draft": _public(source), "message": "Saved the person's decision." + extra}


def _persist_decision(source: dict, local_rows: list, had_remote: bool):
    source["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    # local
    updated = False
    for i, r in enumerate(local_rows):
        if r["id"] == source["id"]:
            local_rows[i] = source
            updated = True
            break
    if not updated:
        local_rows.append(source)
    _write_json(DRAFTS_FILE, local_rows)

    if supabase_ready():
        try:
            _client().table("ai_drafts").update({
                "status": source["status"],
                "decided_by": source.get("decided_by"),
                "note": source.get("note") or "",
                "posted": False,
                "sent": False,
                "updated_at": source["updated_at"],
            }).eq("id", source["id"]).execute()
        except Exception:
            # Local copy already saved.
            pass


def _public(source: dict) -> dict:
    payload = source.get("payload") or {}
    return {
        **payload,
        "id": source["id"],
        "status": source.get("status"),
        "asked_by": source.get("asked_by"),
        "decided_by": source.get("decided_by"),
        "note": source.get("note") or "",
        "posted": source.get("posted", False),
        "sent": source.get("sent", False),
        "type": payload.get("type"),
    }


def log_request(entry: dict[str, Any]) -> dict:
    row = {
        "trace_id": entry.get("trace_id") or new_id("T"),
        "school_id": SCHOOL_ID,
        "role": entry.get("role"),
        "feature": entry.get("feature"),
        "user_message": entry.get("user_message"),
        "model": entry.get("model"),
        "tools_called": entry.get("tools_called") or [],
        "latency_ms": entry.get("latency_ms") or 0,
        "input_tokens": entry.get("input_tokens") or 0,
        "output_tokens": entry.get("output_tokens") or 0,
        "cost_usd": entry.get("cost_usd") or 0,
        "result": entry.get("result"),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    if supabase_ready():
        try:
            _client().table("ai_request_logs").insert(row).execute()
            row["_storage"] = "supabase"
            return row
        except Exception as exc:
            row["_storage_error"] = str(exc)

    logs = _read_json(LOGS_FILE, [])
    logs.append(row)
    _write_json(LOGS_FILE, logs)
    row["_storage"] = "local_json"
    return row


def list_logs(limit: int = 30) -> list[dict]:
    if supabase_ready():
        try:
            res = (
                _client()
                .table("ai_request_logs")
                .select("*")
                .eq("school_id", SCHOOL_ID)
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            return res.data or []
        except Exception:
            pass
    logs = _read_json(LOGS_FILE, [])
    return list(reversed(logs))[:limit]
