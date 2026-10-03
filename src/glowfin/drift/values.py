"""Zero-token drift check 2: documented values that differ from the code.

"``max_retries`` defaults to 2" is the most common kind of claim in docs and the easiest to let
go stale. This module finds ``(name, value)`` pairs in the documentation and compares them with
the literal the code assigns to that name, without an LLM:

* table rows with a *Default* (or *Value*) column: the first code span is the name;
* prose like "``max_retries`` (default 2)" or "``timeout`` defaults to 30";
* ``name = value`` lines in TOML/INI examples.

On the code side, a name's candidates are its assignments with a literal value (annotated
defaults, pydantic ``Field(default=...)``, keyword defaults, plain assignments). When several
places assign the name, the ones inside a definition whose name shares a word with the
documentation's heading (``[generation]`` -> ``GenerationConfig``) are preferred. A value that
matches any candidate is supported; one that matches none is contradicted, with the line that
says otherwise as evidence. Names assigned nothing literal are left to the LLM check.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from glowfin.drift.facts import ProjectFacts
    from glowfin.drift.statements import Statement
    from glowfin.storage.symbols import SymbolTable

_VALUE_COLUMNS = ("default", "value", "defaults")
_PROSE_RE = re.compile(
    r"`(?P<key>[A-Za-z_][\w.]*)`[^`.;]{0,40}?\bdefaults?\b(?:\s+(?:is|to|value|of))?\s*[:=]?\s*"
    r"(?P<val>`[^`]+`|[\w.~/+-]+(?:,\d{3})*)",
    re.IGNORECASE,
)
_TOML_RE = re.compile(r"^\s*(?P<key>[A-Za-z_][\w-]*)\s*=\s*(?P<val>[^#]+?)\s*(?:#.*)?$")
_LITERAL_BLOCKS = frozenset({"toml", "ini", "cfg"})
_SKIP_VALUES = frozenset({"", "-", "none.", "n/a", "unset", "required", "empty"})
_STOPWORDS = frozenset(
    "configuration config default defaults columns column key keys value values purpose "
    "settings setting options option the and for with table".split()
)


@dataclass(frozen=True)
class ValueClaim:
    statement: Statement
    key: str
    value: str  # as documented, normalised


@dataclass(frozen=True)
class CodeValue:
    file: str
    line: int
    text: str
    value: str
    owner: str  # qualified name of the enclosing definition ("" at module level)


@dataclass(frozen=True)
class ValueVerdict:
    claim: ValueClaim
    supported: bool
    evidence: CodeValue


def value_claims(statements: list[Statement]) -> list[ValueClaim]:
    """Every ``(name, value)`` pair the documentation states (see the module docstring).

    One-letter names (``x`` in an example) can't be paired with the right assignment, so they
    are left out."""
    return [c for c in _value_claims(statements) if len(c.key) > 1]


def _value_claims(statements: list[Statement]) -> list[ValueClaim]:
    claims: list[ValueClaim] = []
    for statement in statements:
        if statement.columns:
            claims += _table_claim(statement)
        elif statement.block in _LITERAL_BLOCKS:
            match = _TOML_RE.match(statement.text)
            if match:
                value = normalise(match.group("val"))
                if value is not None:
                    claims.append(ValueClaim(statement, match.group("key"), value))
        elif statement.block is None:
            for match in _PROSE_RE.finditer(statement.text):
                value = normalise(match.group("val").strip("`"))
                if value is not None:
                    claims.append(
                        ValueClaim(statement, match.group("key").rsplit(".", 1)[-1], value)
                    )
    return claims


def _table_claim(statement: Statement) -> list[ValueClaim]:
    header = (
        statement.context.rsplit("columns:", 1)[-1].split(",")
        if "columns:" in statement.context
        else []
    )
    names = [h.strip().lower() for h in header]
    index = next((i for i, n in enumerate(names) if n in _VALUE_COLUMNS), None)
    if index is None or index >= len(statement.columns) or not statement.code_spans:
        return []
    key_cell = statement.columns[0]
    keys = re.findall(r"`([A-Za-z_][\w.-]*)`", key_cell)
    if len(keys) != 1:
        return []  # several names in one row ("`A`, `B`"): too ambiguous to pair
    raw = statement.columns[index].strip()
    if not (raw.startswith("`") and raw.endswith("`")):
        return []  # prose like "provider default" is not a literal
    value = normalise(raw.strip("`"))
    return [ValueClaim(statement, keys[0].rsplit(".", 1)[-1], value)] if value is not None else []


def normalise(raw: str) -> str | None:
    """A comparable form of a literal, or ``None`` if it isn't one."""
    text = raw.strip().rstrip(",").strip()
    path = re.fullmatch(r"Path\((['\"])(.*)\1\)", text)
    if path:
        text = path.group(2)
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1]
    lowered = text.lower()
    if lowered in _SKIP_VALUES or " " in text and not text.startswith("["):
        return None
    if lowered in {"true", "false", "none", "null"}:
        return {"null": "none"}.get(lowered, lowered)
    number = text.replace("_", "")
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", number):
        number = number.replace(",", "")  # 3,000
    try:
        value = float(number)
    except ValueError:
        return text
    return str(int(value)) if value == int(value) else str(value)


def code_values(key: str, facts: ProjectFacts, symbols: SymbolTable | None) -> list[CodeValue]:
    """Literal values the code assigns to ``key``."""
    patterns = [
        re.compile(rf"\b{re.escape(key)}\s*:[^=\n]*?=\s*Field\(\s*default=(?P<v>[^,)]+)"),
        re.compile(rf"\b{re.escape(key)}\s*:[^=\n]*?=\s*(?P<v>[^#\n,)]+)"),
        re.compile(rf"(?<![.\w]){re.escape(key)}\s*=(?!=)\s*(?P<v>[^#\n,)]+)"),
    ]
    found: list[CodeValue] = []
    for file, line, text in facts.lines_with(key):
        for pattern in patterns:
            match = pattern.search(text)
            if not match:
                continue
            raw = match.group("v").strip()
            if "default_factory" in raw:
                break
            value = normalise(raw)
            if value is None or not _is_literal(raw):
                break
            found.append(CodeValue(file, line, text.strip(), value, _owner(symbols, file, line)))
            break
    return found


def _is_literal(raw: str) -> bool:
    raw = raw.strip()
    return bool(re.fullmatch(r"-?[\d_.]+|True|False|None|(['\"]).*\1|Path\((['\"]).*\2\)", raw))


def _owner(symbols: SymbolTable | None, file: str, line: int) -> str:
    if symbols is None:
        return ""
    enclosing = [d for d in symbols.defs_in(file) if d.start <= line <= d.end]
    if not enclosing:
        return ""
    return min(enclosing, key=lambda d: d.end - d.start).qualified_name


def check_values(
    claims: list[ValueClaim], facts: ProjectFacts, symbols: SymbolTable | None
) -> list[ValueVerdict]:
    """A verdict for each claim whose name the code assigns a literal to."""
    verdicts: list[ValueVerdict] = []
    for claim in claims:
        candidates = code_values(claim.key, facts, symbols)
        if not candidates:
            continue
        words = {
            w
            for w in re.findall(r"[a-z]{3,}", claim.statement.context.lower())
            if w not in _STOPWORDS
        }
        scoped = [c for c in candidates if any(w in c.owner.lower() for w in words)]
        pool = scoped or candidates
        match = next((c for c in pool if c.value == claim.value), None)
        if match is not None:
            verdicts.append(ValueVerdict(claim, True, match))
        else:
            verdicts.append(ValueVerdict(claim, False, pool[0]))
    return verdicts
