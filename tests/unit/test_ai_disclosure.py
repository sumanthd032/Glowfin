"""The pull request "AI use" check (.github/scripts/ai_disclosure.py)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = (ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def check() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ai_disclosure", ROOT / ".github" / "scripts" / "ai_disclosure.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["ai_disclosure"] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


def fill(no_ai: bool = False, used_ai: bool = False, read: bool = False, tools: str = "") -> str:
    """The real template with some boxes ticked."""
    body = TEMPLATE
    if no_ai:
        body = body.replace("- [ ] I did not use AI tools", "- [x] I did not use AI tools")
    if used_ai:
        body = body.replace("- [ ] I used AI tools", "- [X] I used AI tools")
    if read:
        body = body.replace(
            "- [ ] I have read and understood every line",
            "- [x] I have read and understood every line",
        )
    return body.replace("Tools and what they did:", f"Tools and what they did: {tools}")


def commit(message: str, author: str = "someone") -> dict[str, object]:
    return {"sha": "abcdef1234", "commit": {"message": message}, "author": {"login": author}}


def test_template_has_every_question(check: ModuleType) -> None:
    unfilled = check.parse_disclosure(TEMPLATE)
    assert not unfilled.no_ai and not unfilled.used_ai and not unfilled.read_every_line
    assert unfilled.tools == ""  # the template's hint is a comment, not an answer
    assert check.parse_disclosure(fill(used_ai=True, read=True, tools="x")).used_ai


def test_no_ai_and_read_passes_without_label(check: ModuleType) -> None:
    verdict = check.decide(check.parse_disclosure(fill(no_ai=True, read=True)), [])
    assert verdict.problems == [] and not verdict.label


def test_ai_use_is_labelled_and_needs_tools_named(check: ModuleType) -> None:
    unnamed = check.decide(check.parse_disclosure(fill(used_ai=True, read=True)), [])
    assert (
        unnamed.label and len(unnamed.problems) == 1 and "name the AI tools" in unnamed.problems[0]
    )
    named = check.parse_disclosure(fill(used_ai=True, read=True, tools="Cursor wrote the tests."))
    assert named.tools == "Cursor wrote the tests."
    verdict = check.decide(named, [])
    assert verdict.label and verdict.problems == []


def test_unfilled_section_fails(check: ModuleType) -> None:
    verdict = check.decide(check.parse_disclosure(TEMPLATE), [])
    assert len(verdict.problems) == 2 and not verdict.label
    assert check.decide(check.parse_disclosure(None), []).problems


def test_both_boxes_ticked_fails(check: ModuleType) -> None:
    both = check.parse_disclosure(fill(no_ai=True, used_ai=True, read=True, tools="Copilot"))
    assert "exactly one" in check.decide(both, []).problems[0]


def test_ai_marks_label_even_when_no_ai_is_ticked(check: ModuleType) -> None:
    marks = check.find_ai_marks(
        [commit("fix: x\n\nCo-Authored-By: Claude Opus <noreply@anthropic.com>")], "fix-x", "dev"
    )
    assert marks == [
        "commit abcdef1 has the trailer `Co-Authored-By: Claude Opus <noreply@anthropic.com>`"
    ]
    verdict = check.decide(check.parse_disclosure(fill(no_ai=True, read=True)), marks)
    assert verdict.label and "says no AI tools were used" in verdict.problems[0]
    assert "Signs of an AI tool found" in check.comment_body(verdict)


@pytest.mark.parametrize(
    ("commits", "branch", "author"),
    [
        ([commit("feat: y\n\nAssisted-by: Gemini 3.5 Pro")], "main-fix", "dev"),
        ([commit("docs: z\n\nGenerated with [Claude Code](https://claude.com)")], "z", "dev"),
        ([commit("fix: w")], "copilot/fix-w", "dev"),
        ([commit("fix: w")], "w", "copilot-swe-agent[bot]"),
        ([commit("fix: w", author="devin-ai-integration[bot]")], "w", "dev"),
    ],
)
def test_ai_marks(
    check: ModuleType, commits: list[dict[str, object]], branch: str, author: str
) -> None:
    assert check.find_ai_marks(commits, branch, author)


def test_human_coauthors_and_ordinary_names_are_not_ai_marks(check: ModuleType) -> None:
    commits = [
        commit("fix: cursor position in the editor\n\nCo-authored-by: Ana Lima <ana@example.com>"),
        commit("feat: add a Gemini backend"),  # a commit about a model is not a mark
    ]
    assert check.find_ai_marks(commits, "fix/cursor", "ana") == []


def test_comment_is_short_when_everything_is_filled_in(check: ModuleType) -> None:
    body = check.comment_body(check.Verdict(label=True))
    assert body.startswith(check.COMMENT_MARKER) and "complete" in body
