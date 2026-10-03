"""Documentation, read as checkable statements.

Drift checks need the documentation as small units with exact locations. :func:`read_statements`
turns a Markdown (or reStructuredText) file into :class:`Statement` objects without any LLM:

* each sentence of prose and each list item;
* each table row, with the table's column headers as context (so a ``Default`` column is known
  to hold default values);
* each line inside a fenced code block, tagged with the block's language (shell commands, TOML,
  YAML), since commands, flags and config keys in examples drift too.

Every statement keeps its 1-based line, the headings above it and its code spans (the text in
backticks), which is what the reference and value checks work from.

Lines can be excluded from checks with ``<!-- glowfin-ignore -->`` (that line, or the next one
when the marker stands alone) or a ``<!-- glowfin-ignore-start -->`` ...
``<!-- glowfin-ignore-end -->`` block; ``<!-- glowfin-ignore-file -->`` skips the whole file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_FENCE_RE = re.compile(r"^\s{0,3}(```+|~~~+)\s*([\w+-]*)")
_ATX_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_TABLE_SEPARATOR_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_CODE_SPAN_RE = re.compile(r"``(.+?)``|`([^`\n]+)`")
_SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z`(\"])")
_IGNORE = "glowfin-ignore"
# Fenced blocks that draw rather than state (diagrams, ASCII art, sample output).
_DIAGRAM_BLOCKS = frozenset({"mermaid", "text", "plain", "plaintext", "ascii", "dot", "output"})
_SKIP_LINE_RE = re.compile(r"^\s*(!\[|\[[^\]]+\]:\s|<img\b|<p\b|</p>|<div\b|</div>|<br|<a\b)")


@dataclass(frozen=True)
class Statement:
    """One checkable unit of documentation."""

    doc_file: str
    line: int  # 1-based line where the statement starts
    text: str
    context: str = ""  # headings above it (and table columns for a table row)
    code_spans: tuple[str, ...] = ()
    block: str | None = None  # language of the fenced block it came from ("" if unnamed)
    columns: tuple[str, ...] = field(default=(), compare=False)  # table cells, for table rows

    @property
    def in_code_block(self) -> bool:
        return self.block is not None


def code_spans(text: str) -> tuple[str, ...]:
    return tuple((m.group(1) or m.group(2)).strip() for m in _CODE_SPAN_RE.finditer(text))


def read_statements(doc_file: str, text: str) -> list[Statement]:
    """Split one documentation file into statements (see the module docstring)."""
    if f"{_IGNORE}-file" in text:
        return []
    lines = text.splitlines()
    statements: list[Statement] = []
    headings: list[tuple[int, str]] = []
    fence: str | None = None
    fence_lang = ""
    ignoring_block = False
    ignoring_diagram = False
    ignore_next = False
    paragraph: list[tuple[int, str]] = []
    table_header: tuple[str, ...] = ()

    def context() -> str:
        return " > ".join(title for _, title in headings)

    def flush() -> None:
        nonlocal paragraph
        if paragraph:
            statements.extend(_sentences(doc_file, paragraph, context()))
        paragraph = []

    for number, line in enumerate(lines, start=1):
        if _IGNORE + "-start" in line:
            flush()
            ignoring_block = True
            continue
        if _IGNORE + "-end" in line:
            ignoring_block = False
            continue
        fence_match = _FENCE_RE.match(line)
        if fence is not None:
            if (
                fence_match
                and fence_match.group(1).startswith(fence[0])
                and not fence_match.group(2)
            ):
                fence = None
                ignoring_diagram = False
                continue
            if line.strip() and not ignoring_block and not ignoring_diagram:
                statements.append(
                    Statement(
                        doc_file,
                        number,
                        line.strip(),
                        context(),
                        code_spans(line),
                        block=fence_lang,
                    )
                )
            continue
        if fence_match:
            flush()
            fence, fence_lang = fence_match.group(1), fence_match.group(2).lower()
            if fence_lang in _DIAGRAM_BLOCKS:
                ignoring_diagram = True
            continue
        if ignoring_block:
            continue
        if _IGNORE in line:
            if not line.replace(f"<!-- {_IGNORE} -->", "").strip():
                ignore_next = True  # the marker stands alone: it covers the next line
            flush()
            continue
        if ignore_next and line.strip():
            ignore_next = False
            flush()
            continue
        heading = _ATX_RE.match(line)
        if heading:
            flush()
            level = len(heading.group(1))
            headings = [h for h in headings if h[0] < level] + [(level, _plain(heading.group(2)))]
            table_header = ()
            continue
        stripped = line.strip()
        if stripped.startswith("|"):
            flush()
            cells = tuple(c.strip() for c in stripped.strip("|").split("|"))
            if _TABLE_SEPARATOR_RE.match(stripped):
                continue
            if not table_header:
                table_header = tuple(_plain(c) for c in cells)
                continue
            where = context()
            columns = f"columns: {', '.join(table_header)}"
            statements.append(
                Statement(
                    doc_file,
                    number,
                    stripped,
                    f"{where} | {columns}" if where else columns,
                    code_spans(stripped),
                    columns=cells,
                )
            )
            continue
        table_header = () if not stripped.startswith("|") else table_header
        if not stripped or _SKIP_LINE_RE.match(stripped) or stripped.startswith("<!--"):
            flush()
            continue
        if _LIST_RE.match(line):
            flush()
            paragraph = [(number, _LIST_RE.sub("", line).strip())]
            continue
        paragraph.append((number, stripped))
    flush()
    return [s for s in statements if s.text.strip(" -*|")]


def _sentences(doc_file: str, paragraph: list[tuple[int, str]], where: str) -> list[Statement]:
    """Split a paragraph into sentences, each starting on the line it begins on."""
    text = ""
    starts: list[tuple[int, int]] = []  # (character offset, line number)
    for number, line in paragraph:
        starts.append((len(text), number))
        text += line + " "
    out: list[Statement] = []
    offset = 0
    for piece in _SENTENCE_END_RE.split(text.strip()):
        if piece.strip():
            first = next((n for off, n in reversed(starts) if off <= offset), paragraph[0][0])
            out.append(Statement(doc_file, first, piece.strip(), where, code_spans(piece)))
        offset = text.find(piece, offset) + len(piece)
    return out


def _plain(text: str) -> str:
    return re.sub(r"[`*_]", "", text).strip()


def read_doc_files(root: Path, paths: list[str]) -> dict[str, str]:
    """Read the given documentation files (repo-relative) as text."""
    return {p: (root / p).read_text(encoding="utf-8", errors="replace") for p in paths}
