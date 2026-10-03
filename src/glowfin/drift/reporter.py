"""Drift reports: Markdown for people, JSON for tools, SARIF for code scanning, GitHub annotations.

* **Markdown**: the problems (stale references and contradictions) in full, each with the doc
  line, the code that disagrees and a suggestion; everything else as counts.
* **JSON**: every finding, for the web app, baselines and scripts.
* **SARIF 2.1.0**: for GitHub code scanning (``upload-sarif``) and other tools. Each problem is a
  result on its doc line, with the code location as a related location and a line-independent
  fingerprint, so a finding keeps its identity when lines move.
* **GitHub annotations**: ``::warning file=...,line=...::`` workflow commands that put each problem
  on the pull request's diff (GitHub shows at most 50 per job, so the first 50 are written).
"""

from __future__ import annotations

from typing import Any

from glowfin.drift.findings import PROBLEMS, DriftFinding

_STATUS_ORDER = ("contradicted", "stale", "not_found", "supported")
_STATUS_HEADING = {
    "contradicted": "Contradicted by the code",
    "stale": "Names something that isn't in the code",
    "not_found": "Couldn't be checked",
    "supported": "Supported",
}
_RULES = {
    ("stale", "reference"): ("stale-reference", "Docs name something that isn't in the code"),
    ("contradicted", "value"): ("contradicted-value", "Documented value differs from the code"),
    ("contradicted", "claim"): ("contradicted-claim", "Docs contradict the code"),
}
_MAX_ANNOTATIONS = 50


class DriftReporter:
    """Formats drift findings."""

    def __init__(self, findings: list[DriftFinding], repo_name: str = "") -> None:
        self.findings = findings
        self.repo_name = repo_name
        self.usage: dict[str, int] | None = None
        self.notice: str | None = None  # something that went differently (e.g. no LLM)

    @property
    def problems(self) -> list[DriftFinding]:
        return [f for f in self.findings if f.status in PROBLEMS and not f.suppressed]

    def counts(self) -> dict[str, int]:
        """Findings per status (suppressed ones counted apart, under ``suppressed``)."""
        counts = dict.fromkeys((*_STATUS_ORDER, "suppressed"), 0)
        for finding in self.findings:
            counts["suppressed" if finding.suppressed else finding.status] += 1
        return counts

    def suppress(self, fingerprints: set[str]) -> DriftReporter:
        """Mark the findings a person dismissed (they stay listed, but aren't problems)."""
        for finding in self.findings:
            finding.suppressed = finding.fingerprint in fingerprints
        return self

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> DriftReporter:
        findings = [DriftFinding.from_dict(f) for f in data.get("findings", [])]
        report = cls(findings, str(data.get("repo", "")))
        report.notice = data.get("notice") or None
        return report

    def has_contradictions(self) -> bool:
        """True if any statement is contradicted or stale (what ``--ci`` fails on)."""
        return bool(self.problems)

    def without(self, fingerprints: set[str]) -> DriftReporter:
        """The report minus findings already known (a baseline)."""
        kept = [f for f in self.findings if f.fingerprint not in fingerprints]
        report = DriftReporter(kept, self.repo_name)
        report.usage, report.notice = self.usage, self.notice
        return report

    def to_json(self) -> dict[str, object]:
        data: dict[str, object] = {
            "repo": self.repo_name,
            "counts": self.counts(),
            "has_contradictions": self.has_contradictions(),
            "findings": [f.to_dict() for f in self.findings],
        }
        if self.notice:
            data["notice"] = self.notice
        return data

    def to_markdown(self) -> str:
        counts = self.counts()
        title = f"# Documentation drift{f': {self.repo_name}' if self.repo_name else ''}"
        lines = [
            title,
            "",
            f"- Contradicted by the code: **{counts['contradicted']}**",
            f"- Names something that isn't in the code: **{counts['stale']}**",
            f"- Supported: **{counts['supported']}**",
            f"- Couldn't be checked: **{counts['not_found']}**",
        ]
        if counts["suppressed"]:
            lines.append(f"- Suppressed: **{counts['suppressed']}**")
        lines.append("")
        if self.notice:
            lines += [f"> **Note:** {self.notice}", ""]
        if not self.problems:
            lines.append("No stale or contradicted documentation found.")
        for status in ("contradicted", "stale"):
            group = [f for f in self.problems if f.status == status]
            if not group:
                continue
            lines += [f"## {_STATUS_HEADING[status]} ({len(group)})", ""]
            for finding in group:
                lines.extend(self._render_finding(finding))
        return "\n".join(lines).rstrip() + "\n"

    @staticmethod
    def _render_finding(finding: DriftFinding) -> list[str]:
        block = [f"### `{finding.doc_file}:{finding.doc_line}`", "", f"> {finding.claim}", ""]
        if finding.reason:
            block.append(f"- **Why:** {finding.reason}")
        if finding.code_file is not None:
            span = f"{finding.code_start}-{finding.code_end}"
            if finding.code_start == finding.code_end:
                span = str(finding.code_start)
            symbol = f" (`{finding.code_symbol}`)" if finding.code_symbol else ""
            block.append(f"- **Code:** `{finding.code_file}:{span}`{symbol}")
            if finding.code_excerpt:
                block += ["", "```", finding.code_excerpt.strip(), "```"]
        block.append("")
        return block

    def to_sarif(self, tool_version: str = "") -> dict[str, Any]:
        used = {_rule(f) for f in self.problems}
        rules = [
            {
                "id": rule_id,
                "name": rule_id.replace("-", " ").title().replace(" ", ""),
                "shortDescription": {"text": text},
                "defaultConfiguration": {"level": "warning"},
            }
            for (rule_id, text) in sorted(set(_RULES.values()))
            if rule_id in used
        ]
        results = []
        for finding in self.problems:
            result: dict[str, Any] = {
                "ruleId": _rule(finding),
                "level": "warning",
                "message": {"text": f"{finding.reason or 'Documentation drift.'}"},
                "locations": [_location(finding.doc_file, finding.doc_line, finding.doc_line)],
                "partialFingerprints": {"glowfinFindingHash/v1": finding.fingerprint},
            }
            if finding.code_file and finding.code_start:
                related = _location(
                    finding.code_file, finding.code_start, finding.code_end or finding.code_start
                )
                related["id"] = 1
                related["message"] = {"text": "The code"}
                result["relatedLocations"] = [related]
            results.append(result)
        driver: dict[str, Any] = {"name": "Glowfin", "rules": rules}
        if tool_version:
            driver["version"] = tool_version
        return {
            "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
            "version": "2.1.0",
            "runs": [{"tool": {"driver": driver}, "results": results}],
        }

    def to_github(self) -> str:
        """GitHub Actions workflow commands that annotate each problem on its doc line."""
        lines = []
        for finding in self.problems[:_MAX_ANNOTATIONS]:
            title = "Stale documentation" if finding.status == "stale" else "Documentation drift"
            message = finding.reason or finding.claim
            if finding.code_file and finding.code_start:
                message += f" (code: {finding.code_file}:{finding.code_start})"
            lines.append(
                f"::warning file={_escape_property(finding.doc_file)},line={finding.doc_line},"
                f"title={_escape_property(title)}::{_escape_data(message)}"
            )
        return "\n".join(lines) + ("\n" if lines else "")


def _rule(finding: DriftFinding) -> str:
    return _RULES.get((finding.status, finding.kind), ("contradicted-claim", ""))[0]


def _location(path: str, start: int, end: int) -> dict[str, Any]:
    return {
        "physicalLocation": {
            "artifactLocation": {"uri": path, "uriBaseId": "%SRCROOT%"},
            "region": {"startLine": start, "endLine": max(start, end)},
        }
    }


def _escape_data(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_property(text: str) -> str:
    return _escape_data(text).replace(":", "%3A").replace(",", "%2C")
