"""Tests for the LLM drift judge, with a scripted fake LLM."""

from __future__ import annotations

import json
from pathlib import Path

from glowfin.drift.judge import Item, StatementJudge, _evidence
from glowfin.drift.statements import Statement
from glowfin.generation.prompt import ContextExcerpt
from glowfin.utils.cache import DiskCache

EXCERPT = ContextExcerpt(
    "config.py",
    4,
    6,
    "Settings",
    "class",
    "python",
    ("class Settings:", "    timeout = 30", "    retries = 2"),
)


class ScriptedLLM:
    model = "fake-model"

    def __init__(self, *replies: object) -> None:
        self.replies = [r if isinstance(r, str) else json.dumps(r) for r in replies]
        self.prompts: list[tuple[str | None, str]] = []

    async def complete(self, messages: list[dict[str, str]], system: str | None = None) -> str:
        self.prompts.append((system, messages[0]["content"]))
        return self.replies.pop(0)


def _item(text: str = "The timeout is 30 seconds.", line: int = 3) -> Item:
    return Item(Statement("README.md", line, text, "Settings"), [EXCERPT])


def _verdict(verdict: str, evidence: str = "[C1:5-5]", sid: str = "S1") -> dict[str, str]:
    return {"id": sid, "verdict": verdict, "evidence": evidence, "reason": "Because."}


async def test_correct_verdict_with_cited_lines() -> None:
    llm = ScriptedLLM([_verdict("correct")])
    judge = StatementJudge(llm)  # type: ignore[arg-type]
    (judged,) = await judge.judge([_item()])
    assert (judged.verdict, judged.file, judged.start, judged.end) == ("correct", "config.py", 5, 5)
    assert judge.calls == 1
    system, user = llm.prompts[0]
    assert system is not None and "incorrect" in system
    assert "S1. (README.md:3, under 'Settings') The timeout is 30 seconds." in user
    assert "    timeout = 30" in user


async def test_incorrect_is_confirmed_by_a_second_call() -> None:
    llm = ScriptedLLM([_verdict("incorrect")], {"wrong": True, "reason": "It is 30."})
    judge = StatementJudge(llm)  # type: ignore[arg-type]
    (judged,) = await judge.judge([_item("The timeout is 60 seconds.")])
    assert judged.verdict == "incorrect" and judge.calls == 2
    assert "60 seconds" in llm.prompts[1][1]


async def test_unconfirmed_incorrect_becomes_unverifiable() -> None:
    llm = ScriptedLLM([_verdict("incorrect")], '{"wrong": false, "reason": "Agrees."}')
    (judged,) = await StatementJudge(llm).judge([_item()])  # type: ignore[arg-type]
    assert judged.verdict == "unverifiable"
    assert judged.reason == "Not confirmed on a second look."


async def test_incorrect_without_evidence_is_not_reported() -> None:
    llm = ScriptedLLM([_verdict("incorrect", evidence="")])
    judge = StatementJudge(llm)  # type: ignore[arg-type]
    (judged,) = await judge.judge([_item()])
    assert judged.verdict == "unverifiable" and judge.calls == 1


async def test_unparseable_reply_is_unverifiable() -> None:
    llm = ScriptedLLM("I think it is fine.")
    (judged,) = await StatementJudge(llm).judge([_item()])  # type: ignore[arg-type]
    assert judged.verdict == "unverifiable"


async def test_verdicts_are_cached(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path, "drift")
    await StatementJudge(ScriptedLLM([_verdict("correct")]), cache).judge([_item()])  # type: ignore[arg-type]
    again = StatementJudge(ScriptedLLM(), cache)  # type: ignore[arg-type]
    (judged,) = await again.judge([_item()])
    assert judged.cached and judged.verdict == "correct" and again.calls == 0
    # A different statement is a different question.
    other = StatementJudge(ScriptedLLM([_verdict("correct")]), cache)  # type: ignore[arg-type]
    await other.judge([_item("The retries are 2.")])
    assert other.calls == 1


async def test_statements_sharing_evidence_are_batched() -> None:
    replies = [_verdict("correct", sid=f"S{n}") for n in range(1, 6)]
    llm = ScriptedLLM(replies, [_verdict("correct")])
    judge = StatementJudge(llm)  # type: ignore[arg-type]
    results = await judge.judge([_item(f"Statement {n}.", n) for n in range(6)])
    assert judge.calls == 2
    assert [r.verdict for r in results] == ["correct"] * 6


def test_evidence_spans_are_clamped_to_what_was_shown() -> None:
    assert _evidence("[C1:1-100]", [EXCERPT]) == ("config.py", 4, 6)
    assert _evidence("see [config.py:5]", [EXCERPT]) == ("config.py", 5, 5)
    assert _evidence("[C2:5-6]", [EXCERPT]) is None
    assert _evidence("[C1:50-60]", [EXCERPT]) is None


def test_a_reply_cut_short_keeps_the_verdicts_it_has() -> None:
    from glowfin.drift.judge import _json_list

    whole = '[{"id": "S1", "verdict": "correct"}, {"id": "S2", "verdict": "unverifiable"}]'
    assert [d["id"] for d in _json_list(whole)] == ["S1", "S2"]
    cut = '```json\n[{"id": "S1", "verdict": "correct"}, {"id": "S2", "verdict": "incor'
    assert [d["id"] for d in _json_list(cut)] == ["S1"]
    broken = '[{"id": "S1", "verdict": "correct"}, {"id": "S2", "reason": "says "x""}]'
    assert [d["id"] for d in _json_list(broken)] == ["S1"]
    assert _json_list("no verdicts") == []
