"""Pydantic request/response models for monitoring (owner: Raj Krishna)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class ModuleInfo(BaseModel):
    module: str
    owner: str
    you: str


class TableStatus(BaseModel):
    table: str
    ready: bool
    row_count: int | None = Field(None, description="None when the table cannot be read")
    note: str | None = None


class MonitoringStatus(BaseModel):
    module: str = "monitoring"
    status: str = Field(description="'ok' when every table is readable, otherwise 'degraded'")
    tables: list[TableStatus]
    generated_at: datetime


class AIUsageSummary(BaseModel):
    school_id: UUID | None = Field(None, description="None = all schools (super_admin only)")
    period_days: int
    since: datetime
    total_requests: int
    successful_requests: int = Field(description="status = success")
    failed_requests: int = Field(description="status = error")
    blocked_requests: int = Field(description="blocked by permission or by school limit")
    input_tokens: int
    output_tokens: int
    total_cost_usd: float
    avg_latency_ms: float | None = Field(None, description="Average over requests that recorded a latency; None if none did")
    latency_samples: int = Field(description="How many requests had a latency value")
    truncated: bool = Field(False, description="True if the row limit was hit, so numbers are partial")


class AIToolUsage(BaseModel):
    tool_key: str | None
    module: str
    requests: int
    successful_requests: int
    failed_requests: int
    total_tokens: int
    total_cost_usd: float
    avg_latency_ms: float | None


class AIUsageByTool(BaseModel):
    school_id: UUID | None
    period_days: int
    items: list[AIToolUsage]
    truncated: bool = False


class AIMonthUsage(BaseModel):
    month: str = Field(description="YYYY-MM (UTC)")
    requests: int
    failed_requests: int
    total_tokens: int
    total_cost_usd: float


class AIUsageMonthly(BaseModel):
    school_id: UUID | None
    months: int
    items: list[AIMonthUsage]
    truncated: bool = False
