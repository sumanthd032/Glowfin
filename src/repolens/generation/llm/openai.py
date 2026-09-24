"""OpenAI-compatible chat clients.

:class:`OpenAIClient` talks to any OpenAI-compatible Chat Completions endpoint. Because Groq's
hosted API is OpenAI-compatible, :class:`GroqClient` is just this client pointed at Groq's base
URL, which is why Groq can be the free default backend without a second SDK.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import openai

from repolens.generation.llm.base import BaseLLMClient, Message
from repolens.utils.logger import get_logger

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from openai import AsyncStream
    from openai.types.chat import ChatCompletionChunk

logger = get_logger("generation.llm.openai")

DEFAULT_MAX_TOKENS = 2048


def supports_reasoning_effort(model: str) -> bool:
    """Whether ``model`` accepts the ``reasoning_effort`` parameter (others reject it)."""
    name = model.lower().rsplit("/", 1)[-1]
    return name.startswith(("gpt-oss", "o1", "o3", "o4", "gpt-5"))


class OpenAIClient(BaseLLMClient):
    """Streaming client for OpenAI's (or any compatible) Chat Completions API."""

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        max_retries: int = 2,
    ) -> None:
        super().__init__(model)
        self.max_tokens = max_tokens
        # The SDK retries 429s and 5xx with backoff, honouring the provider's retry-after.
        self._client = openai.AsyncOpenAI(
            api_key=api_key, base_url=base_url, max_retries=max_retries
        )

    async def stream(
        self, messages: list[Message], system: str | None = None
    ) -> AsyncIterator[str]:
        payload: list[Message] = list(messages)
        if system:
            payload = [{"role": "system", "content": system}, *payload]
        extra: dict[str, str] = {}
        if self.effort and supports_reasoning_effort(self.model):
            extra["reasoning_effort"] = self.effort
        stream = cast(
            "AsyncStream[ChatCompletionChunk]",
            await self._client.chat.completions.create(
                model=self.model,
                messages=payload,  # type: ignore[arg-type]
                stream=True,
                max_tokens=self.max_tokens,
                extra_body=extra or None,
            ),
        )
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta


class GroqClient(OpenAIClient):
    """OpenAI-compatible client for Groq's free hosted inference (default backend)."""

    BASE_URL = "https://api.groq.com/openai/v1"

    # Free-tier limits are per minute, so a burst (a drift run) needs to wait a few times.
    MAX_RETRIES = 5

    def __init__(self, api_key: str, model: str, max_tokens: int = DEFAULT_MAX_TOKENS) -> None:
        super().__init__(
            api_key,
            model,
            base_url=self.BASE_URL,
            max_tokens=max_tokens,
            max_retries=self.MAX_RETRIES,
        )
