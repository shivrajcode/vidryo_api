"""All database access for the AI gateway.

The gateway depends on the `AIRepository` protocol only; production uses
`SupabaseAIRepository`, tests use an in-memory fake.
"""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from supabase import AsyncClient

from app.core.cache import TTLCache
from app.modules.ai_layer.schemas import (
    ModelPrice,
    PiiKind,
    PiiTerm,
    RequestLog,
    Route,
    SchoolLimits,
    Tool,
    UsageSnapshot,
)

logger = logging.getLogger("vidyro.ai.repository")

_PAGE = 1000  # PostgREST default max rows per request


class AIRepository(Protocol):
    async def get_tool(self, key: str) -> Tool | None: ...
    async def list_tools(self) -> list[Tool]: ...
    async def is_allowed(self, role: str, tool_key: str) -> bool: ...
    async def get_model_price(self, model_id: str) -> ModelPrice | None: ...
    async def get_limits(self, school_id: UUID) -> SchoolLimits: ...
    async def get_usage(self, school_id: UUID) -> UsageSnapshot: ...
    async def get_pii_terms(self, school_id: UUID) -> list[PiiTerm]: ...
    async def insert_log(self, log: RequestLog) -> str | None: ...


class SupabaseAIRepository:
    def __init__(self, client: AsyncClient, *, cache_ttl: float, limits_ttl: float) -> None:
        self._sb = client
        self._tools: TTLCache[dict[str, Tool]] = TTLCache(cache_ttl)
        self._perms: TTLCache[frozenset[tuple[str, str]]] = TTLCache(cache_ttl)
        self._models: TTLCache[dict[str, ModelPrice]] = TTLCache(cache_ttl)
        self._limits: TTLCache[SchoolLimits] = TTLCache(limits_ttl)
        self._pii: TTLCache[list[PiiTerm]] = TTLCache(cache_ttl, max_entries=256)

    # ---------- tools ----------
    async def _all_tools(self) -> dict[str, Tool]:
        async def load() -> dict[str, Tool]:
            res = await self._sb.table("ai_tools").select(
                "key, name, module, default_route, is_active"
            ).execute()
            return {
                r["key"]: Tool(
                    key=r["key"],
                    name=r["name"],
                    module=r["module"],
                    default_route=Route(r["default_route"]),
                    is_active=r["is_active"],
                )
                for r in res.data or []
            }

        return await self._tools.get_or_load("all", load)

    async def get_tool(self, key: str) -> Tool | None:
        return (await self._all_tools()).get(key)

    async def list_tools(self) -> list[Tool]:
        return sorted((await self._all_tools()).values(), key=lambda t: t.key)

    # ---------- permissions ----------
    async def is_allowed(self, role: str, tool_key: str) -> bool:
        async def load() -> frozenset[tuple[str, str]]:
            res = await self._sb.table("ai_role_permissions").select("role, tool_key").eq(
                "allowed", True
            ).execute()
            return frozenset((r["role"], r["tool_key"]) for r in res.data or [])

        return (role, tool_key) in await self._perms.get_or_load("all", load)

    # ---------- model prices ----------
    async def get_model_price(self, model_id: str) -> ModelPrice | None:
        async def load() -> dict[str, ModelPrice]:
            res = await self._sb.table("ai_models").select(
                "id, input_cost_per_mtok, output_cost_per_mtok"
            ).eq("is_active", True).execute()
            return {
                r["id"]: ModelPrice(
                    id=r["id"],
                    input_cost_per_mtok=Decimal(str(r["input_cost_per_mtok"])),
                    output_cost_per_mtok=Decimal(str(r["output_cost_per_mtok"])),
                )
                for r in res.data or []
            }

        return (await self._models.get_or_load("all", load)).get(model_id)

    # ---------- limits & usage ----------
    async def get_limits(self, school_id: UUID) -> SchoolLimits:
        async def load() -> SchoolLimits:
            res = await (
                self._sb.table("school_ai_limits")
                .select("monthly_cost_limit_usd, monthly_request_limit, daily_request_limit, alert_threshold_pct, hard_block")
                .eq("school_id", str(school_id))
                .limit(1)
                .execute()
            )
            if not res.data:
                return SchoolLimits()  # table defaults
            r = res.data[0]
            return SchoolLimits(
                monthly_cost_limit_usd=Decimal(str(r["monthly_cost_limit_usd"])),
                monthly_request_limit=r["monthly_request_limit"],
                daily_request_limit=r["daily_request_limit"],
                alert_threshold_pct=r["alert_threshold_pct"],
                hard_block=r["hard_block"],
            )

        return await self._limits.get_or_load(school_id, load)

    async def get_usage(self, school_id: UUID) -> UsageSnapshot:
        # never cached: limits must see the latest usage
        res = await self._sb.rpc("ai_usage_snapshot", {"p_school_id": str(school_id)}).execute()
        row = (res.data or [{}])[0]
        return UsageSnapshot(
            month_cost_usd=Decimal(str(row.get("month_cost_usd") or 0)),
            month_ai_requests=int(row.get("month_ai_requests") or 0),
            day_ai_requests=int(row.get("day_ai_requests") or 0),
        )

    # ---------- masking terms ----------
    async def get_pii_terms(self, school_id: UUID) -> list[PiiTerm]:
        async def load() -> list[PiiTerm]:
            terms: list[PiiTerm] = []
            start = 0
            while True:
                res = await (
                    self._sb.table("students")
                    .select("full_name, student_code")
                    .eq("school_id", str(school_id))
                    .order("id")
                    .range(start, start + _PAGE - 1)
                    .execute()
                )
                rows = res.data or []
                for r in rows:
                    terms.append(PiiTerm(PiiKind.STUDENT, r["full_name"]))
                    terms.append(PiiTerm(PiiKind.ID, r["student_code"]))
                if len(rows) < _PAGE:
                    return terms
                start += _PAGE

        return await self._pii.get_or_load(school_id, load)

    # ---------- cost meter (read side, not used by the gateway) ----------
    async def cost_meter(self, month: date | None) -> list[dict]:
        res = await self._sb.rpc("ai_cost_meter", {"p_month": month.isoformat() if month else None}).execute()
        return res.data or []

    async def cost_meter_tools(self, school_id: UUID | None, month: date | None) -> list[dict]:
        res = await self._sb.rpc("ai_cost_meter_tools", {
            "p_school_id": str(school_id) if school_id else None,
            "p_month": month.isoformat() if month else None,
        }).execute()
        return res.data or []

    async def recent_requests(self, school_id: UUID | None, limit: int) -> list[dict]:
        q = self._sb.table("ai_requests").select(
            "id, created_at, school_id, role, tool_key, module, route, status, model_id, "
            "input_tokens, output_tokens, cost_usd, latency_ms, error_message, request_summary"
        )
        if school_id is not None:
            q = q.eq("school_id", str(school_id))
        res = await q.order("created_at", desc=True).limit(limit).execute()
        return res.data or []

    async def school_exists(self, school_id: UUID) -> bool:
        res = await self._sb.table("schools").select("id").eq("id", str(school_id)).limit(1).execute()
        return bool(res.data)

    async def upsert_limits(self, school_id: UUID, limits: SchoolLimits) -> None:
        await self._sb.table("school_ai_limits").upsert({
            "school_id": str(school_id),
            "monthly_cost_limit_usd": str(limits.monthly_cost_limit_usd),
            "monthly_request_limit": limits.monthly_request_limit,
            "daily_request_limit": limits.daily_request_limit,
            "alert_threshold_pct": limits.alert_threshold_pct,
            "hard_block": limits.hard_block,
        }, on_conflict="school_id").execute()
        self._limits.invalidate(school_id)  # gateway sees new limits immediately

    # ---------- logging ----------
    async def insert_log(self, log: RequestLog) -> str | None:
        row = {
            "school_id": str(log.school_id) if log.school_id else None,
            "user_id": str(log.user_id) if log.user_id else None,
            "role": log.role,
            "tool_key": log.tool_key,
            "module": log.module,
            "route": log.route.value,
            "model_id": log.model_id,
            "input_tokens": log.input_tokens,
            "output_tokens": log.output_tokens,
            "cost_usd": str(log.cost_usd),
            "latency_ms": log.latency_ms,
            "status": log.status.value,
            "error_message": log.error_message,
            "pii_masked": log.pii_masked,
            "request_summary": log.request_summary,
            "result_summary": log.result_summary,
        }
        res = await self._sb.table("ai_requests").insert(row).execute()
        return res.data[0]["id"] if res.data else None
