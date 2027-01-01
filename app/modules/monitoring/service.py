"""Business logic for monitoring (owner: Raj Krishna).

Rules:
- Always filter queries by user.school_id.
- Numbers (totals, averages, counts) are computed here in code, never by AI.
- Every AI call must be logged to the ai_requests table.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status

from app.core.auth import User

PAGE_SIZE = 1000
MAX_ROWS = 20000  # safety limit per request

# Only numeric / label columns. Never the *_summary or error_message text columns.
AI_COLUMNS = "school_id, tool_key, module, status, input_tokens, output_tokens, cost_usd, latency_ms, created_at"

MONITORED_TABLES = ["test_cases", "test_runs", "perf_measurements", "ai_requests"]


class MonitoringDataError(Exception):
    """The database could not be read. Details are kept out of API responses."""


def resolve_school_scope(user: User, requested_school_id: UUID | None) -> UUID | None:
    """Which school's data may this user see?

    - super_admin: the requested school, or None meaning all schools.
    - everyone else: only their own school. Asking for another school is refused.
    school_id NEVER comes from a request body.
    """
    if user.role == "super_admin":
        return requested_school_id
    if user.school_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account has no school")
    if requested_school_id is not None and requested_school_id != user.school_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only view your own school")
    return user.school_id


async def fetch_ai_rows(sb, school_id: UUID | None, since: datetime) -> tuple[list[dict], bool]:
    """Read ai_requests rows since a date. Returns (rows, truncated)."""
    rows: list[dict] = []
    start = 0
    try:
        while start < MAX_ROWS:
            query = sb.table("ai_requests").select(AI_COLUMNS).gte("created_at", since.isoformat())
            if school_id is not None:
                query = query.eq("school_id", str(school_id))
            res = await query.order("created_at", desc=True).range(start, start + PAGE_SIZE - 1).execute()
            batch = res.data or []
            rows.extend(batch)
            if len(batch) < PAGE_SIZE:
                return rows, False
            start += PAGE_SIZE
    except Exception as exc:  # noqa: BLE001
        raise MonitoringDataError("Could not read ai_requests") from exc
    return rows, True


def _num(value) -> Decimal:
    return Decimal(str(value)) if value is not None else Decimal(0)


def _avg_latency(rows: list[dict]) -> tuple[float | None, int]:
    values = [r["latency_ms"] for r in rows if r.get("latency_ms") is not None]
    if not values:
        return None, 0
    return round(sum(values) / len(values), 1), len(values)


def summarize(rows: list[dict]) -> dict:
    avg, samples = _avg_latency(rows)
    return {
        "total_requests": len(rows),
        "successful_requests": sum(1 for r in rows if r["status"] == "success"),
        "failed_requests": sum(1 for r in rows if r["status"] == "error"),
        "blocked_requests": sum(1 for r in rows if r["status"] in ("blocked_permission", "blocked_limit")),
        "input_tokens": sum(int(r.get("input_tokens") or 0) for r in rows),
        "output_tokens": sum(int(r.get("output_tokens") or 0) for r in rows),
        "total_cost_usd": float(sum((_num(r.get("cost_usd")) for r in rows), Decimal(0))),
        "avg_latency_ms": avg,
        "latency_samples": samples,
    }


def group_by_tool(rows: list[dict]) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r.get("tool_key"), r["module"])].append(r)
    items = []
    for (tool_key, module), g in groups.items():
        avg, _ = _avg_latency(g)
        items.append(
            {
                "tool_key": tool_key,
                "module": module,
                "requests": len(g),
                "successful_requests": sum(1 for r in g if r["status"] == "success"),
                "failed_requests": sum(1 for r in g if r["status"] == "error"),
                "total_tokens": sum(int(r.get("input_tokens") or 0) + int(r.get("output_tokens") or 0) for r in g),
                "total_cost_usd": float(sum((_num(r.get("cost_usd")) for r in g), Decimal(0))),
                "avg_latency_ms": avg,
            }
        )
    items.sort(key=lambda i: (-i["requests"], i["module"], i["tool_key"] or ""))
    return items


def group_by_month(rows: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[str(r["created_at"])[:7]].append(r)
    items = []
    for month in sorted(groups):
        g = groups[month]
        items.append(
            {
                "month": month,
                "requests": len(g),
                "failed_requests": sum(1 for r in g if r["status"] == "error"),
                "total_tokens": sum(int(r.get("input_tokens") or 0) + int(r.get("output_tokens") or 0) for r in g),
                "total_cost_usd": float(sum((_num(r.get("cost_usd")) for r in g), Decimal(0))),
            }
        )
    return items


def days_ago(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


def start_of_month(months_back: int) -> datetime:
    """First day (UTC) of the month, `months_back - 1` months before this one."""
    now = datetime.now(timezone.utc)
    index = now.year * 12 + (now.month - 1) - (months_back - 1)
    return datetime(index // 12, index % 12 + 1, 1, tzinfo=timezone.utc)


async def table_status(sb, school_id: UUID | None) -> list[dict]:
    out = []
    for table in MONITORED_TABLES:
        try:
            query = sb.table(table).select("id", count="exact")
            if table == "ai_requests" and school_id is not None:
                query = query.eq("school_id", str(school_id))
            res = await query.limit(1).execute()
            out.append({"table": table, "ready": True, "row_count": res.count if res.count is not None else len(res.data or [])})
        except Exception:  # noqa: BLE001
            out.append(
                {
                    "table": table,
                    "ready": False,
                    "row_count": None,
                    "note": "Table not readable. Has the migration been applied?",
                }
            )
    ai = next(t for t in out if t["table"] == "ai_requests")
    if ai["ready"] and ai["row_count"] == 0:
        ai["note"] = "No AI requests logged yet. Statistics will be zero until the AI module logs requests."
    return out
