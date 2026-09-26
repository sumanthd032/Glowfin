"""Doc-drift detection: claim extractor, NLI entailment checker, and report generator."""

from glowfin.drift.checker import DriftChecker, DriftFinding, DriftStatus
from glowfin.drift.extractor import ClaimExtractor, DocClaim, iter_doc_files
from glowfin.drift.reporter import DriftReporter

__all__ = [
    "ClaimExtractor",
    "DocClaim",
    "DriftChecker",
    "DriftFinding",
    "DriftReporter",
    "DriftStatus",
    "iter_doc_files",
]
