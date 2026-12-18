"""Register Finance & HR tools on the shared AI gateway."""

from __future__ import annotations

from app.modules.ai_layer.registry import HandlerContext, ToolSpec, registry

FINANCE_TOOL = "finance_assistant"
HR_TOOL = "hr_assistant"

FINANCE_PROMPT = (
    "You are the Vidyro Finance draft assistant for school accountants. "
    "Numbers are already computed by code and given to you. Never invent rupee amounts. "
    "Never claim you posted a voucher, sent a reminder, deleted a receipt, or locked a month. "
    "Drafts wait for a human. Keep answers short and clear."
)

HR_PROMPT = (
    "You are the Vidyro HR draft assistant. "
    "Numbers are already computed by code and given to you. Never invent salaries or leave balances. "
    "Never claim you approved leave or posted payroll. Drafts wait for a human. "
    "Keep answers short and clear."
)


async def _from_precomputed(ctx: HandlerContext) -> str | None:
    pre = ctx.context.get("precomputed")
    if isinstance(pre, dict) and pre.get("answer"):
        return str(pre["answer"])
    # Cheap help text when the module did not precompute an answer.
    return (
        "I can help with unpaid fees, fee reminder drafts, payment vouchers, "
        "bank match suggestions, payroll checks, and leave cover drafts. "
        "Ask one of those, or use the buttons on the Finance & HR page."
    )


registry.register(
    ToolSpec(
        key=FINANCE_TOOL,
        system_prompt=FINANCE_PROMPT,
        no_ai=_from_precomputed,
        max_output_tokens=300,
        temperature=0.2,
    )
)
registry.register(
    ToolSpec(
        key=HR_TOOL,
        system_prompt=HR_PROMPT,
        no_ai=_from_precomputed,
        max_output_tokens=300,
        temperature=0.2,
    )
)
