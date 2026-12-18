"""Thin client for any OpenAI-compatible chat endpoint (default: NVIDIA NIM).

The gateway depends only on the `LLMClient` protocol, so the provider can
be swapped (or faked in tests) without touching gateway logic.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal, Protocol

import openai
from openai import AsyncOpenAI

from app.core.config import Settings

logger = logging.getLogger("vidyro.ai.llm")


@dataclass(frozen=True)
class ChatMessage:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class LLMResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    finish_reason: str | None = None


class LLMError(Exception):
    """Provider call failed. `retryable` tells callers whether a later retry may help."""

    def __init__(self, message: str, *, retryable: bool, status_code: int | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code


class LLMClient(Protocol):
    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
    ) -> LLMResult: ...

    async def aclose(self) -> None: ...


class OpenAICompatibleClient:
    def __init__(self, settings: Settings) -> None:
        if settings.ai_api_key is None:
            raise ValueError("AI_API_KEY is not set")
        self._settings = settings
        self._client = AsyncOpenAI(
            api_key=settings.ai_api_key.get_secret_value(),
            base_url=settings.ai_base_url,
            timeout=settings.ai_timeout_seconds,
            max_retries=settings.ai_max_retries,  # SDK retries 429/5xx/timeouts with backoff
        )

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
    ) -> LLMResult:
        s = self._settings
        model = model or s.ai_default_model
        extra_body = {"chat_template_kwargs": {"enable_thinking": False}} if s.ai_disable_thinking else None
        try:
            resp = await self._client.chat.completions.create(
                model=model,
                messages=[{"role": m.role, "content": m.content} for m in messages],
                max_tokens=max_output_tokens or s.ai_max_output_tokens,
                temperature=s.ai_temperature if temperature is None else temperature,
                extra_body=extra_body,
            )
        except openai.APITimeoutError as e:
            raise LLMError("AI provider timed out", retryable=True) from e
        except openai.APIConnectionError as e:
            raise LLMError("Could not reach AI provider", retryable=True) from e
        except openai.RateLimitError as e:
            raise LLMError("AI provider rate limit", retryable=True, status_code=429) from e
        except openai.APIStatusError as e:
            raise LLMError(
                f"AI provider returned HTTP {e.status_code}",
                retryable=e.status_code >= 500,
                status_code=e.status_code,
            ) from e

        if not resp.choices:
            raise LLMError("AI provider returned no choices", retryable=True)
        choice = resp.choices[0]
        text = (choice.message.content or "").strip()
        if not text:
            # e.g. a reasoning model used the whole budget thinking
            raise LLMError(
                f"AI provider returned empty text (finish_reason={choice.finish_reason})",
                retryable=False,
            )
        usage = resp.usage
        return LLMResult(
            text=text,
            model=resp.model or model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            finish_reason=choice.finish_reason,
        )

    async def aclose(self) -> None:
        await self._client.close()


class UnconfiguredLLMClient:
    """Used when AI_API_KEY is missing: rule/no-AI routes still work, AI calls fail cleanly."""

    async def complete(self, messages, **_: object) -> LLMResult:  # noqa: ANN001
        raise LLMError("AI provider is not configured (AI_API_KEY missing)", retryable=False)

    async def aclose(self) -> None:
        return None


def build_llm_client(settings: Settings) -> LLMClient:
    key = settings.ai_api_key.get_secret_value().strip() if settings.ai_api_key else ""
    if not key:
        logger.warning("AI_API_KEY not set: AI route disabled, rule/no-AI routes still work")
        return UnconfiguredLLMClient()
    return OpenAICompatibleClient(settings)
