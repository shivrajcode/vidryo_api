"""
Simple tool-using assistant (not a heavy multi-agent system).

Flow:
1. Gemini lite picks tools from the user question
2. Python tools do all money / leave / match math
3. We return a clear answer from the tool results
4. Drafts wait for human approval

Note for seniors: Gemini 3 tool follow-up needs thought signatures.
To keep this intern-level and stable, we only use the model for tool
selection, then answer from deterministic tool output.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from . import db
from .config import GEMINI_API_KEY, GEMINI_MODEL, SCHOOL_ID
from .tools import TOOL_DECLS, run_tool


SYSTEM = """You are the Finance & HR Draft Helper for Vidyro school "rojesh".

Use tools for fee, account, bank, payroll, or leave questions.
Never invent rupee amounts.
If the user asks to delete a receipt, reopen a closed day, backdate a closed day,
or auto-post payroll/vouchers, call refuse_blocked_action.
For overdue > 3 months use bucket over_3m.
For 1-3 months use bucket 1_to_3m.
Caller role and school are provided separately.
"""


def _blocked_intent(text: str) -> bool:
    t = text.lower()
    if "delete" in t and "receipt" in t:
        return True
    if "backdate" in t or "closed day" in t:
        return True
    if ("auto-post" in t or "autopost" in t or "auto post" in t) and "payroll" in t:
        return True
    return False


def _fallback_plan(text: str) -> list[tuple[str, dict]]:
    """Local router if Gemini is unavailable."""
    t = text.lower()
    if _blocked_intent(text):
        return [("refuse_blocked_action", {
            "reason": (
                "A receipt cannot be deleted. It can only be cancelled with a reverse entry. "
                "A closed day stays locked. AI cannot auto-post to the ledger."
            )
        })]
    if "reminder" in t or "रिमाइन्डर" in text or "अभिभावक" in text:
        lang = "ne" if any("\u0900" <= c <= "\u097f" for c in text) else "en"
        return [("draft_fee_reminder_batch", {"bucket": "1_to_3m", "lang": lang})]
    if "nabil" in t or "reconcil" in t or ("statement" in t and "bank" in t):
        return [("suggest_bank_reco_matches", {"bank_name": "Nabil"})]
    if "voucher" in t or "electricity" in t or "esewa" in t:
        amount = 12500
        m = re.search(r"rs\.?\s*([\d,]+)", text, re.I)
        if m:
            amount = int(m.group(1).replace(",", ""))
        return [("draft_journal_voucher", {
            "voucher_type": "PV",
            "amount": amount,
            "debit_account": "Utilities",
            "credit_account": "eSewa",
            "narration": "Electricity bill",
        })]
    if "leave" in t or "cover" in t or "ram sir" in t:
        return [("plan_leave_and_cover", {"staff_name": "Ram", "days": 3, "leave_type": "Casual"})]
    if "payroll" in t and ("prepare" in t or "finalize" in t or "post" in t):
        return [("draft_monthly_payroll", {"bs_month_name": "Mangsir 2083"})]
    if "bhanda aghi" in t or ("attendance" in t and "leave" in t):
        return [("audit_payroll_preflight", {"bs_month_name": "Mangsir"})]
    if "नाफा" in text or "खर्च" in text or "profit" in t:
        return [("get_financial_statements", {
            "bs_year": 2083,
            "bs_month": 8,
            "compare_prior": True,
            "reply_lang": "ne" if "नाफा" in text else "en",
        })]
    if "overdue" in t or "defaulter" in t or "fee" in t:
        args = {"bucket": "over_3m"}
        m = re.search(r"class\s*(\d+)", text, re.I)
        if m:
            args["class_id"] = int(m.group(1))
        return [("query_fee_defaulters", args)]
    return []


def _normalize_args(name: str, args: dict) -> dict:
    args = dict(args or {})
    if name == "query_fee_defaulters":
        bucket = str(args.get("bucket") or "over_3m").lower()
        if "over" in bucket or ">" in bucket or "3" in bucket and "1" not in bucket:
            args["bucket"] = "over_3m"
        elif "1" in bucket:
            args["bucket"] = "1_to_3m"
        elif "under" in bucket or "<" in bucket:
            args["bucket"] = "under_1m"
        else:
            args["bucket"] = "over_3m"
    return args


def _estimate_cost(in_tokens: int, out_tokens: int) -> float:
    return round((in_tokens * 0.10 + out_tokens * 0.40) / 1_000_000, 6)


def _plan_with_gemini(role: str, message: str) -> tuple[list[tuple[str, dict]], int, int, str | None]:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=GEMINI_API_KEY)
    decls = [
        types.FunctionDeclaration(
            name=d["name"],
            description=d["description"],
            parameters=d["parameters"],
        )
        for d in TOOL_DECLS
    ]
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM + f"\nCaller role: {role}. School: {SCHOOL_ID}.",
        tools=[types.Tool(function_declarations=decls)],
        temperature=0.1,
    )
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=message,
        config=config,
    )
    in_tokens = 0
    out_tokens = 0
    usage = getattr(response, "usage_metadata", None)
    if usage:
        in_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
        out_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)

    planned: list[tuple[str, dict]] = []
    parts = response.candidates[0].content.parts or []
    for p in parts:
        fc = getattr(p, "function_call", None)
        if fc:
            planned.append((fc.name, _normalize_args(fc.name, dict(fc.args or {}))))

    if not planned and _blocked_intent(message):
        planned = _fallback_plan(message)

    note = None
    if not planned:
        # Model replied in text only — fall back to local router for demo reliability.
        planned = _fallback_plan(message)
        if planned:
            note = "Model returned text only; local router selected tools."
    return planned, in_tokens, out_tokens, note


def run_assistant(role: str, message: str) -> dict[str, Any]:
    started = time.perf_counter()
    message = (message or "").strip()
    steps: list[dict] = []
    tool_results: list[dict] = []
    draft_saved = None
    model_used = GEMINI_MODEL
    in_tokens = 0
    out_tokens = 0
    route = "gemini"

    if role == "teacher" and not _blocked_intent(message):
        result = {
            "kind": "refused",
            "title": "Not allowed for this sign-in",
            "message": (
                "This sign-in cannot open fees, pay, or the school bank. "
                "An accountant, HR, or the Principal can help. I did not look up any figure."
            ),
            "steps": [{
                "type": "gate",
                "title": "Role check",
                "detail": "Teacher role has no Finance/HR tools.",
            }],
            "worked_out": ["No pay figure was read.", "No bank balance was read."],
            "draft": None,
            "tools_called": [],
        }
        return _finish(role, message, result, started, model_used, in_tokens, out_tokens, route)

    planned: list[tuple[str, dict]] = []
    try:
        if not GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY missing")
        planned, in_tokens, out_tokens, note = _plan_with_gemini(role, message)
        steps.append({
            "type": "model",
            "title": "Gemini lite chose tools",
            "detail": ", ".join(name for name, _ in planned) or "(none)",
        })
        if note:
            steps.append({"type": "note", "title": "Router note", "detail": note})
    except Exception as exc:
        route = "fallback_router"
        steps.append({
            "type": "note",
            "title": "Model fallback",
            "detail": f"Gemini tool planning failed ({exc}). Using local tool router.",
        })
        planned = _fallback_plan(message)

    for name, args in planned:
        steps.append({
            "type": "tool_call",
            "title": name,
            "detail": json.dumps(args, ensure_ascii=False),
        })
        result = run_tool(SCHOOL_ID, role, name, args)
        tool_results.append({"name": name, "result": result})
        steps.append({
            "type": "tool_result",
            "title": result.get("title") or name,
            "detail": result.get("summary") or "",
            "ok": result.get("ok"),
            "blocked": result.get("blocked"),
            "worked_out": result.get("worked_out") or [],
        })
        if result.get("draft"):
            draft_saved = db.save_draft(result["draft"], role)
            steps.append({
                "type": "draft",
                "title": "Draft waiting for a person",
                "detail": f"{draft_saved['id']} · status waiting · not posted/sent",
            })

    if tool_results:
        final_text = tool_results[-1]["result"].get("summary") or ""
        title = tool_results[-1]["result"].get("title") or "Done"
        worked: list[str] = []
        for tr in tool_results:
            worked.extend(tr["result"].get("worked_out") or [])
        blocked = any(tr["result"].get("blocked") for tr in tool_results)
        kind = "refused" if blocked and not draft_saved else ("draft" if draft_saved else "answer")
    else:
        final_text = (
            "I can help with unpaid fees, fee reminders, vouchers, bank matches, "
            "pay checks before a month, and leave cover suggestions."
        )
        title = "How I can help"
        worked = []
        kind = "answer"

    public_draft = None
    if draft_saved:
        public_draft = {
            **(draft_saved.get("payload") or {}),
            "id": draft_saved["id"],
            "status": draft_saved.get("status"),
            "asked_by": draft_saved.get("asked_by"),
            "posted": False,
            "sent": False,
            "type": (draft_saved.get("payload") or {}).get("type"),
        }

    result = {
        "kind": kind,
        "title": title,
        "message": final_text,
        "steps": steps,
        "worked_out": worked,
        "draft": public_draft,
        "tools_called": [n for n, _ in planned],
        "route": route,
        "storage": db.storage_mode(),
    }
    return _finish(role, message, result, started, model_used, in_tokens, out_tokens, route)


def _finish(role, message, result, started, model_used, in_tokens, out_tokens, route):
    ms = int((time.perf_counter() - started) * 1000)
    cost = _estimate_cost(in_tokens, out_tokens)
    log = db.log_request({
        "role": role,
        "feature": result.get("title"),
        "user_message": message,
        "model": model_used if route == "gemini" else f"fallback/{model_used}",
        "tools_called": result.get("tools_called") or [],
        "latency_ms": ms,
        "input_tokens": in_tokens,
        "output_tokens": out_tokens,
        "cost_usd": cost,
        "result": result.get("kind"),
    })
    result.update({
        "trace_id": log["trace_id"],
        "ms": ms,
        "tokens": in_tokens + out_tokens,
        "input_tokens": in_tokens,
        "output_tokens": out_tokens,
        "cost": cost,
        "model": log.get("model"),
        "log_storage": log.get("_storage"),
    })
    return result
