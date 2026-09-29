"""Question routing: decide what kind of evidence a question needs before searching.

Rules, not a model call, so routing costs no tokens and no time:

* **lookup**: the question names code (``select_context``, ``CaseInsensitiveDict``,
  ``NonError.wrap``); exact symbol matches get extra weight.
* **setup**: how to install, run, test, configure, deploy or contribute; docs, configuration and
  build files count as much as code.
* **overview**: how the project is organised, where to start; the most central files (from the
  repo map) and the README join the candidates.
* **code**: everything else. Code is preferred over docs, which may be out of date.

Tests count less than the code they test unless the question is about testing: they use the same
words as the implementation, but a question about behaviour is answered by the implementation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from glowfin.ingestion.keywords import query_tokens

if TYPE_CHECKING:
    from glowfin.ingestion.chunker import IndexChunk

# How much each kind of chunk counts, per question kind (in fusion, and as a prior after
# reranking).
_CATEGORY_WEIGHTS = {
    "code": {"code": 1.0, "config": 0.6, "docs": 0.4},
    "lookup": {"code": 1.0, "config": 0.6, "docs": 0.4},
    "setup": {"code": 0.8, "config": 1.0, "docs": 1.0},
    "overview": {"code": 1.0, "config": 0.6, "docs": 1.0},
}

# Test files count this much unless the question is about tests.
TEST_WEIGHT = 0.5
_TEST_PATH_RE = re.compile(
    r"(^|/)(tests?|spec|specs|__tests__|testdata|fixtures?|e2e)/|(^|/)test_[^/]*$|"
    r"_test\.\w+$|\.(test|spec)\.\w+$|(^|/)conftest\.py$"
)
_ABOUT_TESTS_RE = re.compile(r"\b(tests?|testing|test suite|specs?|fixtures?|mock\w*)\b", re.I)
_BACKTICK_RE = re.compile(r"`([^`\s]{2,80})`")
_WORD_RE = re.compile(r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$#][\w$]*)*(?:\(\))?")
_CAMEL_INNER_RE = re.compile(r"[a-z0-9][A-Z]|[A-Z]{2,}[a-z]")
_SETUP_RE = re.compile(
    r"\b(install\w*|set ?up|setting up|configur\w*|environment variables?|env vars?|docker\w*|"
    r"deploy\w*|contribut\w*|pull requests?|run (?:the |all )?tests?|test suite|run (?:it|this) "
    r"locally|lint\w*|format(?:ting|ter)?|build (?:the|it|this)|ci\b|continuous integration|"
    r"workflows?|release\w*|publish\w*|python versions?|node(?:\.js)? versions?|go versions?|"
    r"supported versions?|dependenc\w+|requirements?|makefile|command[- ]line flags?|"
    r"which command|what command)",
    re.IGNORECASE,
)
_OVERVIEW_RE = re.compile(
    r"\b(architecture|overview|high[- ]level|big picture|(?:project|code|repo\w*|codebase) "
    r"(?:is )?(?:structured|organi[sz]ed|layout)|structure of|main (?:parts|components|modules|"
    r"pieces)|entry ?points?|where (?:do|should) i start|what does (?:this|the) (?:project|repo\w*|"
    r"codebase|library|package|tool) do|how does (?:this|the) (?:project|repo\w*|codebase|"
    r"library|tool) work)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class QueryPlan:
    """What retrieval should do for one question."""

    kind: str  # "code" | "lookup" | "setup" | "overview"
    identifiers: tuple[str, ...]
    tokens: tuple[str, ...]  # keyword-search tokens
    about_tests: bool = False

    def category_weight(self, category: str) -> float:
        return _CATEGORY_WEIGHTS[self.kind].get(category, 1.0)

    def weight(self, chunk: IndexChunk) -> float:
        """How much ``chunk`` counts for this question: by its category, less if it is a test."""
        weight = self.category_weight(chunk.category)
        if not self.about_tests and is_test_path(chunk.file_path):
            weight *= TEST_WEIGHT
        return weight


def is_test_path(path: str) -> bool:
    """Whether ``path`` holds tests, fixtures or test data rather than the code itself."""
    return bool(_TEST_PATH_RE.search(path))


def identifiers_in(question: str) -> list[str]:
    """Code names in a question: backticked text, dotted names, snake_case and camelCase words."""
    found = [m.group(1).strip("()") for m in _BACKTICK_RE.finditer(question)]
    for match in _WORD_RE.finditer(question):
        word = match.group(0)
        bare = word.removesuffix("()")
        looks_like_code = (
            word.endswith("()")
            or ("_" in bare.strip("_") and any(c.isalpha() for c in bare))
            or bool(_CAMEL_INNER_RE.search(bare))
            or ("." in bare and not bare.endswith(".") and len(bare.split(".")[-1]) > 1)
        )
        if looks_like_code and bare not in found:
            found.append(bare)
    return found


def plan_query(question: str) -> QueryPlan:
    identifiers = tuple(identifiers_in(question))
    if _OVERVIEW_RE.search(question):
        kind = "overview"
    elif _SETUP_RE.search(question):
        kind = "setup"
    elif identifiers:
        kind = "lookup"
    else:
        kind = "code"
    return QueryPlan(
        kind=kind,
        identifiers=identifiers,
        tokens=tuple(query_tokens(question)),
        about_tests=bool(_ABOUT_TESTS_RE.search(question)),
    )
