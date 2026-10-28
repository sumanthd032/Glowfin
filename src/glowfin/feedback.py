"""Your own benchmark, from the answers you rated.

An answer rated good says: for this question, the code it cited is the code that answers it.
Searching again for the question later (after an upgrade, a re-index, a settings change) shows
whether that code is still found, with no LLM tokens. Answers rated bad are listed to look at
again. ``glowfin eval`` runs it; ``--export`` writes the good answers as a retrieval benchmark
suite (``tests/eval/cases``).
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from glowfin.api.engine import AppState
    from glowfin.storage.metadata import MetadataStore, RepoRecord
    from glowfin.storage.symbols import SymbolTable

Span = tuple[str, int, int]


@dataclass
class RatedAnswer:
    conversation_id: str
    message_id: int
    question: str
    rating: str  # "up" or "down"
    note: str
    commit: str | None  # the commit the answer was given at
    citations: list[dict[str, Any]]
    rated_at: str
    follow_up: bool  # asked after an earlier answer: its search used the conversation too


@dataclass
class Replay:
    answer: RatedAnswer
    targets: list[Span]  # where its cited code is now
    lost: int  # citations whose code is gone
    found: int | None = None  # 1-based rank among the search candidates
    rank: int | None = None  # 1-based rank after reranking
    in_context: bool = False  # among the code the LLM would be shown
    top: list[str] = field(default_factory=list)


def rated_answers(metadata: MetadataStore, repo_id: str) -> list[RatedAnswer]:
    """Every rated answer of the repository's conversations, oldest first."""
    rated: list[RatedAnswer] = []
    for conversation in metadata.list_conversations(repo_id):
        question, answered = "", False
        for message in metadata.list_messages(conversation.id):
            if message.role == "user":
                question = message.content
                continue
            feedback = message.meta.get("feedback")
            if feedback and feedback.get("rating") in ("up", "down") and question:
                rated.append(
                    RatedAnswer(
                        conversation_id=conversation.id,
                        message_id=message.id,
                        question=question,
                        rating=feedback["rating"],
                        note=feedback.get("note") or "",
                        commit=message.meta.get("commit"),
                        citations=list(message.meta.get("citations", [])),
                        rated_at=feedback.get("at", ""),
                        follow_up=answered,
                    )
                )
            answered = True
    return sorted(rated, key=lambda a: a.rated_at)


def current_spans(
    answer: RatedAnswer, root: Path, head: str | None, table: SymbolTable | None
) -> tuple[list[Span], int]:
    """Where the answer's cited code is in the checkout now, and how many citations are gone.

    At the commit the answer was given at, the cited lines are used as they are. After the code
    changed, a citation follows its definition (by qualified name) to where it is now.
    """
    spans: list[Span] = []
    lost = 0
    for citation in answer.citations:
        file, start, end = citation["file"], int(citation["start"]), int(citation["end"])
        symbol = citation.get("symbol")
        if answer.commit != head and symbol and table is not None:
            moved = [d for d in table.defs_in(file) if d.qualified_name == symbol]
            if not moved:
                moved = [d for d in table.lookup(symbol) if d.qualified_name == symbol]
            if len(moved) == 1:
                spans.append((moved[0].file, moved[0].start, moved[0].end))
                continue
        if (root / file).is_file():
            spans.append((file, start, end))
        else:
            lost += 1
    return spans, lost


def _hits(file: str, start: int, end: int, targets: list[Span]) -> bool:
    return any(f == file and start <= e and s <= end for f, s, e in targets)


async def replay(state: AppState, repo: RepoRecord, answers: list[RatedAnswer]) -> list[Replay]:
    """Search again for each good answer's question; where does its cited code come?"""
    from glowfin.api.engine import retrieve_context

    root = Path(repo.source)
    table = state.symbol_table(repo.id)
    replays: list[Replay] = []
    for answer in answers:
        targets, lost = current_spans(answer, root, repo.head_sha, table)
        result = Replay(answer, targets, lost)
        replays.append(result)
        if not targets:
            continue
        context = await retrieve_context(state, repo.id, answer.question)
        result.found = next(
            (
                i
                for i, c in enumerate(context.candidates, 1)
                if _hits(c.file_path, c.start_line, c.end_line, targets)
            ),
            None,
        )
        reranked = context.chunks[: state.config.retrieval.top_k_rerank]
        result.rank = next(
            (
                i
                for i, c in enumerate(reranked, 1)
                if _hits(c.file_path, c.start_line, c.end_line, targets)
            ),
            None,
        )
        result.in_context = any(
            _hits(e.file_path, e.start_line, e.end_line, targets) for e in context.excerpts
        )
        result.top = [f"{c.file_path}:{c.start_line}-{c.end_line}" for c in reranked[:3]]
    return replays


def summary(replays: list[Replay], bad: list[RatedAnswer], skipped: int) -> dict[str, Any]:
    scored = [r for r in replays if r.targets]
    return {
        "good": len(replays),
        "bad": len(bad),
        "follow_ups_skipped": skipped,
        "code_gone": len(replays) - len(scored),
        "replayed": len(scored),
        "found": sum(r.found is not None for r in scored),
        "top3": sum(r.rank is not None and r.rank <= 3 for r in scored),
        "in_context": sum(r.in_context for r in scored),
    }


def suite(repo: RepoRecord, replays: list[Replay]) -> dict[str, Any]:
    """The good answers as a retrieval benchmark suite (``tests/eval/cases`` format), with the
    targets where the cited code is at the indexed commit."""
    source = repo.source
    remote = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        cwd=source,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    return {
        "name": repo.name,
        "source": {
            "git": remote.stdout.strip() if remote.returncode == 0 else source,
            "commit": repo.head_sha,
        },
        "cases": [
            {
                "query": r.answer.question,
                "type": "how",
                "targets": [{"file": f, "lines": [s, e]} for f, s, e in r.targets],
            }
            for r in replays
            if r.targets
        ],
    }
