"""Types shared by the AI gateway and its HTTP API."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import IntEnum, StrEnum
from uuid import UUID

from pydantic import BaseModel, Field


class Route(StrEnum):
    NO_AI = "no_ai"
    RULE_BASED = "rule_based"
    AI = "ai"


# Order used to decide how far a tool may escalate.
ROUTE_LEVEL: dict[Route, int] = {Route.NO_AI: 0, Route.RULE_BASED: 1, Route.AI: 2}


class RequestStatus(StrEnum):
    SUCCESS = "success"
    ERROR = "error"
    BLOCKED_PERMISSION = "blocked_permission"
    BLOCKED_LIMIT = "blocked_limit"


# ---------- reference data (rows from the DB) ----------

@dataclass(frozen=True)
class Tool:
    key: str
    name: str
    module: str
    default_route: Route  # highest route this tool may use
    is_active: bool


@dataclass(frozen=True)
class ModelPrice:
    id: str
    input_cost_per_mtok: Decimal
    output_cost_per_mtok: Decimal


@dataclass(frozen=True)
class SchoolLimits:
    monthly_cost_limit_usd: Decimal = Decimal("10.00")
    monthly_request_limit: int = 5000
    daily_request_limit: int = 500
    alert_threshold_pct: int = 80
    hard_block: bool = True


@dataclass(frozen=True)
class UsageSnapshot:
    month_cost_usd: Decimal
    month_ai_requests: int
    day_ai_requests: int


class PiiKind(IntEnum):
    """Order matters only for readability of tokens."""

    STUDENT = 1
    ID = 2
    PERSON = 3


@dataclass(frozen=True)
class PiiTerm:
    kind: PiiKind
    value: str


# ---------- the log row ----------

@dataclass
class RequestLog:
    school_id: UUID | None
    user_id: UUID | None
    role: str | None
    tool_key: str | None
    module: str
    route: Route
    status: RequestStatus
    model_id: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal("0")
    latency_ms: int | None = None
    error_message: str | None = None
    pii_masked: bool = False
    request_summary: str | None = None
    result_summary: str | None = None


# ---------- gateway result ----------

@dataclass(frozen=True)
class GatewayResult:
    request_id: str | None
    tool_key: str
    route: Route
    text: str
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal("0")
    latency_ms: int = 0
    limit_warning: bool = False
    data: dict = field(default_factory=dict)


# ---------- HTTP API models ----------

class RunRequest(BaseModel):
    tool_key: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9_]+$")
    prompt: str = Field(min_length=1, max_length=8000)


class RunResponse(BaseModel):
    request_id: str | None
    tool_key: str
    route: Route
    text: str
    model: str | None
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    latency_ms: int
    limit_warning: bool


class ToolOut(BaseModel):
    key: str
    name: str
    module: str
    max_route: Route
