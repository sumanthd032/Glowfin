"""LLM drift check: is the documentation *wrong* about the code?

What the zero-token checks can't settle (behaviour, limits, values written in prose) goes to an
LLM, set up for precision rather than coverage, since a drift report people learn to ignore is
worthless:

* the question is "is this statement **incorrect**?" with the verdict first. Asking whether docs
  and code are *consistent* makes models flag nearly everything; asking whether the doc is wrong,
  and allowing "unverifiable", doesn't;
* several statements are judged in one call against the code most related to them (excerpts
  labelled ``C1``, ``C2``; statements ``S1``, ``S2``), which cuts calls several-fold;
* every "incorrect" verdict must cite the lines that show it, and is then confirmed by a second,
  narrower call before it is reported;
* verdicts are cached by statement, context, evidence text and model, so an unchanged
  re-run makes no calls and a run after edits only re-checks what the edits touched.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from glowfin.generation.citations import label
from glowfin.generation.prompt import format_excerpt
from glowfin.utils.cache import DiskCache
from glowfin.utils.logger import get_logger

if TYPE_CHECKING:
    from glowfin.drift.statements import Statement
    from glowfin.generation.llm.base import BaseLLMClient
    from glowfin.generation.prompt import ContextExcerpt

logger = get_logger("drift.judge")

JUDGE_VERSION = 3
BATCH_STATEMENTS = 5
BATCH_EXCERPTS = 8

_JUDGE_SYSTEM = """\
You check whether a project's documentation is wrong about its code.

For each numbered documentation statement, look at the code excerpts and decide:
- "incorrect": the code clearly shows something different from what the statement says: a \
different value, default, limit, name, flag, file or behaviour. Cite the lines that show it.
- "correct": the code clearly shows what the statement says.
- "unverifiable": the excerpts don't settle it, the statement is about something the excerpts \
don't cover (installation, other tools, plans), or you are unsure.
Judge only from the excerpts. Code that is about something else makes a statement \
"unverifiable", never "incorrect".

Reply with a JSON array only, one object per statement, verdict first:
[{"id": "S1", "verdict": "incorrect" | "correct" | "unverifiable", "evidence": "[C2:41-44]", \
"reason": "one short sentence"}]"""

_CONFIRM_SYSTEM = """\
A documentation statement was flagged as wrong about the code. Check it carefully and \
independently. Answer "wrong": true only if the code clearly says something different from the \
statement, so that a reader following the documentation would do or expect something the \
code doesn't. If the code agrees, doesn't settle it, or the difference is only loose wording \
(say "about a minute" for a 60-second timeout), answer false.
Reply with JSON only: {"wrong": true | false, "reason": "one short sentence"}"""


@dataclass
class Judged:
    """The LLM's verdict on one statement."""

    statement: Statement
    verdict: str  # "incorrect" | "correct" | "unverifiable"
    reason: str = ""
    file: str | None = None
    start: int | None = None
    end: int | None = None
    cached: bool = False
    skipped: bool = False  # no verdict was obtained (LLM unavailable, unreadable reply)


@dataclass
class Item:
    statement: Statement
    excerpts: list[ContextExcerpt]

    @property
    def key(self) -> str:
        evidence = "\n".join(sorted(f"{e.file_path}\n{e.text}" for e in self.excerpts))
        s = self.statement
        parent = f"\n{s.parent}" if s.parent else ""
        return DiskCache.make_key(
            f"{JUDGE_VERSION}\n{s.doc_file}\n{s.context}{parent}\n{s.text}\n{evidence}"
        )


def _where(s: Statement) -> str:
    """Where a statement stands: its headings and, for a nested list item, the item above."""
    where = f", under {s.context!r}" if s.context else ""
    return where + (f", in the list item {s.parent!r}" if s.parent else "")


class StatementJudge:
    """Judges documentation statements against code excerpts, in batches, with a cache."""

    def __init__(self, llm: BaseLLMClient, cache: DiskCache | None = None) -> None:
        self.llm = llm
        self.cache = cache
        self.calls = 0
        self.error: Exception | None = None  # why the LLM stopped answering, if it did

    async def judge(self, items: list[Item]) -> list[Judged]:
        results: dict[int, Judged] = {}
        pending: list[tuple[int, Item]] = []
        for index, item in enumerate(items):
            hit = self._cached(item)
            if hit is not None:
                results[index] = hit
            else:
                pending.append((index, item))
        for batch in _batches(pending):
            try:
                for index, judged in await self._judge_batch(batch):
                    results[index] = judged
            except Exception as exc:  # rate limit, outage, bad key: keep what was decided
                logger.warning("The LLM stopped answering drift checks: %s", exc)
                self.error = exc
                break
        for index, item in pending:
            judged = results.get(index) or Judged(
                item.statement,
                "unverifiable",
                "Not checked: the LLM was unavailable.",
                skipped=True,
            )
            results[index] = judged
            if not judged.skipped:
                self._store(item, judged)  # only real verdicts, so a later run retries the rest
        return [results[i] for i in range(len(items))]

    # --- cache --------------------------------------------------------------------------------

    def _cache_key(self, item: Item) -> str:
        return DiskCache.make_key(f"{self.llm.model}\n{item.key}")

    def _cached(self, item: Item) -> Judged | None:
        if self.cache is None:
            return None
        raw = self.cache.get(self._cache_key(item))
        if not isinstance(raw, dict):
            return None
        return Judged(item.statement, cached=True, **raw)

    def _store(self, item: Item, judged: Judged) -> None:
        if self.cache is None:
            return
        self.cache.set(
            self._cache_key(item),
            {
                "verdict": judged.verdict,
                "reason": judged.reason,
                "file": judged.file,
                "start": judged.start,
                "end": judged.end,
            },
        )

    # --- calls ---------------------------------------------------------------------------------

    async def _judge_batch(self, batch: list[tuple[int, Item]]) -> list[tuple[int, Judged]]:
        excerpts: list[ContextExcerpt] = []
        for _, item in batch:
            for excerpt in item.excerpts:
                if excerpt not in excerpts:
                    excerpts.append(excerpt)
        statements = "\n".join(
            f"S{n}. ({item.statement.doc_file}:{item.statement.line}{_where(item.statement)}) "
            f"{item.statement.text}"
            for n, (_, item) in enumerate(batch, start=1)
        )
        code = "\n\n".join(format_excerpt(e, label(i)) for i, e in enumerate(excerpts))
        user = f"Documentation statements:\n{statements}\n\nCode excerpts:\n\n{code}"
        self.calls += 1
        raw = await self.llm.complete([{"role": "user", "content": user}], _JUDGE_SYSTEM)
        verdicts = {str(v.get("id", "")).upper(): v for v in _json_list(raw)}
        out: list[tuple[int, Judged]] = []
        for n, (index, item) in enumerate(batch, start=1):
            data = verdicts.get(f"S{n}")
            if data is None or data.get("verdict") not in {"incorrect", "correct", "unverifiable"}:
                out.append(
                    (index, Judged(item.statement, "unverifiable", "No verdict.", skipped=True))
                )
                continue
            judged = Judged(item.statement, str(data["verdict"]), str(data.get("reason", "")))
            span = _evidence(str(data.get("evidence", "")), excerpts)
            if span is not None:
                judged.file, judged.start, judged.end = span
            if judged.verdict == "incorrect":
                if span is None:
                    judged.verdict, judged.reason = "unverifiable", "No evidence lines were cited."
                else:
                    judged = await self._confirm(judged, excerpts)
            out.append((index, judged))
        return out

    async def _confirm(self, judged: Judged, excerpts: list[ContextExcerpt]) -> Judged:
        """Second, narrow look at a statement the first pass called incorrect."""
        shown = [e for e in excerpts if e.file_path == judged.file] or excerpts[:1]
        s = judged.statement
        user = (
            f"Statement (from {s.doc_file}:{s.line}{_where(s)}): {s.text}\n\n"
            "Code:\n\n" + "\n\n".join(format_excerpt(e) for e in shown[:3])
        )
        self.calls += 1
        raw = await self.llm.complete([{"role": "user", "content": user}], _CONFIRM_SYSTEM)
        data = _json_object(raw)
        if data is not None and data.get("wrong") is True:
            return judged
        judged.verdict = "unverifiable"
        judged.reason = "Not confirmed on a second look."
        return judged


def _batches(pending: list[tuple[int, Item]]) -> list[list[tuple[int, Item]]]:
    """Group statements that share evidence, up to the batch limits."""
    batches: list[list[tuple[int, Item]]] = []
    for index, item in pending:
        keys = {(e.file_path, e.start_line) for e in item.excerpts}
        placed = False
        for batch in batches:
            shown = {(e.file_path, e.start_line) for _, i in batch for e in i.excerpts}
            if (
                len(batch) < BATCH_STATEMENTS
                and keys & shown
                and len(shown | keys) <= BATCH_EXCERPTS
            ):
                batch.append((index, item))
                placed = True
                break
        if not placed:
            batches.append([(index, item)])
    # Pack single leftovers together so a call is never spent on one easy statement alone.
    packed: list[list[tuple[int, Item]]] = []
    for batch in batches:
        last = packed[-1] if packed else None
        shown = (
            {(e.file_path, e.start_line) for _, i in last for e in i.excerpts} if last else set()
        )
        keys = {(e.file_path, e.start_line) for _, i in batch for e in i.excerpts}
        if (
            last is not None
            and len(last) + len(batch) <= BATCH_STATEMENTS
            and len(shown | keys) <= BATCH_EXCERPTS
        ):
            last.extend(batch)
        else:
            packed.append(batch)
    return packed


def _evidence(text: str, excerpts: list[ContextExcerpt]) -> tuple[str, int, int] | None:
    """The cited ``[C2:41-44]`` (or ``[path:41-44]``) span, clamped to what was shown."""
    for match in re.finditer(r"\[\s*(C\d+|[^\[\]\s:]+)\s*:\s*(\d+)(?:\s*-\s*(\d+))?\s*\]", text):
        ref, start = match.group(1), int(match.group(2))
        end = int(match.group(3) or start)
        if ref.startswith("C") and ref[1:].isdigit():
            index = int(ref[1:]) - 1
            candidates = [excerpts[index]] if 0 <= index < len(excerpts) else []
        else:
            candidates = [e for e in excerpts if e.file_path == ref]
        for excerpt in candidates:
            lo, hi = max(start, excerpt.start_line), min(end, excerpt.end_line)
            if lo <= hi:
                return excerpt.file_path, lo, hi
    return None


def _json_list(raw: str) -> list[dict[str, Any]]:
    start = raw.find("[")
    if start < 0:
        return []
    match = re.search(r"\[.*\]", raw[start:], re.DOTALL)
    try:
        data = json.loads(match.group(0)) if match else None
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, list):
        # A reply cut short or with one malformed entry: keep the verdicts that do parse.
        data = []
        for obj in re.finditer(r"\{[^{}]*\}", raw[start:]):
            try:
                data.append(json.loads(obj.group(0)))
            except json.JSONDecodeError:
                continue
        logger.warning("Could not parse every drift verdict; kept %d", len(data))
    return [d for d in data if isinstance(d, dict)]


def _json_object(raw: str) -> dict[str, Any] | None:
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None
