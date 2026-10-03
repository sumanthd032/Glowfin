"""Drift findings: what a check concluded about one documentation statement."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Literal

DriftStatus = Literal["supported", "contradicted", "stale", "not_found"]
DriftKind = Literal["reference", "value", "claim"]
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
    fingerprint: str = field(default="")
    suppressed: bool = False  # dismissed by a person; kept in reports, never counted as a problem

    def __post_init__(self) -> None:
        if not self.fingerprint:
            self.fingerprint = fingerprint(self.doc_file, self.kind, self.claim)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DriftFinding:
        """A finding from :meth:`to_dict` output (unknown keys from other versions are ignored)."""
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


def fingerprint(doc_file: str, kind: str, text: str) -> str:
    """A finding's identity across runs: independent of its line, so edits above it don't
    change it (used by baselines, SARIF and suppressions)."""
    normalised = re.sub(r"\s+", " ", text.strip().lower())
    return hashlib.sha256(f"{doc_file}\n{kind}\n{normalised}".encode()).hexdigest()[:16]
