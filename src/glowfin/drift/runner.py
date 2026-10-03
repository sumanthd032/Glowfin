"""Drift detection, cheapest checks first.

:func:`detect_drift` reads the documentation as statements and runs three checks, each only on
what the previous ones left open:

1. **References** (no tokens): names, flags, commands, environment variables and paths the docs
   mention that no longer exist (:mod:`glowfin.drift.references`).
2. **Values** (no tokens): documented defaults that differ from the literal the code assigns
   (:mod:`glowfin.drift.values`).
3. **Claims** (LLM): concrete statements the first two couldn't settle, judged in batches against
   the code most related to them and the definitions of the names they mention, with every
   "incorrect" verdict confirmed and every verdict cached (:mod:`glowfin.drift.judge`).

Without an LLM (``glowfin drift --no-llm``, or no key in CI) the first two still run.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from glowfin.drift.extractor import iter_doc_files
from glowfin.drift.facts import ProjectFacts
from glowfin.drift.findings import DriftFinding
from glowfin.drift.judge import Item, StatementJudge
from glowfin.drift.references import check_references
from glowfin.drift.statements import Statement, read_statements
from glowfin.drift.values import check_values, value_claims
from glowfin.generation.prompt import ContextExcerpt, select_context
from glowfin.generation.redact import redact_excerpts
from glowfin.utils.logger import get_logger

if TYPE_CHECKING:
    from glowfin.generation.llm.base import BaseLLMClient
    from glowfin.storage.metadata import RepoRecord
    from glowfin.utils.cache import DiskCache

logger = get_logger("drift.runner")

# Docs about process rather than behaviour: checked for stale references, not sent to the LLM.
_PROCESS_DOCS = ("contributing", "security", "code_of_conduct", "code-of-conduct", "support")
_DIGIT_RE = re.compile(r"\d")
_LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_WORD_RE = re.compile(r"[A-Za-z]{2,}")
# Fenced blocks that show an example document rather than state facts about this project.
_EXAMPLE_BLOCKS = frozenset({"markdown", "md"})
_EVIDENCE_TOKENS = 900
_EVIDENCE_CHUNKS = 3
DEFAULT_MAX_LLM_STATEMENTS = 60

ProgressCallback = Callable[[str, int, int], None]


@dataclass
class DriftRun:
    findings: list[DriftFinding]
    statements: int = 0
    llm_statements: int = 0
    llm_calls: int = 0
    doc_files: list[str] = field(default_factory=list)
    llm_error: Exception | None = None  # the LLM stopped answering partway (rate limit, outage)
    llm_skipped: int = 0  # statements left unchecked because of it


async def detect_drift(
    state: Any,
    repo: RepoRecord,
    *,
    llm: BaseLLMClient | None = None,
    cache: DiskCache | None = None,
    only_files: set[str] | None = None,
    max_llm_statements: int = DEFAULT_MAX_LLM_STATEMENTS,
    redact: bool = True,
    progress: ProgressCallback | None = None,
) -> DriftRun:
    """Check ``repo``'s documentation against its code (see the module docstring)."""
    root = Path(repo.source)
    docs = [
        (rel, text) for rel, text in iter_doc_files(root) if only_files is None or rel in only_files
    ]
    statements = [s for rel, text in docs for s in read_statements(rel, text)]
    run = await check_statements(
        state,
        repo,
        statements,
        llm=llm,
        cache=cache,
        max_llm_statements=max_llm_statements,
        redact=redact,
        progress=progress,
    )
    run.doc_files = [rel for rel, _ in docs]
    return run


async def check_statements(
    state: Any,
    repo: RepoRecord,
    statements: list[Statement],
    *,
    llm: BaseLLMClient | None = None,
    cache: DiskCache | None = None,
    max_llm_statements: int = DEFAULT_MAX_LLM_STATEMENTS,
    redact: bool = True,
    progress: ProgressCallback | None = None,
    llm_filter: Callable[[Statement], bool] | None = None,
) -> DriftRun:
    """Run the three checks on ``statements`` (from docs, or a single statement to fact-check)."""
    report = progress or (lambda _stage, _done, _total: None)
    root = Path(repo.source)
    report("references", 0, len(statements))

    facts = await asyncio.to_thread(ProjectFacts.build, root, state.config.index.ignore_file)
    symbols = state.symbol_table(repo.id)
    definitions = {d.name for d in symbols.defs} if symbols is not None else set()
    findings: list[DriftFinding] = []
    decided: set[tuple[str, int]] = set()

    for ref in await asyncio.to_thread(check_references, statements, facts, definitions):
        decided.add((ref.statement.doc_file, ref.statement.line))
        findings.append(
            DriftFinding(
                claim=ref.statement.text,
                doc_file=ref.statement.doc_file,
                doc_line=ref.statement.line,
                status="stale",
                score=1.0,
                reason=ref.reason,
                kind="reference",
                suggestion=ref.suggestion,
                subject=ref.name,
            )
        )
    report("values", len(findings), len(statements))
    for verdict in await asyncio.to_thread(check_values, value_claims(statements), facts, symbols):
        s = verdict.claim.statement
        decided.add((s.doc_file, s.line))
        evidence = verdict.evidence
        findings.append(
            DriftFinding(
                claim=s.text,
                doc_file=s.doc_file,
                doc_line=s.line,
                status="supported" if verdict.supported else "contradicted",
                score=1.0,
                code_file=evidence.file,
                code_start=evidence.line,
                code_end=evidence.line,
                code_symbol=evidence.owner or None,
                code_excerpt=evidence.text,
                reason=(
                    f"The docs say `{verdict.claim.key}` is `{verdict.claim.value}`; the code says "
                    f"`{evidence.value}`."
                    if not verdict.supported
                    else f"`{verdict.claim.key}` is `{evidence.value}` in the code."
                ),
                kind="value",
                suggestion=None if verdict.supported else evidence.value,
                subject=verdict.claim.key,
            )
        )

    run = DriftRun(findings, statements=len(statements))
    if llm is None:
        return run
    wanted = llm_filter or needs_llm
    candidates = [s for s in statements if (s.doc_file, s.line) not in decided and wanted(s)]
    candidates.sort(key=lambda s: not _DIGIT_RE.search(s.text))  # values and limits first
    candidates = candidates[:max_llm_statements]
    report("claims", 0, len(candidates))
    items: list[Item] = []
    for i, statement in enumerate(candidates, start=1):
        excerpts = await _evidence(state, repo, statement, symbols)
        if redact:
            excerpts, _ = redact_excerpts(excerpts)
        if excerpts:
            items.append(Item(statement, excerpts))
        if i % 10 == 0:
            report("claims", i, len(candidates))
    judge = StatementJudge(llm, cache)
    judged = await judge.judge(items)
    run.llm_statements, run.llm_calls, run.llm_error = len(items), judge.calls, judge.error
    for item, result in zip(items, judged, strict=True):
        if result.skipped:
            run.llm_skipped += 1
            continue
        s = item.statement
        excerpt = _shown(item.excerpts, result.file, result.start, result.end)
        status = {"incorrect": "contradicted", "correct": "supported"}.get(
            result.verdict, "not_found"
        )
        findings.append(
            DriftFinding(
                claim=s.text,
                doc_file=s.doc_file,
                doc_line=s.line,
                status=status,  # type: ignore[arg-type]
                score=1.0 if status != "not_found" else 0.0,
                code_file=result.file,
                code_start=result.start,
                code_end=result.end,
                code_excerpt=excerpt,
                reason=result.reason,
                kind="claim",
            )
        )
    report("done", len(findings), len(findings))
    return run


def symbols_from_source(facts: ProjectFacts) -> Any:
    """A symbol table built by parsing the code directly (no index, no models)."""
    from glowfin.ingestion.parser import TreeSitterParser
    from glowfin.ingestion.walker import detect_language
    from glowfin.storage.symbols import DefRow, SymbolTable

    parser = TreeSitterParser()
    defs: list[DefRow] = []
    for rel, text in facts.code_text.items():
        language = detect_language(rel)
        if language is None:
            continue
        parsed = parser.parse_file(rel, text, language)
        defs += [
            DefRow(rel, d.name, d.parent, d.kind, d.start_line, d.end_line, None, d.signature)
            for d in parsed.walk()
        ]
    return SymbolTable(defs, [], [])


class OfflineState:
    """Just enough of the app state for the zero-token checks: config and a parsed symbol table."""

    def __init__(self, config: Any, root: Path) -> None:
        self.config = config
        self._root = root
        self._symbols: Any = None

    def symbol_table(self, _repo_id: str) -> Any:
        if self._symbols is None:
            facts = ProjectFacts.build(self._root, self.config.index.ignore_file)
            self._symbols = symbols_from_source(facts)
        return self._symbols


def needs_llm(statement: Statement) -> bool:
    """Whether a statement states something concrete enough to check (and is worth a call)."""
    name = statement.doc_file.rsplit("/", 1)[-1].lower()
    if name.startswith(_PROCESS_DOCS):
        return False
    text = statement.text
    if statement.block in _EXAMPLE_BLOCKS:
        return False
    if len(_WORD_RE.findall(_LINK_RE.sub("", text))) < 3:
        return False  # navigation: links with nothing to check between them
    if statement.in_code_block:
        if "#" not in text:
            return False  # a bare command: its names and flags were checked already
        text = text.split("#", 1)[1]
    if len(text.split()) < 3 and not statement.columns:
        return False
    return bool(_DIGIT_RE.search(text) or statement.code_spans or '"' in text)


async def _evidence(
    state: Any, repo: RepoRecord, statement: Statement, symbols: Any
) -> list[ContextExcerpt]:
    """The code a statement is about: definitions of the names it mentions, then what search
    and the reranker find most related (code only: docs can't be their own evidence)."""
    query = f"{statement.context}: {statement.text}" if statement.context else statement.text
    retriever = state.build_retriever(repo.id)
    candidates = await retriever.retrieve(query, top_k=20, code_only=True)
    chunks = []
    if symbols is not None:
        ids = [
            d.chunk_id
            for span in statement.code_spans
            for d in symbols.lookup(span.removesuffix("()").rsplit(".", 1)[-1])[:1]
            if d.chunk_id
        ]
        if ids:
            chunks += retriever.store.get_by_ids(ids)
    if candidates:
        scored = await asyncio.to_thread(
            state.reranker.rerank_with_scores, query, candidates, _EVIDENCE_CHUNKS
        )
        threshold = state.reranker.relevance_threshold
        chunks += [c for c, score in scored if score >= threshold]
    unique = list({c.chunk_id: c for c in chunks}.values())[: _EVIDENCE_CHUNKS + 2]
    return select_context(unique, max_tokens=_EVIDENCE_TOKENS, max_lines=40) if unique else []


def _shown(
    excerpts: list[ContextExcerpt], file: str | None, start: int | None, end: int | None
) -> str:
    if file is None or start is None or end is None:
        return ""
    for excerpt in excerpts:
        if excerpt.file_path == file and excerpt.start_line <= start <= excerpt.end_line:
            lines = excerpt.lines[start - excerpt.start_line : end - excerpt.start_line + 1]
            return "\n".join(lines[:20])
    return ""
