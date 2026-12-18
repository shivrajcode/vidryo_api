"""Gateway behaviour with an in-memory repository and a fake AI provider."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.core.auth import User
from app.core.config import Settings
from app.modules.ai_layer.cost import compute_cost
from app.modules.ai_layer.errors import (
    AIProviderError,
    CannotAnswer,
    InvalidRequest,
    LimitExceeded,
    PermissionDenied,
    ToolDisabled,
    ToolNotFound,
)
from app.modules.ai_layer.gateway import AIGateway
from app.modules.ai_layer.llm_client import ChatMessage, LLMError, LLMResult
from app.modules.ai_layer.registry import HandlerContext, ToolRegistry, ToolSpec
from app.modules.ai_layer.schemas import (
    ModelPrice,
    PiiKind,
    PiiTerm,
    RequestLog,
    RequestStatus,
    Route,
    SchoolLimits,
    Tool,
    UsageSnapshot,
)

pytestmark = pytest.mark.anyio

SCHOOL_A = uuid4()
MODEL = "test/model"


# ---------------------------------------------------------------- fakes

class FakeRepo:
    def __init__(self) -> None:
        self.tools = {
            "chat": Tool("chat", "Chat", "ai_layer", Route.AI, True),
            "rules_only": Tool("rules_only", "Rules", "notifications", Route.RULE_BASED, True),
            "lookup_only": Tool("lookup_only", "Lookup", "operations", Route.NO_AI, True),
            "off": Tool("off", "Off", "ai_layer", Route.AI, False),
        }
        self.perms = {("teacher", "chat"), ("teacher", "rules_only"), ("teacher", "lookup_only"),
                      ("teacher", "off")}
        self.prices = {MODEL: ModelPrice(MODEL, Decimal("0.50"), Decimal("1.50"))}
        self.limits = SchoolLimits()
        self.usage = UsageSnapshot(Decimal("0"), 0, 0)
        self.terms = [PiiTerm(PiiKind.STUDENT, "Ram Sharma"), PiiTerm(PiiKind.ID, "STU-001")]
        self.logs: list[RequestLog] = []
        self.fail_log_insert = False

    async def get_tool(self, key): return self.tools.get(key)
    async def list_tools(self): return list(self.tools.values())
    async def is_allowed(self, role, tool_key): return (role, tool_key) in self.perms
    async def get_model_price(self, model_id): return self.prices.get(model_id)
    async def get_limits(self, school_id): return self.limits
    async def get_usage(self, school_id): return self.usage
    async def get_pii_terms(self, school_id): return self.terms

    async def insert_log(self, log):
        if self.fail_log_insert:
            raise RuntimeError("db down")
        self.logs.append(log)
        return str(uuid4())


class FakeLLM:
    def __init__(self, reply: str = "Well done [STUDENT_1]!", error: LLMError | None = None):
        self.reply = reply
        self.error = error
        self.calls: list[list[ChatMessage]] = []

    async def complete(self, messages, **_):
        self.calls.append(messages)
        if self.error:
            raise self.error
        return LLMResult(text=self.reply, model=MODEL, input_tokens=1000, output_tokens=200)

    async def aclose(self): ...


def make_user(role: str = "teacher", school_id: UUID | None = SCHOOL_A) -> User:
    return User(id=uuid4(), school_id=school_id, role=role, full_name="T", preferred_language="en")


def make_gateway(repo=None, llm=None, registry=None) -> tuple[AIGateway, FakeRepo, FakeLLM]:
    repo = repo or FakeRepo()
    llm = llm or FakeLLM()
    settings = Settings(_env_file=None)
    return AIGateway(repo, llm, registry or ToolRegistry(), settings), repo, llm


# ---------------------------------------------------------------- permissions & tools

async def test_role_not_allowed_is_blocked_and_logged():
    gw, repo, llm = make_gateway()
    with pytest.raises(PermissionDenied) as exc:
        await gw.run(make_user("parent"), "chat", "hello there")
    assert exc.value.request_id
    assert repo.logs[-1].status is RequestStatus.BLOCKED_PERMISSION
    assert llm.calls == []


async def test_super_admin_can_use_any_tool():
    gw, repo, _ = make_gateway()
    r = await gw.run(make_user("super_admin", school_id=None), "chat", "summarise usage")
    assert r.route is Route.AI
    assert repo.logs[-1].status is RequestStatus.SUCCESS


async def test_unknown_tool_404_and_logged():
    gw, repo, _ = make_gateway()
    with pytest.raises(ToolNotFound):
        await gw.run(make_user(), "nope", "x")
    assert repo.logs[-1].module == "unknown"


async def test_disabled_tool_blocked():
    gw, repo, _ = make_gateway()
    with pytest.raises(ToolDisabled):
        await gw.run(make_user(), "off", "x")
    assert repo.logs[-1].status is RequestStatus.BLOCKED_PERMISSION


async def test_allowed_tools_filters_by_role():
    gw, _, _ = make_gateway()
    keys = {t.key for t in await gw.allowed_tools(make_user("teacher"))}
    assert keys == {"chat", "rules_only", "lookup_only"}  # 'off' is inactive
    assert await gw.allowed_tools(make_user("parent")) == []


async def test_empty_or_too_long_prompt_rejected():
    gw, _, _ = make_gateway()
    with pytest.raises(InvalidRequest):
        await gw.run(make_user(), "chat", "   ")
    with pytest.raises(InvalidRequest):
        await gw.run(make_user(), "chat", "x" * 8001)


# ---------------------------------------------------------------- routing

async def test_no_ai_handler_answers_without_ai():
    reg = ToolRegistry()

    async def lookup(ctx: HandlerContext):
        return f"You have {ctx.context['count']} books."

    reg.register(ToolSpec("lookup_only", no_ai=lookup))
    gw, repo, llm = make_gateway(registry=reg)
    r = await gw.run(make_user(), "lookup_only", "how many books", context={"count": 3})
    assert (r.route, r.text, r.cost_usd) == (Route.NO_AI, "You have 3 books.", Decimal("0"))
    assert llm.calls == []
    assert repo.logs[-1].route is Route.NO_AI


async def test_rule_handler_used_before_ai():
    reg = ToolRegistry()

    async def rule(ctx):
        return "Fee is due on the 10th." if "fee" in ctx.prompt else None

    reg.register(ToolSpec("chat", rule=rule))
    gw, repo, llm = make_gateway(registry=reg)
    r = await gw.run(make_user(), "chat", "when is fee due")
    assert r.route is Route.RULE_BASED and llm.calls == []

    r2 = await gw.run(make_user(), "chat", "write a poem")
    assert r2.route is Route.AI and len(llm.calls) == 1


async def test_tool_without_ai_route_never_calls_ai():
    reg = ToolRegistry()

    async def rule(ctx):
        return None  # cannot answer

    reg.register(ToolSpec("rules_only", rule=rule))
    gw, repo, llm = make_gateway(registry=reg)
    with pytest.raises(CannotAnswer):
        await gw.run(make_user(), "rules_only", "anything")
    assert llm.calls == []
    assert repo.logs[-1].status is RequestStatus.ERROR


async def test_handler_crash_is_logged_and_hidden():
    reg = ToolRegistry()

    async def boom(ctx):
        raise ValueError("secret internal detail")

    reg.register(ToolSpec("chat", rule=boom))
    gw, repo, llm = make_gateway(registry=reg)
    with pytest.raises(Exception) as exc:
        await gw.run(make_user(), "chat", "hi")
    assert "secret internal detail" not in str(exc.value)
    assert repo.logs[-1].status is RequestStatus.ERROR
    assert llm.calls == []


# ---------------------------------------------------------------- masking

async def test_ai_never_sees_real_names_or_ids_and_answer_is_unmasked():
    gw, repo, llm = make_gateway()
    r = await gw.run(make_user(), "chat", "Praise Ram Sharma (STU-001), phone 9812345678.")
    sent = " ".join(m.content for m in llm.calls[0])
    assert "Ram Sharma" not in sent and "STU-001" not in sent and "9812345678" not in sent
    assert "[STUDENT_1]" in sent and "[ID_1]" in sent and "[PHONE_1]" in sent
    assert r.text == "Well done Ram Sharma!"
    log = repo.logs[-1]
    assert log.pii_masked
    assert "Ram Sharma" not in (log.request_summary or "") + (log.result_summary or "")


async def test_extra_pii_terms_from_caller_are_masked():
    gw, _, llm = make_gateway()
    await gw.run(make_user(), "chat", "Ask Hari Bahadur to visit.",
                 pii_terms=[PiiTerm(PiiKind.PERSON, "Hari Bahadur")])
    assert "Hari Bahadur" not in llm.calls[0][1].content


# ---------------------------------------------------------------- cost & logging

async def test_success_logs_tokens_cost_and_latency():
    gw, repo, _ = make_gateway()
    r = await gw.run(make_user(), "chat", "hello AI")
    expected = compute_cost(repo.prices[MODEL], 1000, 200)
    assert expected == Decimal("0.000800")  # 1000*0.5/1M + 200*1.5/1M
    log = repo.logs[-1]
    assert (log.input_tokens, log.output_tokens, log.cost_usd, log.model_id) == (1000, 200, expected, MODEL)
    assert log.latency_ms is not None and r.cost_usd == expected


async def test_unknown_model_price_logs_zero_cost_without_fk_error():
    repo = FakeRepo()
    repo.prices = {}
    gw, repo, _ = make_gateway(repo=repo)
    r = await gw.run(make_user(), "chat", "hello AI")
    assert r.cost_usd == Decimal("0") and repo.logs[-1].model_id is None


async def test_log_failure_does_not_break_response():
    repo = FakeRepo()
    repo.fail_log_insert = True
    gw, _, _ = make_gateway(repo=repo)
    r = await gw.run(make_user(), "chat", "hello AI")
    assert r.text and r.request_id is None


# ---------------------------------------------------------------- limits

async def test_over_limit_hard_block():
    repo = FakeRepo()
    repo.usage = UsageSnapshot(Decimal("10.00"), 10, 1)
    gw, repo, llm = make_gateway(repo=repo)
    with pytest.raises(LimitExceeded):
        await gw.run(make_user(), "chat", "hello AI")
    assert repo.logs[-1].status is RequestStatus.BLOCKED_LIMIT
    assert llm.calls == []


async def test_daily_limit_blocks():
    repo = FakeRepo()
    repo.usage = UsageSnapshot(Decimal("0"), 500, 500)
    gw, _, llm = make_gateway(repo=repo)
    with pytest.raises(LimitExceeded):
        await gw.run(make_user(), "chat", "hello AI")
    assert llm.calls == []


async def test_soft_limit_allows_with_warning():
    repo = FakeRepo()
    repo.limits = replace(SchoolLimits(), hard_block=False)
    repo.usage = UsageSnapshot(Decimal("50"), 0, 0)
    gw, _, _ = make_gateway(repo=repo)
    r = await gw.run(make_user(), "chat", "hello AI")
    assert r.limit_warning


async def test_alert_threshold_warning():
    repo = FakeRepo()
    repo.usage = UsageSnapshot(Decimal("8.50"), 10, 1)  # 85% of $10
    gw, _, _ = make_gateway(repo=repo)
    r = await gw.run(make_user(), "chat", "hello AI")
    assert r.limit_warning


async def test_rule_route_ignores_limits():
    reg = ToolRegistry()

    async def rule(ctx):
        return "ok"

    reg.register(ToolSpec("chat", rule=rule))
    repo = FakeRepo()
    repo.usage = UsageSnapshot(Decimal("999"), 99999, 99999)
    gw, _, _ = make_gateway(repo=repo, registry=reg)
    assert (await gw.run(make_user(), "chat", "hi")).route is Route.RULE_BASED


# ---------------------------------------------------------------- provider errors

async def test_provider_error_logged_and_clean_message():
    llm = FakeLLM(error=LLMError("AI provider returned HTTP 500", retryable=True, status_code=500))
    gw, repo, _ = make_gateway(llm=llm)
    with pytest.raises(AIProviderError) as exc:
        await gw.run(make_user(), "chat", "hello AI")
    assert "HTTP 500" not in exc.value.message
    assert repo.logs[-1].status is RequestStatus.ERROR
    assert "HTTP 500" in (repo.logs[-1].error_message or "")


def test_registry_rejects_duplicates():
    reg = ToolRegistry()
    reg.register(ToolSpec("a"))
    with pytest.raises(ValueError):
        reg.register(ToolSpec("a"))
