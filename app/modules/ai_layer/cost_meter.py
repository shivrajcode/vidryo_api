"""Cost meter: AI usage and limits per school.

Who sees what:
    super_admin   every school, can change limits
    school_admin  own school only, read-only
    others        no access
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import HTTPException, Query, status
from pydantic import BaseModel, Field, model_validator

from app.core.auth import User
from app.modules.ai_layer.schemas import SchoolLimits

SUPER_ADMIN = "super_admin"
SCHOOL_ADMIN = "school_admin"

MonthParam = Annotated[
    str | None,
    Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM (Nepal time). Default: this month."),
]


# ---------------------------------------------------------------- models

class SchoolUsage(BaseModel):
    school_id: UUID
    school_name: str
    school_code: str
    month: date
    total_requests: int
    ai_calls: int
    rule_based_calls: int
    no_ai_calls: int
    blocked_requests: int
    error_requests: int
    input_tokens: int
    output_tokens: int
    total_cost_usd: Decimal
    avg_latency_ms: int | None
    today_ai_calls: int
    monthly_cost_limit_usd: Decimal
    monthly_request_limit: int
    daily_request_limit: int
    alert_threshold_pct: int
    hard_block: bool
    # derived
    pct_cost_limit: float
    pct_request_limit: float
    pct_daily_limit: float
    state: str  # ok | warning | over_limit


class ToolUsage(BaseModel):
    tool_key: str
    module: str
    total_requests: int
    ai_calls: int
    blocked_requests: int
    error_requests: int
    input_tokens: int
    output_tokens: int
    total_cost_usd: Decimal
    avg_latency_ms: int | None


class RequestRow(BaseModel):
    id: UUID
    created_at: str
    school_id: UUID | None
    role: str | None
    tool_key: str | None
    module: str
    route: str
    status: str
    model_id: str | None
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    latency_ms: int | None
    error_message: str | None
    request_summary: str | None  # masked text only


class LimitsIn(BaseModel):
    monthly_cost_limit_usd: Decimal = Field(ge=0, le=100000, decimal_places=2)
    monthly_request_limit: int = Field(ge=0, le=10_000_000)
    daily_request_limit: int = Field(ge=0, le=1_000_000)
    alert_threshold_pct: int = Field(ge=1, le=100)
    hard_block: bool = True

    @model_validator(mode="after")
    def daily_within_monthly(self) -> "LimitsIn":
        if self.daily_request_limit > self.monthly_request_limit:
            raise ValueError("daily_request_limit cannot be more than monthly_request_limit")
        return self

    def to_limits(self) -> SchoolLimits:
        return SchoolLimits(**self.model_dump())


# ---------------------------------------------------------------- access rules

def require_meter_access(user: User) -> None:
    if user.role not in (SUPER_ADMIN, SCHOOL_ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only administrators can view AI usage")


def scope_school(user: User, requested: UUID | None) -> UUID | None:
    """Which school's data the caller may see. None = all schools (super_admin only)."""
    require_meter_access(user)
    if user.role == SUPER_ADMIN:
        return requested
    if requested is not None and requested != user.school_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only view your own school")
    return user.school_id


def parse_month(month: str | None) -> date | None:
    if month is None:
        return None
    y, m = month.split("-")
    return date(int(y), int(m), 1)


# ---------------------------------------------------------------- shaping

def _pct(used: Decimal | int, limit: Decimal | int) -> float:
    return round(float(Decimal(used) * 100 / Decimal(limit)), 1) if limit else 0.0


def to_school_usage(row: dict) -> SchoolUsage:
    cost = Decimal(str(row["total_cost_usd"]))
    cost_limit = Decimal(str(row["monthly_cost_limit_usd"]))
    pct_cost = _pct(cost, cost_limit)
    pct_req = _pct(row["ai_calls"], row["monthly_request_limit"])
    pct_day = _pct(row["today_ai_calls"], row["daily_request_limit"])
    worst = max(pct_cost, pct_req, pct_day)
    state = "over_limit" if worst >= 100 else "warning" if worst >= row["alert_threshold_pct"] else "ok"
    return SchoolUsage(
        **{**row, "total_cost_usd": cost, "monthly_cost_limit_usd": cost_limit,
           "avg_latency_ms": int(row["avg_latency_ms"]) if row["avg_latency_ms"] is not None else None},
        pct_cost_limit=pct_cost, pct_request_limit=pct_req, pct_daily_limit=pct_day, state=state,
    )
