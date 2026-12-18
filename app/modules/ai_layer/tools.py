"""Tool specs owned by the AI-layer module.

ai_playground shows all routes: greetings/help are answered by a rule
(no AI, cost 0); anything else goes to the AI.
"""

from __future__ import annotations

import re

from app.modules.ai_layer.registry import HandlerContext, ToolSpec, registry

_GREETING_RE = re.compile(r"^\s*(hi|hello|hey|namaste|namaskar)\b[\s!.]*$", re.IGNORECASE)
_HELP_RE = re.compile(r"^\s*(help|what can you do\??)\s*$", re.IGNORECASE)


async def _playground_rule(ctx: HandlerContext) -> str | None:
    if _GREETING_RE.match(ctx.prompt):
        return "Namaste! Ask me anything about your school work."
    if _HELP_RE.match(ctx.prompt):
        return "I can answer school questions and draft short texts. Student names are masked before AI sees them."
    return None


registry.register(
    ToolSpec(
        key="ai_playground",
        rule=_playground_rule,
        max_output_tokens=300,
    )
)
