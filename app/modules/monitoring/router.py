"""AI usage/cost/latency monitoring, shared test runner, performance measurements.
Owner: Raj Krishna
Tables: ai_requests (read), test_cases, test_runs, perf_measurements
"""

# from fastapi import APIRouter

# from app.core.auth import CurrentUser

# router = APIRouter()


# @router.get("/")
# async def module_info(user: CurrentUser) -> dict:
#     # Placeholder: replace with this module's real endpoints.
#     return {"module": "monitoring", "owner": "Raj Krishna", "you": user.role}


from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.auth import CurrentUser, User, require_roles
from app.core.supabase import get_supabase
from app.modules.monitoring import service
from app.modules.monitoring.schemas import (
    AIUsageByTool,
    AIUsageMonthly,
    AIUsageSummary,
    ModuleInfo,
    MonitoringStatus,
)

router = APIRouter()

# AI totals only, no student data, so the platform admin may see them too.
MonitoringUser = Annotated[User, Depends(require_roles("school_admin", "super_admin"))]

SchoolIdQuery = Annotated[
    UUID | None,
    Query(description="super_admin only: look at one school. Other roles may only pass their own school."),
]


def _db_unavailable() -> HTTPException:
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Monitoring data is temporarily unavailable")


@router.get("/", response_model=ModuleInfo)
async def module_info(user: CurrentUser) -> dict:
    return {"module": "monitoring", "owner": "Raj Krishna", "you": user.role}


@router.get("/status", response_model=MonitoringStatus)
async def monitoring_status(user: MonitoringUser, school_id: SchoolIdQuery = None) -> dict:
    """Is the monitoring database ready? Lists each table and its row count."""
    scope = service.resolve_school_scope(user, school_id)
    tables = await service.table_status(get_supabase(), scope)
    return {
        "module": "monitoring",
        "status": "ok" if all(t["ready"] for t in tables) else "degraded",
        "tables": tables,
        "generated_at": datetime.now(timezone.utc),
    }


@router.get("/ai-usage/summary", response_model=AIUsageSummary)
async def ai_usage_summary(
    user: MonitoringUser,
    days: Annotated[int, Query(ge=1, le=365, description="Look back this many days")] = 30,
    school_id: SchoolIdQuery = None,
) -> dict:
    """Totals for AI requests: success/failed, tokens, cost (USD) and average latency."""
    scope = service.resolve_school_scope(user, school_id)
    since = service.days_ago(days)
    try:
        rows, truncated = await service.fetch_ai_rows(get_supabase(), scope, since)
    except service.MonitoringDataError:
        raise _db_unavailable()
    return {"school_id": scope, "period_days": days, "since": since, "truncated": truncated, **service.summarize(rows)}


@router.get("/ai-usage/by-tool", response_model=AIUsageByTool)
async def ai_usage_by_tool(
    user: MonitoringUser,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    school_id: SchoolIdQuery = None,
) -> dict:
    """Usage grouped by AI tool (feature)."""
    scope = service.resolve_school_scope(user, school_id)
    try:
        rows, truncated = await service.fetch_ai_rows(get_supabase(), scope, service.days_ago(days))
    except service.MonitoringDataError:
        raise _db_unavailable()
    return {"school_id": scope, "period_days": days, "items": service.group_by_tool(rows), "truncated": truncated}


@router.get("/ai-usage/monthly", response_model=AIUsageMonthly)
async def ai_usage_monthly(
    user: MonitoringUser,
    months: Annotated[int, Query(ge=1, le=12, description="How many calendar months, including this one")] = 6,
    school_id: SchoolIdQuery = None,
) -> dict:
    """Month-by-month trend of requests, failures, tokens and cost."""
    scope = service.resolve_school_scope(user, school_id)
    try:
        rows, truncated = await service.fetch_ai_rows(get_supabase(), scope, service.start_of_month(months))
    except service.MonitoringDataError:
        raise _db_unavailable()
    return {"school_id": scope, "months": months, "items": service.group_by_month(rows), "truncated": truncated}
