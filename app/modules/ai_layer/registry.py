"""Per-tool behaviour that lives in code: system prompt and the cheaper
no-AI / rule-based handlers that are tried before any AI call.

Each module registers its tool once at import time:

    from app.modules.ai_layer.registry import HandlerContext, ToolSpec, registry

    async def lookup(ctx: HandlerContext) -> str | None:
        ...                       # return an answer, or None to escalate

    registry.register(ToolSpec(
        key="parent_student_assistant",
        system_prompt="You help parents ...",
        no_ai=lookup,
    ))

A handler returns the answer text, or None if it cannot answer (then the
gateway escalates to the next route, if the tool's max route allows it).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.auth import User

DEFAULT_SYSTEM_PROMPT = (
    "You are the Vidyro school assistant. Be accurate, brief and polite. "
    "Placeholders such as [STUDENT_1], [ID_1], [PHONE_1] stand for real people or "
    "identifiers: keep them exactly as written and never guess who they are. "
    "If you do not know something, say so. Do not invent numbers."
)


@dataclass(frozen=True)
class HandlerContext:
    user: User
    tool_key: str
    prompt: str
    context: dict[str, Any] = field(default_factory=dict)


Handler = Callable[[HandlerContext], Awaitable[str | None]]


@dataclass(frozen=True)
class ToolSpec:
    key: str
    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    no_ai: Handler | None = None
    rule: Handler | None = None
    max_output_tokens: int | None = None
    temperature: float | None = None


class ToolRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.key in self._specs:
            raise ValueError(f"Tool '{spec.key}' is already registered")
        self._specs[spec.key] = spec

    def get(self, key: str) -> ToolSpec:
        return self._specs.get(key) or ToolSpec(key=key)


registry = ToolRegistry()
