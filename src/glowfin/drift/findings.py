"""Drift findings: what a check concluded about one documentation statement."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Literal

DriftStatus = Literal["supported", "contradicted", "stale", "not_found"]
DriftKind = Literal["reference", "value", "claim"]
Confidence = Literal["high", "medium", "low"]
CONFIDENCE_RANK: dict[str, int] = {"low": 0, "medium": 1, "high": 2}
# Statuses that mean the documentation is wrong (what `--ci` fails on).
PROBLEMS: frozenset[str] = frozenset({"contradicted", "stale"})


@dataclass
class DriftFinding:
    """The verdict on one documentation statement.

    ``status`` is ``stale`` (it names something the code doesn't have), ``contradicted`` (the
    code says otherwise), ``supported`` or ``not_found`` (nothing could settle it). ``kind`` says
    which check decided: ``reference`` and ``value`` are deterministic, ``claim`` used the LLM.
    """

    claim: str
    doc_file: str
    doc_line: int
    status: DriftStatus
    score: float
    code_file: str | None = None
    code_start: int | None = None
    code_end: int | None = None
    code_symbol: str | None = None
    code_excerpt: str = ""
    reason: str = ""
    kind: DriftKind = "claim"
    suggestion: str | None = None
    subject: str | None = None  # the name or key a reference or value check is about
    # How sure the check is: "high" findings have hard evidence (the commit that removed the
    # name, a default the code sets differently); CI gates fail on these by default.
    confidence: Confidence = "high"
    # What backs the finding: the removing commit, the lines the name was on before, ...
    evidence: dict[str, Any] | None = None
    doc_role: str = "current"  # the documentation's role (see glowfin.drift.docset)
    # A certain fix, as edits to the doc's lines: [{"line", "before", "after"}] (see
    # glowfin.drift.fixes). Only renamed names, moved files and changed defaults get one.
    fix: list[dict[str, Any]] | None = None
    fingerprint: str = field(default="")
    suppressed: bool = False  # dismissed by a person; kept in reports, never counted as a problem
    # Why, when the repository dismissed it (``[drift.dismissed]`` in .glowfin.toml): such a
    # dismissal is undone by editing that file, not in the app.
    repo_dismissal: str | None = None

    def __post_init__(self) -> None:
        if not self.fingerprint:
            self.fingerprint = fingerprint(self.doc_file, self.kind, self.claim, self.subject)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DriftFinding:
        """A finding from :meth:`to_dict` output (unknown keys from other versions are ignored)."""
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


def at_least(finding: DriftFinding, level: str) -> bool:
    """Whether a finding is at least as certain as ``level`` ("low", "medium" or "high")."""
    return CONFIDENCE_RANK.get(finding.confidence, 2) >= CONFIDENCE_RANK.get(level, 2)


def fingerprint(doc_file: str, kind: str, text: str, subject: str | None = None) -> str:
    """A finding's identity across runs: independent of its line, so edits above it don't
    change it (used by baselines, SARIF and suppressions). Two names stale in one sentence
    are two findings, so the subject is part of it."""
    normalised = re.sub(r"\s+", " ", text.strip().lower())
    tail = f"\n{subject}" if subject else ""
    return hashlib.sha256(f"{doc_file}\n{kind}\n{normalised}{tail}".encode()).hexdigest()[:16]
