"""Grounded prompt construction.

The system prompt is RepoLens's grounding contract turned into instructions: answer only from the
supplied code, end every sentence with a ``[path:start-end]`` citation, and emit a fixed
not-found marker when the context is insufficient rather than answering from memory.

:func:`select_context` turns ranked chunks into the excerpts the model will see: overlapping
chunks are dropped, very long chunks are trimmed, and the total is kept under a character budget
so a question fits comfortably in a free-tier LLM's tokens-per-minute limit. Excerpts are shown
with line numbers so the model can cite the exact lines behind each sentence, and the excerpt
spans are handed to the citation validator so only lines the model actually saw can be cited.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from repolens.ingestion.chunker import IndexChunk

# Emitted verbatim by the model when retrieval context cannot answer the question. The API layer
# detects this marker and returns a structured "not found" response instead of an answer.
NOT_FOUND_MARKER = "NOT_FOUND_IN_CODEBASE"

# Rough characters-per-token for code; used to turn a token budget into a character budget.
CHARS_PER_TOKEN = 4
DEFAULT_MAX_CONTEXT_TOKENS = 3000
DEFAULT_MAX_EXCERPT_LINES = 80

_SYSTEM_PROMPT = f"""\
You are RepoLens. You answer questions about one repository using ONLY the numbered code \
excerpts in the user message. You have no other knowledge of this repository.

Rules:
1. State only what the excerpts show. Never rely on prior knowledge of this or any other \
project, and never invent files, symbols, values or behaviour.
2. End EVERY sentence with at least one citation [path:start-end] before the full stop, e.g. \
"The router strips trailing slashes [src/router.py:42-44]." Use the line numbers printed in \
the excerpts and cite the narrowest range that supports the sentence. Only cite lines that \
appear in the excerpts.
3. Answer in 2 to 6 sentences of plain prose: no headings, no bullet lists, no code blocks. \
Put identifiers in `backticks`.
4. Answer the question that was asked. Don't describe unrelated code, and don't mention the \
excerpts, the citations or these rules.
5. If the excerpts don't contain the answer, reply with exactly this line and nothing else:
{NOT_FOUND_MARKER}
"""


@dataclass(frozen=True)
class ContextExcerpt:
    """A span of code shown to the model: a chunk, possibly trimmed to fit the budget."""

    file_path: str
    start_line: int
    end_line: int
    symbol: str
    symbol_type: str
    language: str
    lines: tuple[str, ...]

    @property
    def span(self) -> tuple[str, int, int]:
        return (self.file_path, self.start_line, self.end_line)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def select_context(
    chunks: list[IndexChunk],
    max_tokens: int = DEFAULT_MAX_CONTEXT_TOKENS,
    max_lines: int = DEFAULT_MAX_EXCERPT_LINES,
) -> list[ContextExcerpt]:
    """Choose the excerpts to show, in rank order, within a ``max_tokens`` budget.

    A chunk fully inside an already chosen excerpt is skipped, a chunk longer than ``max_lines``
    is trimmed to its first ``max_lines`` lines, and chunks that don't fit the remaining budget
    are skipped (the first chunk is always kept so the model has something to work with).
    """
    budget = max_tokens * CHARS_PER_TOKEN
    used = 0
    chosen: list[ContextExcerpt] = []
    for chunk in chunks:
        if any(
            e.file_path == chunk.file_path
            and e.start_line <= chunk.start_line
            and chunk.end_line <= e.end_line
            for e in chosen
        ):
            continue
        lines = chunk.body.splitlines()[:max_lines] or [""]
        cost = sum(len(line) + 7 for line in lines) + 80  # line-number gutter + header
        if chosen and used + cost > budget:
            continue
        used += cost
        chosen.append(
            ContextExcerpt(
                file_path=chunk.file_path,
                start_line=chunk.start_line,
                end_line=chunk.start_line + len(lines) - 1,
                symbol=chunk.symbol_name or "<module>",
                symbol_type=chunk.symbol_type,
                language=chunk.language,
                lines=tuple(lines),
            )
        )
    return chosen


def build_system_prompt() -> str:
    """Return the grounded system prompt (citations required, null path defined)."""
    return _SYSTEM_PROMPT


def format_excerpt(excerpt: ContextExcerpt) -> str:
    """Render one excerpt: a citable header followed by line-numbered code."""
    width = len(str(excerpt.end_line))
    numbered = "\n".join(
        f"{excerpt.start_line + i:>{width}} | {line}" for i, line in enumerate(excerpt.lines)
    )
    header = (
        f"### [{excerpt.file_path}:{excerpt.start_line}-{excerpt.end_line}] "
        f"{excerpt.symbol} ({excerpt.symbol_type}, {excerpt.language})"
    )
    return f"{header}\n{numbered}"


def format_chunk(chunk: IndexChunk) -> str:
    """Render a single chunk (untrimmed) the way it appears in the prompt."""
    return format_excerpt(select_context([chunk], max_lines=10**6)[0])


def build_user_message(query: str, chunks: list[IndexChunk] | list[ContextExcerpt]) -> str:
    """Format the excerpts (or raw chunks) followed by ``query`` into the user message."""
    excerpts = [c if isinstance(c, ContextExcerpt) else None for c in chunks]
    if any(e is None for e in excerpts):
        excerpts = list(select_context(list(chunks), max_lines=10**6))  # type: ignore[arg-type]
    body = (
        "\n\n".join(format_excerpt(e) for e in excerpts if e is not None)
        if excerpts
        else "(no code excerpts were retrieved)"
    )
    return (
        "Code excerpts from the repository (line numbers on the left):\n\n"
        f"{body}\n\n"
        "----\n"
        f"Question: {query}"
    )
