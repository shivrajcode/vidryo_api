"""AI layer HTTP API. Owner: Shivraj.

Gateway
    POST /api/ai/run                 run a prompt through the gateway
    GET  /api/ai/tools               tools the caller's role may use
Cost meter (super_admin: all schools; school_admin: own school, read-only)
    GET  /api/ai/usage               usage + limits per school for a month
    GET  /api/ai/usage/tools         usage per tool
    GET  /api/ai/requests            latest logged requests (masked text, hidden from super_admin)
    PUT  /api/ai/limits/{school_id}  change a school's limits (super_admin)
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.auth import CurrentUser, User, require_roles
from app.modules.ai_layer import tools as _tools  # noqa: F401  (registers tool specs)
from app.modules.ai_layer.cost_meter import (
    SUPER_ADMIN,
    LimitsIn,
    MonthParam,
    RequestRow,
    SchoolUsage,
    ToolUsage,
    parse_month,
    scope_school,
    to_school_usage,
)
from app.modules.ai_layer.dependencies import AIRepo, Gateway
from app.modules.ai_layer.schemas import RunRequest, RunResponse, ToolOut

router = APIRouter()


# ---------------------------------------------------------------- gateway

@router.post("/run", response_model=RunResponse)
async def run(body: RunRequest, user: CurrentUser, gateway: Gateway) -> RunResponse:
    r = await gateway.run(user, body.tool_key, body.prompt)
    return RunResponse(
        request_id=r.request_id,
        tool_key=r.tool_key,
        route=r.route,
        text=r.text,
        model=r.model,
        input_tokens=r.input_tokens,
        output_tokens=r.output_tokens,
        cost_usd=r.cost_usd,
        latency_ms=r.latency_ms,
        limit_warning=r.limit_warning,
    )


@router.get("/tools", response_model=list[ToolOut])
async def tools(user: CurrentUser, gateway: Gateway) -> list[ToolOut]:
    return [
        ToolOut(key=t.key, name=t.name, module=t.module, max_route=t.default_route)
        for t in await gateway.allowed_tools(user)
    ]


# ---------------------------------------------------------------- cost meter

@router.get("/usage", response_model=list[SchoolUsage])
async def usage(user: CurrentUser, repo: AIRepo, month: MonthParam = None) -> list[SchoolUsage]:
    scope = scope_school(user, None)
    rows = await repo.cost_meter(parse_month(month))
    if scope is not None:
        rows = [r for r in rows if r["school_id"] == str(scope)]
    return [to_school_usage(r) for r in rows]


@router.get("/usage/tools", response_model=list[ToolUsage])
async def usage_by_tool(
    user: CurrentUser, repo: AIRepo, school_id: UUID | None = None, month: MonthParam = None
) -> list[ToolUsage]:
    scope = scope_school(user, school_id)
    return [ToolUsage(**r) for r in await repo.cost_meter_tools(scope, parse_month(month))]


@router.get("/requests", response_model=list[RequestRow])
async def recent_requests(
    user: CurrentUser,
    repo: AIRepo,
    school_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[RequestRow]:
    scope = scope_school(user, school_id)
    rows = [RequestRow(**r) for r in await repo.recent_requests(scope, limit)]
    if user.role == SUPER_ADMIN:
        # The platform admin sees usage, not what a school wrote about its students.
        for row in rows:
            if row.school_id is not None:
                row.request_summary = None
    return rows


@router.put("/limits/{school_id}", status_code=status.HTTP_204_NO_CONTENT)
async def update_limits(
    school_id: UUID,
    body: LimitsIn,
    repo: AIRepo,
    _: Annotated[User, Depends(require_roles("super_admin"))],
) -> None:
    if not await repo.school_exists(school_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "School not found")
    await repo.upsert_limits(school_id, body.to_limits())
