"""LLM client backends: base interface plus Groq, OpenAI, Anthropic, and Ollama clients.

Each provider SDK is imported only when its backend is actually created: the Anthropic SDK
alone costs most of a second to import, which every command used to pay even on Groq.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from glowfin.config import Config, get_config
from glowfin.generation.llm.base import BaseLLMClient, Message

if TYPE_CHECKING:
    from pydantic import SecretStr

    from glowfin.generation.llm.anthropic import AnthropicClient
    from glowfin.generation.llm.ollama import OllamaClient
    from glowfin.generation.llm.openai import GroqClient, OpenAIClient

_LAZY_CLIENTS = {
    "AnthropicClient": "glowfin.generation.llm.anthropic",
    "GroqClient": "glowfin.generation.llm.openai",
    "OpenAIClient": "glowfin.generation.llm.openai",
    "OllamaClient": "glowfin.generation.llm.ollama",
}


def __getattr__(name: str) -> Any:
    """Import a client class on first access (``from glowfin.generation.llm import GroqClient``)."""
    module = _LAZY_CLIENTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib

    return getattr(importlib.import_module(module), name)


__all__ = [
    "AnthropicClient",
    "BaseLLMClient",
    "GroqClient",
    "Message",
    "OllamaClient",
    "OpenAIClient",
    "create_llm_client",
]


def _require(secret: SecretStr | None, env_var: str) -> str:
    value = secret.get_secret_value() if secret is not None else ""
    if not value.strip():
        raise ValueError(f"{env_var} is not set; required for the selected LLM backend")
    return value


def create_llm_client(config: Config | None = None) -> BaseLLMClient:
    """Build the LLM client for the configured ``generation.llm_backend``.

    Raises :class:`ValueError` if the chosen backend needs an API key that is not configured.
    """
    config = config or get_config()
    gen = config.generation
    backend = gen.llm_backend

    if backend == "groq":
        from glowfin.generation.llm.openai import GroqClient

        return GroqClient(
            api_key=_require(config.groq_api_key, "GROQ_API_KEY"),
            model=gen.llm_model,
            max_tokens=gen.max_answer_tokens,
        )
    if backend == "openai":
        from glowfin.generation.llm.openai import OpenAIClient

        return OpenAIClient(
            api_key=_require(config.openai_api_key, "OPENAI_API_KEY"),
            model=gen.llm_model,
            max_tokens=gen.max_answer_tokens,
        )
    if backend == "anthropic":
        from glowfin.generation.llm.anthropic import AnthropicClient

        return AnthropicClient(
            api_key=_require(config.anthropic_api_key, "ANTHROPIC_API_KEY"),
            model=gen.llm_model,
            max_tokens=gen.max_answer_tokens,
        )
    if backend == "ollama":
        from glowfin.generation.llm.ollama import OllamaClient

        return OllamaClient(base_url=config.ollama_base_url, model=gen.llm_model)

    raise ValueError(f"Unknown LLM backend: {backend!r}")
