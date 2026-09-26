"""Answer generation: prompt builder, LLM backends, citation validator, grounding scorer."""

from glowfin.generation.llm import BaseLLMClient, create_llm_client
from glowfin.generation.prompt import (
    NOT_FOUND_MARKER,
    build_system_prompt,
    build_user_message,
)
from glowfin.generation.scorer import GroundingResult, GroundingScorer
from glowfin.generation.validator import (
    Citation,
    CitationValidator,
    ValidationResult,
    parse_citations,
)

__all__ = [
    "NOT_FOUND_MARKER",
    "BaseLLMClient",
    "Citation",
    "CitationValidator",
    "GroundingResult",
    "GroundingScorer",
    "ValidationResult",
    "build_system_prompt",
    "build_user_message",
    "create_llm_client",
    "parse_citations",
]
