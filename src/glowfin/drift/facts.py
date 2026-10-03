"""What exists in a repository, for checking the references its docs make.

:class:`ProjectFacts` is built once per drift run from the working tree (no LLM, no index needed
beyond the symbol table): the repository's files and directories, every identifier, string
literal and ``--flag`` in its code, the environment variables the code reads, and the names of
its command-line programs (from ``pyproject.toml``, ``package.json`` or ``Cargo.toml``).

It can also ask git whether something *used to* exist. A name the docs mention that is missing
now is only reported when it existed once (it was renamed or removed) or something very close
exists now (a typo, a near-rename); a placeholder in an example (``src/router.py``) never existed,
so it is left alone.
"""

from __future__ import annotations

import difflib
import json
import re
import subprocess
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from glowfin.ingestion.walker import CODE_LANGUAGES, detect_language, iter_repo_files
from glowfin.utils.ignore import IgnoreFilter
from glowfin.utils.logger import get_logger

logger = get_logger("drift.facts")

_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_STRING_RE = re.compile(r"""(?P<q>["'])(?P<body>(?:\\.|(?!(?P=q)).){1,200})(?P=q)""")
_FLAG_RE = re.compile(r"""["'](--?[A-Za-z][\w-]*)["']""")
_ENV_RE = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")
# Files that list environment variables without reading them, and so don't prove one exists.
_ENV_EXAMPLES = (".env.example", ".env.sample", ".env.template", "docker-compose")


@dataclass
class ProjectFacts:
    """The names, files and literals a repository's code defines."""

    root: Path
    files: set[str] = field(default_factory=set)
    dirs: set[str] = field(default_factory=set)
    identifiers: set[str] = field(default_factory=set)
    strings: set[str] = field(default_factory=set)
    flags: set[str] = field(default_factory=set)
    env_vars: set[str] = field(default_factory=set)
    scripts: set[str] = field(default_factory=set)
    code_text: dict[str, str] = field(default_factory=dict)  # code file -> text
    _history: dict[str, bool] = field(default_factory=dict)

    @classmethod
    def build(cls, root: str | Path, ignore_file: str = ".glowfinignore") -> ProjectFacts:
        root = Path(root).expanduser().resolve()
        facts = cls(root=root)
        ignore = IgnoreFilter.for_repo(root, ignore_file)
        for path in iter_repo_files(root, ignore):
            rel = path.relative_to(root).as_posix()
            facts.files.add(rel)
            parts = rel.split("/")[:-1]
            facts.dirs.update("/".join(parts[: i + 1]) for i in range(len(parts)))
            language = detect_language(rel, include_docs=False)
            if language not in CODE_LANGUAGES:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if len(text) > 1_000_000:
                continue
            facts.code_text[rel] = text
            facts.identifiers.update(_IDENT_RE.findall(text))
            facts.strings.update(m.group("body") for m in _STRING_RE.finditer(text))
            facts.flags.update(_FLAG_RE.findall(text))
            facts.env_vars.update(_ENV_RE.findall(text))
        facts.scripts = _console_scripts(root)
        return facts

    # --- existence -----------------------------------------------------------------------------

    def path_exists(self, path: str) -> bool:
        path = path.strip("/")
        return path in self.files or path in self.dirs

    def identifier_exists(self, name: str) -> bool:
        return name in self.identifiers or name in self.strings

    @cached_property
    def env_prefixes(self) -> set[str]:
        """Prefixes of the environment variables the code reads (``GLOWFIN`` of ``GLOWFIN_X``)."""
        return {name.split("_", 1)[0] for name in self.env_vars}

    def close_match(
        self, name: str, candidates: set[str] | list[str], cutoff: float = 0.8
    ) -> str | None:
        found = difflib.get_close_matches(name, list(candidates), n=1, cutoff=cutoff)
        return found[0] if found else None

    # --- history ---------------------------------------------------------------------------------

    def existed(self, term: str, *, path: bool = False) -> bool:
        """Whether ``term`` (a path, or text in the code) was in this repository's history."""
        key = f"{'p' if path else 's'}:{term}"
        if key not in self._history:
            self._history[key] = self._git_history(term, path)
        return self._history[key]

    def _git_history(self, term: str, path: bool) -> bool:
        if not (self.root / ".git").exists():
            return False
        args = ["git", "-C", str(self.root), "log", "--all", "--format=%H", "-1"]
        args += ["--", term] if path else [f"-S{term}", "--", *_code_globs()]
        try:
            out = subprocess.run(args, capture_output=True, text=True, timeout=30, check=False)
        except (OSError, subprocess.SubprocessError):
            return False
        return bool(out.stdout.strip())

    def renamed_to(self, path: str) -> str | None:
        """Where git says ``path`` was renamed to, if it was.

        Rename detection needs both sides of the change, so it can't be limited to the old
        path: find the commit that removed ``path``, then look for the rename in that commit.
        """
        if not (self.root / ".git").exists():
            return None

        def git(*args: str) -> str:
            try:
                out = subprocess.run(
                    ["git", "-C", str(self.root), *args],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                return ""
            return out.stdout

        removed_in = git("log", "--all", "--diff-filter=D", "--format=%H", "-1", "--", path)
        commit = removed_in.strip()
        if not commit:
            return None
        changes = git("show", "-M", "--diff-filter=R", "--name-status", "--format=", commit)
        for line in changes.splitlines():
            parts = line.split("\t")
            if len(parts) == 3 and parts[1] == path and self.path_exists(parts[2]):
                return parts[2]
        return None

    def lines_with(self, needle: str) -> list[tuple[str, int, str]]:
        """``(file, line, text)`` of every code line containing ``needle``."""
        hits = []
        for file, text in self.code_text.items():
            if needle not in text:
                continue
            for number, line in enumerate(text.splitlines(), start=1):
                if needle in line:
                    hits.append((file, number, line))
        return hits


def _code_globs() -> list[str]:
    from glowfin.ingestion.walker import EXTENSION_LANGUAGES

    return [f"*{ext}" for ext in EXTENSION_LANGUAGES]


def _console_scripts(root: Path) -> set[str]:
    """Names of the command-line programs the project installs."""
    names: set[str] = set()
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        import tomllib

        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            names.update(data.get("project", {}).get("scripts", {}))
            names.update(data.get("tool", {}).get("poetry", {}).get("scripts", {}))
        except (tomllib.TOMLDecodeError, AttributeError):
            pass
    package = root / "package.json"
    if package.is_file():
        try:
            data = json.loads(package.read_text(encoding="utf-8"))
            bin_field = data.get("bin")
            if isinstance(bin_field, dict):
                names.update(bin_field)
            elif isinstance(bin_field, str) and data.get("name"):
                names.add(str(data["name"]).rsplit("/", 1)[-1])
        except (ValueError, AttributeError):
            pass
    cargo = root / "Cargo.toml"
    if cargo.is_file():
        import tomllib

        try:
            data = tomllib.loads(cargo.read_text(encoding="utf-8"))
            names.update(b.get("name") for b in data.get("bin", []) if b.get("name"))
            if (root / "src" / "main.rs").is_file() and data.get("package", {}).get("name"):
                names.add(data["package"]["name"])
        except (tomllib.TOMLDecodeError, AttributeError):
            pass
    return {n for n in names if n}


def is_env_example(path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    return name.startswith(_ENV_EXAMPLES)
