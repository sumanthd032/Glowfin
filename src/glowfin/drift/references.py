"""Zero-token drift check 1: things the docs name that no longer exist.

Documentation goes stale most often by naming something the code renamed or removed: a function,
a command-line flag, a subcommand, an environment variable, a file. This module finds the names
in code formatting (backticks, shell examples) and checks each against the working tree with
:class:`~glowfin.drift.facts.ProjectFacts`:

* **subcommands** of the project's own programs (``glowfin serve``): a definition or an exact
  string in the code;
* **flags** (``--full``): a string literal in the code;
* **environment variables**: read somewhere in the code (example files like ``.env.example``
  don't count). Only names with the project's own prefix are checked, so ``HOME`` or a third
  party's variable is never reported;
* **file paths**: present in the repository;
* **identifiers** (``snake_case``, ``camelCase``, ``module.attr``, ``call()``): in the code.

To keep false alarms out, a missing name is only reported when there is evidence it was real:
it appears in the git history, or something nearly identical exists now (which is then offered
as "did you mean"). Placeholders in examples never existed and are left alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from glowfin.drift.facts import ProjectFacts
    from glowfin.drift.statements import Statement

_SHELL_BLOCKS = frozenset({"bash", "sh", "shell", "console", "zsh", "", "powershell", "ps1"})
_ENV_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$")
_ENV_ASSIGN_RE = re.compile(r"(?:^|\s|export\s+)([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)=")
_FLAG_RE = re.compile(r"^--?[A-Za-z][\w-]*$")
_IDENT_RE = re.compile(r"^[A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*)*(?:\(\))?$")
_PATH_EXT_RE = re.compile(
    r"\.(py|pyi|md|rst|toml|ya?ml|json|cfg|ini|sh|ts|tsx|js|jsx|mjs|go|rs|java|rb|php|cs|kt|"
    r"swift|c|h|cpp|hpp|sql|txt|lock|example|env)$"
)


@dataclass(frozen=True)
class StaleReference:
    statement: Statement
    kind: str  # "subcommand" | "flag" | "env" | "path" | "identifier"
    name: str
    suggestion: str | None

    @property
    def reason(self) -> str:
        what = {
            "subcommand": "command",
            "flag": "flag",
            "env": "environment variable",
            "path": "file",
            "identifier": "name",
        }[self.kind]
        hint = f" Did you mean `{self.suggestion}`?" if self.suggestion else ""
        return f"The {what} `{self.name}` doesn't exist in the code.{hint}"


def check_references(
    statements: list[Statement], facts: ProjectFacts, definitions: set[str]
) -> list[StaleReference]:
    """Every reference in ``statements`` to something that is gone (see the module docstring)."""
    found: list[StaleReference] = []
    seen: set[tuple[str, int, str]] = set()
    for statement in statements:
        for kind, name in _references(statement, facts):
            key = (statement.doc_file, statement.line, name)
            if key in seen:
                continue
            seen.add(key)
            stale = _stale(kind, name, statement, facts, definitions)
            if stale is not None:
                found.append(stale)
    return found


def _references(statement: Statement, facts: ProjectFacts) -> list[tuple[str, str]]:
    refs: list[tuple[str, str]] = []
    if statement.block is not None and statement.block in _SHELL_BLOCKS:
        refs += _command_references(statement.text, facts)
        refs += [("env", m) for m in _ENV_ASSIGN_RE.findall(statement.text)]
    for span in statement.code_spans:
        refs += _command_references(span, facts)
        refs += _span_reference(span)
    return refs


def _command_references(text: str, facts: ProjectFacts) -> list[tuple[str, str]]:
    """The first path, the subcommand and the flags of a command line."""
    tokens = text.split("#", 1)[0].split()
    while tokens and (tokens[0] in {"$", ">"} or "=" in tokens[0]):
        tokens = tokens[1:]  # prompt markers and VAR=value prefixes
    if not tokens:
        return []
    first = tokens[0]
    if first.startswith("./") or ("/" in first and _PATH_EXT_RE.search(first)):
        return [("path", first.removeprefix("./"))]
    if first not in facts.scripts:
        return []
    refs: list[tuple[str, str]] = []
    rest = tokens[1:]
    if rest and re.fullmatch(r"[a-z][\w-]*", rest[0]):
        refs.append(("subcommand", rest[0]))
    refs += [("flag", t.split("=", 1)[0]) for t in rest if _FLAG_RE.match(t.split("=", 1)[0])]
    return refs


def _span_reference(span: str) -> list[tuple[str, str]]:
    text = span.strip()
    if not text or " " in text or any(c in text for c in "<>{}*~$|"):
        return []
    if text.startswith(("http://", "https://")):
        return []
    if _ENV_RE.match(text):
        return [("env", text)]
    if _FLAG_RE.match(text):
        return [("flag", text)]
    path = re.sub(r":\d+(-\d+)?$", "", text).removeprefix("./")
    if not path.startswith("/") and ("/" in path or _PATH_EXT_RE.search(path)):
        if _PATH_EXT_RE.search(path) or path.endswith("/"):
            return [("path", path.rstrip("/"))]
        return []
    if _IDENT_RE.match(text) and _looks_like_code(text):
        return [("identifier", text.removesuffix("()").rsplit(".", 1)[-1])]
    return []


def _looks_like_code(text: str) -> bool:
    bare = text.removesuffix("()")
    return (
        text.endswith("()")
        or ("_" in bare.strip("_") and any(c.isalpha() for c in bare))
        or bool(re.search(r"[a-z0-9][A-Z]", bare))
        or ("." in bare and not _PATH_EXT_RE.search(bare))
    )


def _stale(
    kind: str, name: str, statement: Statement, facts: ProjectFacts, definitions: set[str]
) -> StaleReference | None:
    if kind == "subcommand":
        candidates = definitions | {s for s in facts.strings if re.fullmatch(r"[a-z][\w-]*", s)}
        variants = {name, name.replace("-", "_")}
        if variants & candidates:
            return None
        # Commands are functions, or strings a dispatcher compares against (stricter there).
        hint = facts.close_match(name, definitions, cutoff=0.75) or facts.close_match(
            name, candidates - definitions, cutoff=0.85
        )
        return StaleReference(statement, kind, name, hint) if hint else None
    if kind == "flag":
        if name in facts.flags or name in facts.strings:
            return None
        hint = facts.close_match(name, facts.flags, cutoff=0.8)
        if hint or facts.existed(name):
            return StaleReference(statement, kind, name, hint)
        return None
    if kind == "env":
        if name in facts.env_vars:
            return None
        if name.split("_", 1)[0] not in facts.env_prefixes and not facts.existed(name):
            return None  # someone else's variable
        hint = facts.close_match(name, facts.env_vars, cutoff=0.75)
        if hint or facts.existed(name):
            return StaleReference(statement, kind, name, hint)
        return None
    if kind == "path":
        if facts.path_exists(name) or any(f.endswith("/" + name) for f in facts.files):
            return None
        # A file suggestion must be good: git's own rename record, or a near-identical path.
        hint = facts.renamed_to(name) or facts.close_match(name, facts.files, cutoff=0.9)
        if hint or facts.existed(name, path=True):
            return StaleReference(statement, kind, name, hint)
        return None
    if kind == "identifier":
        if facts.identifier_exists(name):
            return None
        hint = facts.close_match(name, definitions, cutoff=0.85)
        if hint or facts.existed(name):
            return StaleReference(statement, kind, name, hint)
        return None
    return None
