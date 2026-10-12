"""Tests for what the drift Action posts to GitHub (no GitHub calls)."""

from __future__ import annotations

import json
from pathlib import Path

from glowfin.drift.findings import DriftFinding
from glowfin.drift.github import (
    ISSUE_MARKER,
    count,
    diff_lines,
    fixed,
    issue_body,
    main,
    pr_body,
    review_comments,
)

PATCH = """\
@@ -1,4 +1,5 @@
 # Tool
-Old intro.
+New intro.
+Another line.

 Call `old()`.
@@ -20,2 +21,3 @@ Settings
 | a | b |
+| `max_retries` | `3` |
 | c | d |
\\ No newline at end of file
"""


def _finding(line: int, confidence: str = "high", **extra: object) -> DriftFinding:
    return DriftFinding(
        claim=f"claim {line}",
        doc_file="README.md",
        doc_line=line,
        status="stale",
        score=1.0,
        reason="`old()` is no longer in the code. It is now `new()`.",
        kind="reference",
        subject="old()",
        suggestion="new()",
        confidence=confidence,  # type: ignore[arg-type]
        fix=[{"line": line, "before": "Call `old()`.", "after": "Call `new()`."}],
        **extra,  # type: ignore[arg-type]
    )


def test_diff_lines_are_the_new_files_shown_lines() -> None:
    assert diff_lines(PATCH) == {1, 2, 3, 4, 5, 21, 22, 23}
    assert diff_lines("") == set()


def test_suggestions_only_on_shown_lines_and_only_once() -> None:
    shown = {"README.md": diff_lines(PATCH)}
    on_diff, off_diff, unsure = _finding(5), _finding(40), _finding(4, "medium")
    (comment,) = review_comments([on_diff, off_diff, unsure], shown, posted=set())
    assert comment["path"] == "README.md" and comment["line"] == 5
    assert comment["side"] == "RIGHT" and "start_line" not in comment
    assert comment["body"].startswith(f"<!-- glowfin-fix:{on_diff.fingerprint} -->")
    assert "```suggestion\nCall `new()`.\n```" in comment["body"]
    assert review_comments([on_diff], shown, posted={on_diff.fingerprint}) == []
    assert len(review_comments([unsure], shown, posted=set(), level="medium")) == 1


def test_a_multi_line_fix_suggests_one_block() -> None:
    finding = _finding(2)
    finding.fix = [
        {"line": 3, "before": "b", "after": "B"},
        {"line": 2, "before": "a", "after": "A"},
    ]
    (comment,) = review_comments([finding], {"README.md": {2, 3}}, posted=set())
    assert (comment["start_line"], comment["line"]) == (2, 3)
    assert "```suggestion\nA\nB\n```" in comment["body"]
    finding.fix = [{"line": 2, "before": "a", "after": "A"}, {"line": 9, "before": "", "after": ""}]
    assert review_comments([finding], {"README.md": {2, 9}}, posted=set()) == []


def test_pr_body_lists_each_fix_as_a_diff() -> None:
    findings = [_finding(9), _finding(3), _finding(5, "medium"), _finding(7, suppressed=True)]
    assert [f.doc_line for f in fixed(findings)] == [3, 9]
    body = pr_body(findings, run_url="https://example.test/run/1")
    assert body.startswith("Glowfin found 2 documentation statements")
    assert "### `README.md:3`" in body and "### `README.md:5`" not in body
    assert "-Call `old()`.\n+Call `new()`." in body
    assert body.rstrip().endswith("Found by [this workflow run](https://example.test/run/1).")


def test_issue_body_is_marked_and_cut_to_size() -> None:
    body = issue_body("# Report\n" + "x" * 70_000, "https://example.test/run/1")
    assert body.startswith(ISSUE_MARKER + "\n# Report")
    assert len(body) < 65_536 and "cut short" in body


def test_fixed_files_command(tmp_path: Path, capsys: object) -> None:
    report = tmp_path / "drift.json"
    other = _finding(2)
    other.doc_file = "docs/guide.md"
    report.write_text(json.dumps({"findings": [_finding(3).to_dict(), other.to_dict()]}))
    assert main(["fixed-files", "--report", str(report)]) == 0
    out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert out.splitlines() == ["README.md", "docs/guide.md"]


def test_count_what_the_report_lists_or_what_fails(tmp_path: Path, capsys: object) -> None:
    from glowfin.drift.reporter import DriftReporter

    dismissed = _finding(5)
    dismissed.suppressed = True
    findings = [_finding(2), _finding(3, "medium"), _finding(4, "low"), dismissed]
    report = tmp_path / "drift.json"
    report.write_text(json.dumps(DriftReporter(findings).to_json()))
    assert count(report) == 2  # the report lists medium and above
    assert count(report, "high") == 1
    assert count(report, "low") == 3
    assert main(["count", "--report", str(report), "--level", "medium"]) == 0
    assert capsys.readouterr().out == "2\n"  # type: ignore[attr-defined]
