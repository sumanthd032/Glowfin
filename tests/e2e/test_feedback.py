"""`glowfin eval`: rated answers become checks that their cited code is still found."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from glowfin import cli
from glowfin.cli import _common
from glowfin.feedback import RatedAnswer, current_spans, rated_answers
from tests.e2e.conftest import index_demo, make_state

# The demo repo: router.py has handle_route (lines 1-2) calling resolve (lines 5-6).
_ANSWER = "handle_route dispatches to resolve [C1:1-2]."


@pytest.fixture()
def rated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, str]:
    state = make_state(tmp_path, _ANSWER)
    repo_id = index_demo(state, tmp_path)
    monkeypatch.setattr("glowfin.api.engine.build_state", lambda: state)
    monkeypatch.setattr(_common, "ensure_models", lambda: None)
    monkeypatch.setattr(_common, "preload_models", lambda: None)
    metadata = state.metadata

    def answer(conversation: str, question: str, cites: list[dict], rating: str, **meta: Any):
        metadata.add_message(conversation, "user", question)
        feedback = {"rating": rating, "note": meta.pop("note", None), "at": meta.pop("at")}
        metadata.add_message(
            conversation, "assistant", "...", {"citations": cites, "feedback": feedback, **meta}
        )

    route = {"file": "router.py", "start": 1, "end": 2, "symbol": "handle_route"}
    metadata.create_conversation("c1", repo_id, "routing")
    answer("c1", "how does routing work", [route], "up", at="2026-12-01T10:00:00")
    answer("c1", "and then?", [route], "up", at="2026-12-01T10:01:00")  # a follow-up
    metadata.create_conversation("c2", repo_id, "resolve")
    answer("c2", "what does resolve do", [route], "down", note="wrong citation", at="2026-12-02")
    metadata.create_conversation("c3", repo_id, "old")
    gone = {"file": "old.py", "start": 1, "end": 3, "symbol": "legacy"}
    answer("c3", "what did legacy do", [gone], "up", commit="0ld", at="2026-12-03")
    metadata.create_conversation("c4", repo_id, "unrated")
    metadata.add_message("c4", "user", "unrated question")
    metadata.add_message("c4", "assistant", "...", {"citations": [route]})
    return state, repo_id


def test_rated_answers_are_read_with_their_question(rated: tuple[Any, str]) -> None:
    state, repo_id = rated
    answers = rated_answers(state.metadata, repo_id)
    assert [(a.question, a.rating, a.follow_up) for a in answers] == [
        ("how does routing work", "up", False),
        ("and then?", "up", True),
        ("what does resolve do", "down", False),
        ("what did legacy do", "up", False),
    ]
    assert answers[2].note == "wrong citation"


def test_eval_searches_again_for_good_answers(rated: tuple[Any, str], tmp_path: Path) -> None:
    _, repo_id = rated
    runner = CliRunner()
    result = runner.invoke(cli.app, ["eval", "-r", repo_id, "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["summary"] == {
        "good": 2,
        "bad": 1,
        "follow_ups_skipped": 1,
        "code_gone": 1,  # old.py was deleted
        "replayed": 1,
        "found": 1,
        "top3": 1,
        "in_context": 1,
    }
    assert data["bad"] == [{"question": "what does resolve do", "note": "wrong citation"}]

    suite = tmp_path / "mine.json"
    text = runner.invoke(cli.app, ["eval", "-r", repo_id, "--export", str(suite)])
    assert text.exit_code == 0, text.output
    assert "cited code still shown to the LLM: 1 of 1" in text.output
    assert "1 good answers cite code that is gone" in text.output
    assert json.loads(suite.read_text())["cases"] == [
        {
            "query": "how does routing work",
            "type": "how",
            "targets": [{"file": "router.py", "lines": [1, 2]}],
        }
    ]


def test_a_citation_follows_its_definition_after_the_code_changed(
    rated: tuple[Any, str], tmp_path: Path
) -> None:
    state, repo_id = rated
    answer = RatedAnswer(
        "c9", 1, "what does resolve do", "up", "", "0ld",
        [{"file": "router.py", "start": 9, "end": 10, "symbol": "resolve"}], "", False,
    )  # fmt: skip
    table = state.symbol_table(repo_id)
    spans, lost = current_spans(answer, tmp_path / "demo", "new", table)
    assert (spans, lost) == ([("router.py", 5, 6)], 0)
    # At the same commit the cited lines are kept as they are.
    same = current_spans(answer, tmp_path / "demo", "0ld", table)
    assert same == ([("router.py", 9, 10)], 0)
