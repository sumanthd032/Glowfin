"""Tests for drift report formats and finding fingerprints."""

from __future__ import annotations

from glowfin.drift.findings import DriftFinding, fingerprint
from glowfin.drift.reporter import DriftReporter


def _findings() -> list[DriftFinding]:
    return [
        DriftFinding(
            claim="| `timeout` | `60` |",
            doc_file="docs/config.md",
            doc_line=12,
            status="contradicted",
            score=1.0,
            code_file="src/config.py",
            code_start=40,
            code_end=40,
            code_symbol="Settings",
            code_excerpt="timeout: int = 30",
            reason="The docs say `timeout` is `60`; the code says `30`.",
            kind="value",
            suggestion="30",
            subject="timeout",
        ),
        DriftFinding(
            claim="Run `tool serv`.",
            doc_file="README.md",
            doc_line=7,
            status="stale",
            score=1.0,
            reason="The command `serv` doesn't exist in the code. Did you mean `serve`?",
            kind="reference",
            suggestion="serve",
            subject="serv",
        ),
        DriftFinding("It is fast.", "README.md", 3, "not_found", 0.0),
        DriftFinding("It returns a list.", "README.md", 4, "supported", 1.0, kind="claim"),
    ]


def test_counts_and_problems() -> None:
    report = DriftReporter(_findings(), "demo")
    assert report.counts() == {
        "contradicted": 1,
        "stale": 1,
        "not_found": 1,
        "supported": 1,
        "suppressed": 0,
    }
    assert [f.status for f in report.problems] == ["contradicted", "stale"]
    assert report.has_contradictions()


def test_baseline_removes_known_findings() -> None:
    report = DriftReporter(_findings(), "demo")
    known = {f.fingerprint for f in report.problems}
    remaining = report.without(known)
    assert not remaining.has_contradictions()
    assert remaining.counts()["supported"] == 1


def test_suppressed_findings_are_listed_but_not_problems() -> None:
    findings = _findings()
    report = DriftReporter(findings).suppress({findings[1].fingerprint})
    assert [f.status for f in report.problems] == ["contradicted"]
    assert report.counts()["stale"] == 0 and report.counts()["suppressed"] == 1
    assert "## Names something that isn't in the code" not in report.to_markdown()
    assert "- Suppressed: **1**" in report.to_markdown()
    assert len(report.to_sarif()["runs"][0]["results"]) == 1
    restored = DriftReporter.from_json(report.to_json()).suppress(set())
    assert len(restored.problems) == 2


def test_fingerprint_ignores_line_and_spacing_but_not_text() -> None:
    a = DriftFinding("Run  `tool serv`.", "README.md", 7, "stale", 1.0, kind="reference")
    b = DriftFinding("run `tool serv`.", "README.md", 90, "stale", 1.0, kind="reference")
    assert a.fingerprint == b.fingerprint
    assert fingerprint("README.md", "reference", "Run `tool serve`.") != a.fingerprint
    assert fingerprint("docs/a.md", "reference", "Run `tool serv`.") != a.fingerprint


def test_markdown_lists_problems_with_code() -> None:
    text = DriftReporter(_findings(), "demo").to_markdown()
    assert text.startswith("# Documentation drift: demo\n")
    assert "## Contradicted by the code (1)" in text
    assert "## Names something that isn't in the code (1)" in text
    assert "- **Code:** `src/config.py:40` (`Settings`)" in text
    assert "timeout: int = 30" in text
    assert "It is fast." not in text  # only problems are shown in full


def test_markdown_when_clean() -> None:
    text = DriftReporter(_findings()[2:]).to_markdown()
    assert "No stale or contradicted documentation found." in text


def test_sarif_has_rules_locations_and_fingerprints() -> None:
    findings = _findings()
    sarif = DriftReporter(findings).to_sarif("0.2.0")
    assert sarif["version"] == "2.1.0"
    (run,) = sarif["runs"]
    assert run["tool"]["driver"]["version"] == "0.2.0"
    assert {r["id"] for r in run["tool"]["driver"]["rules"]} == {
        "contradicted-value",
        "stale-reference",
    }
    value, stale = run["results"]
    assert value["ruleId"] == "contradicted-value"
    region = value["locations"][0]["physicalLocation"]["region"]
    assert region == {"startLine": 12, "endLine": 12}
    related = value["relatedLocations"][0]["physicalLocation"]
    assert related["artifactLocation"]["uri"] == "src/config.py"
    assert value["partialFingerprints"]["glowfinFindingHash/v1"] == findings[0].fingerprint
    assert "relatedLocations" not in stale


def test_github_annotations_escape_properties_and_data() -> None:
    finding = DriftFinding(
        "a", "docs/a,b:c.md", 5, "stale", 1.0, reason="Line one\nline two 100%", kind="reference"
    )
    out = DriftReporter([finding, *_findings()[2:]]).to_github()
    assert out == (
        "::warning file=docs/a%2Cb%3Ac.md,line=5,title=Stale documentation::"
        "Line one%0Aline two 100%25\n"
    )


def test_github_annotations_are_capped() -> None:
    many = [
        DriftFinding(f"x{n}", "README.md", n, "stale", 1.0, reason="r", kind="reference")
        for n in range(80)
    ]
    assert DriftReporter(many).to_github().count("::warning") == 50
    assert DriftReporter([]).to_github() == ""
