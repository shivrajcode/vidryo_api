"""The Vidyro AI gateway. Every AI feature in Vidyro goes through `AIGateway.run`.

Pipeline for one request:

    1. tool lookup         unknown -> 404, disabled -> 403
    2. role permission     not allowed -> 403            (logged: blocked_permission)
    3. no-AI handler       answer from code/data          (logged: route no_ai, cost 0)
    4. rule handler        answer from rules              (logged: route rule_based, cost 0)
    5. stop if the tool's max route is below "ai"         (logged: error)
    6. school limits       over limit + hard block -> 429 (logged: blocked_limit)
    7. mask names / IDs / phones / emails
    8. AI call             provider failure -> 503        (logged: error)
    9. unmask, compute cost in code, log                  (logged: success)

Every outcome writes exactly one row to ai_requests. Only masked text is
stored in request_summary / result_summary.

Usage from another module:

    from app.modules.ai_layer.dependencies import Gateway

    @router.post("/ask")
    async def ask(body: AskIn, user: CurrentUser, gateway: Gateway):
        result = await gateway.run(user, "parent_student_assistant", body.question)
        return {"answer": result.text}
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.core.auth import User
from app.core.config import Settings
from app.modules.ai_layer.cost import compute_cost
from app.modules.ai_layer.errors import (
    AIProviderError,
    CannotAnswer,
    GatewayError,
    InvalidRequest,
    LimitExceeded,
    PermissionDenied,
    ToolDisabled,
    ToolNotFound,
)
from app.modules.ai_layer.llm_client import ChatMessage, LLMClient, LLMError
from app.modules.ai_layer.masking import PiiMasker
from app.modules.ai_layer.registry import Handler, HandlerContext, ToolRegistry
from app.modules.ai_layer.repository import AIRepository
from app.modules.ai_layer.schemas import (
    ROUTE_LEVEL,
    GatewayResult,
    PiiTerm,
    RequestLog,
    RequestStatus,
    Route,
    SchoolLimits,
    Tool,
    UsageSnapshot,
)

logger = logging.getLogger("vidyro.ai.gateway")

SUPER_ADMIN = "super_admin"
_SUMMARY_CHARS = 500


@dataclass
class _Call:
    """Per-request state, so the pipeline steps stay small."""

    user: User
    tool_key: str
    prompt: str
    started: float
    masker: PiiMasker
    tool: Tool | None = None

    def elapsed_ms(self) -> int:
        return int((time.perf_counter() - self.started) * 1000)


class AIGateway:
    def __init__(
        self,
        repo: AIRepository,
        llm: LLMClient,
        registry: ToolRegistry,
        settings: Settings,
    ) -> None:
        self._repo = repo
        self._llm = llm
        self._registry = registry
        self._settings = settings

    # ------------------------------------------------------------------ public

    async def run(
        self,
        user: User,
        tool_key: str,
        prompt: str,
        *,
        context: dict[str, Any] | None = None,
        pii_terms: Iterable[PiiTerm] = (),
    ) -> GatewayResult:
        """Run one request through the gateway.

        prompt     user/feature text. May contain real names: they are masked here.
        context    structured data passed to no-AI / rule handlers (never sent to AI).
        pii_terms  extra names/IDs to mask on top of the school's student list.
        """
        prompt = (prompt or "").strip()
        if not prompt:
            raise InvalidRequest("Prompt is empty.")
        if len(prompt) > self._settings.ai_max_input_chars:
            raise InvalidRequest(
                f"Prompt is too long (max {self._settings.ai_max_input_chars} characters)."
            )

        call = _Call(
            user=user,
            tool_key=tool_key,
            prompt=prompt,
            started=time.perf_counter(),
            masker=await self._build_masker(user, pii_terms),
        )

        tool = await self._check_tool_and_permission(call)
        call.tool = tool
        spec = self._registry.get(tool.key)
        max_level = ROUTE_LEVEL[tool.default_route]
        hctx = HandlerContext(user=user, tool_key=tool.key, prompt=prompt, context=context or {})

        # cheapest first: code -> rules -> AI
        if spec.no_ai is not None:
            text = await self._run_handler(call, Route.NO_AI, spec.no_ai, hctx)
            if text is not None:
                return await self._local_success(call, Route.NO_AI, text)

        if spec.rule is not None and max_level >= ROUTE_LEVEL[Route.RULE_BASED]:
            text = await self._run_handler(call, Route.RULE_BASED, spec.rule, hctx)
            if text is not None:
                return await self._local_success(call, Route.RULE_BASED, text)

        if max_level < ROUTE_LEVEL[Route.AI]:
            request_id = await self._log(
                call, tool.default_route, RequestStatus.ERROR,
                error_message="No handler could answer and tool may not use AI",
            )
            raise CannotAnswer(request_id=request_id)

        limit_warning = await self._check_limits(call)
        return await self._call_ai(call, spec.system_prompt, spec.max_output_tokens,
                                   spec.temperature, limit_warning)

    async def allowed_tools(self, user: User) -> list[Tool]:
        tools = [t for t in await self._repo.list_tools() if t.is_active]
        if user.role == SUPER_ADMIN:
            return tools
        return [t for t in tools if await self._repo.is_allowed(user.role, t.key)]

    # ------------------------------------------------------------------ steps

    async def _build_masker(self, user: User, extra: Iterable[PiiTerm]) -> PiiMasker:
        terms: list[PiiTerm] = list(extra)
        if user.school_id is not None:
            terms.extend(await self._repo.get_pii_terms(user.school_id))
        return PiiMasker(terms)

    async def _check_tool_and_permission(self, call: _Call) -> Tool:
        tool = await self._repo.get_tool(call.tool_key)
        if tool is None:
            request_id = await self._log(
                call, Route.NO_AI, RequestStatus.ERROR, module="unknown",
                error_message=f"Unknown tool '{call.tool_key[:64]}'",
            )
            raise ToolNotFound(request_id=request_id)
        call.tool = tool

        if not tool.is_active:
            request_id = await self._log(
                call, tool.default_route, RequestStatus.BLOCKED_PERMISSION,
                error_message="Tool is disabled",
            )
            raise ToolDisabled(request_id=request_id)

        if call.user.role != SUPER_ADMIN and not await self._repo.is_allowed(call.user.role, tool.key):
            request_id = await self._log(
                call, tool.default_route, RequestStatus.BLOCKED_PERMISSION,
                error_message=f"Role '{call.user.role}' not allowed",
            )
            raise PermissionDenied(request_id=request_id)
        return tool

    async def _run_handler(self, call: _Call, route: Route, handler: Handler,
                           hctx: HandlerContext) -> str | None:
        try:
            return await handler(hctx)
        except GatewayError:
            raise
        except Exception:
            logger.exception("AI tool handler failed", extra={"tool_key": call.tool_key, "route": route.value})
            request_id = await self._log(call, route, RequestStatus.ERROR,
                                         error_message=f"{route.value} handler raised an error")
            raise GatewayError(request_id=request_id) from None

    async def _local_success(self, call: _Call, route: Route, text: str) -> GatewayResult:
        latency = call.elapsed_ms()
        request_id = await self._log(call, route, RequestStatus.SUCCESS, latency_ms=latency,
                                     result_text=text)
        return GatewayResult(request_id=request_id, tool_key=call.tool_key, route=route,
                             text=text, latency_ms=latency)

    async def _check_limits(self, call: _Call) -> bool:
        """Returns True if the school is past its alert threshold (but still allowed)."""
        school_id = call.user.school_id
        if school_id is None:  # super_admin acting at platform level
            return False
        limits = await self._repo.get_limits(school_id)
        usage = await self._repo.get_usage(school_id)

        if _is_exceeded(limits, usage):
            if limits.hard_block:
                request_id = await self._log(call, Route.AI, RequestStatus.BLOCKED_LIMIT,
                                             error_message="School AI limit reached")
                raise LimitExceeded(request_id=request_id)
            logger.warning("School over AI limit but hard_block is off",
                           extra={"school_id": str(school_id)})
            return True
        # +1 / +0 cost: would this request put the school past the alert threshold?
        return _past_threshold(limits, usage, extra_requests=1)

    async def _call_ai(self, call: _Call, system_prompt: str, max_tokens: int | None,
                       temperature: float | None, limit_warning: bool) -> GatewayResult:
        masked_prompt = call.masker.mask(call.prompt)
        messages = [
            ChatMessage("system", call.masker.mask(system_prompt)),
            ChatMessage("user", masked_prompt),
        ]
        try:
            result = await self._llm.complete(messages, max_output_tokens=max_tokens,
                                              temperature=temperature)
        except LLMError as e:
            logger.warning("AI provider call failed: %s", e, extra={"tool_key": call.tool_key})
            request_id = await self._log(
                call, Route.AI, RequestStatus.ERROR,
                model_id=await self._known_model(self._settings.ai_default_model),
                latency_ms=call.elapsed_ms(), error_message=str(e)[:500],
            )
            raise AIProviderError(request_id=request_id) from None

        text = call.masker.unmask(result.text)
        price = await self._repo.get_model_price(result.model)
        if price is None:
            logger.warning("No price in ai_models for model; cost logged as 0",
                           extra={"model": result.model})
        cost = compute_cost(price, result.input_tokens, result.output_tokens)
        latency = call.elapsed_ms()

        request_id = await self._log(
            call, Route.AI, RequestStatus.SUCCESS,
            model_id=price.id if price else None,
            input_tokens=result.input_tokens, output_tokens=result.output_tokens,
            cost_usd=cost, latency_ms=latency, result_text=text,
        )
        return GatewayResult(
            request_id=request_id, tool_key=call.tool_key, route=Route.AI, text=text,
            model=result.model, input_tokens=result.input_tokens,
            output_tokens=result.output_tokens, cost_usd=cost, latency_ms=latency,
            limit_warning=limit_warning,
        )

    # ------------------------------------------------------------------ logging

    async def _known_model(self, model_id: str) -> str | None:
        price = await self._repo.get_model_price(model_id)
        return price.id if price else None

    async def _log(
        self,
        call: _Call,
        route: Route,
        status: RequestStatus,
        *,
        module: str | None = None,
        model_id: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_usd: Decimal = Decimal("0"),
        latency_ms: int | None = None,
        error_message: str | None = None,
        result_text: str | None = None,
    ) -> str | None:
        """Write one ai_requests row. Never raises: a logging failure must not
        hide the real outcome from the user, but it is reported loudly."""
        tool = call.tool
        log = RequestLog(
            school_id=call.user.school_id,
            user_id=call.user.id,
            role=call.user.role,
            tool_key=tool.key if tool else None,
            module=module or (tool.module if tool else "unknown"),
            route=route,
            status=status,
            model_id=model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
            latency_ms=latency_ms if latency_ms is not None else call.elapsed_ms(),
            error_message=error_message,
            pii_masked=True,
            request_summary=call.masker.mask(call.prompt)[:_SUMMARY_CHARS],
            result_summary=call.masker.mask(result_text)[:_SUMMARY_CHARS] if result_text else None,
        )
        try:
            return await self._repo.insert_log(log)
        except Exception:
            logger.exception("Failed to write ai_requests log",
                             extra={"tool_key": log.tool_key, "status": status.value})
            return None


# ---------------------------------------------------------------------- helpers

def _is_exceeded(limits: SchoolLimits, usage: UsageSnapshot) -> bool:
    return (
        (limits.monthly_cost_limit_usd > 0 and usage.month_cost_usd >= limits.monthly_cost_limit_usd)
        or usage.month_ai_requests >= limits.monthly_request_limit
        or usage.day_ai_requests >= limits.daily_request_limit
    )


def _past_threshold(limits: SchoolLimits, usage: UsageSnapshot, *, extra_requests: int) -> bool:
    pct = Decimal(limits.alert_threshold_pct) / 100
    checks = [
        (usage.month_ai_requests + extra_requests, limits.monthly_request_limit),
        (usage.day_ai_requests + extra_requests, limits.daily_request_limit),
    ]
    if limits.monthly_cost_limit_usd > 0:
        checks.append((usage.month_cost_usd, limits.monthly_cost_limit_usd))
    return any(Decimal(used) >= Decimal(limit) * pct for used, limit in checks if limit > 0)
