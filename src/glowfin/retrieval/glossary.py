"""A project's vocabulary: the terms and abbreviations its people use for its code.

Issues and questions say "KCP", "CQ" or "admission check" where the code says
``KubeadmControlPlane``, ``ClusterQueue`` and ``AdmissionCheck``. Search by meaning doesn't know a
project's own abbreviations, and words don't match names, so such questions miss the code they are
about. The glossary maps a term to the code names it means, from (the first that has the term
wins):

1. the repository's ``.glowfin.toml``, where maintainers can say it outright::

       [glossary]
       KCP = "KubeadmControlPlane"
       "admission check" = ["AdmissionCheck", "AdmissionCheckController"]

2. its glossary pages (``GLOSSARY.md``, ``docs/**/glossary.md``, ``terminology.md``) and the
   "Glossary" or "Terminology" sections of its README, CONTRIBUTING and AGENTS files: each entry's
   term, and the code names its definition gives, in backticks or as its leading words
   ("Kubeadm Control plane Provider" is ``KubeadmControlPlane``);
3. the code itself: an abbreviation that is the initials of one type the code uses far more than
   any other type with those initials ("CQ" is ``ClusterQueue``).

A term is kept only when the code defines a name it maps to, so a glossary entry about a concept
the code doesn't name (or a typo in the config) changes nothing.
"""

from __future__ import annotations

import re
import tomllib
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from glowfin.utils.logger import get_logger

if TYPE_CHECKING:
    from glowfin.storage.symbols import SymbolTable

logger = get_logger("glossary")

TYPE_KINDS = frozenset({"class", "struct", "interface", "trait", "type", "enum"})
# Abbreviations the code-derived glossary never expands: they are general vocabulary.
COMMON_ACRONYMS = frozenset(
    "API APIS CLI UI UX URL URI HTTP HTTPS JSON YAML TOML XML HTML CSS JS TS ID IDS OS IO CPU GPU "
    "RAM PR PRS CI CD OK TLS SSL DNS IP TCP UDP SQL DB AWS GCP GKE EKS AKS EOF UTF ASCII SDK LLM AI "
    "ML RPC GRPC REST FAQ TODO WIP LGTM PTAL TBD NA OOM RBAC SSH TTL CRUD MVP GUI IDE VM VMS KB MB "
    "GB TB US PID UID GID ENV CSV PDF PNG SVG JWT OAUTH SAML ORM AST CRLF LF NPM PIP CVE ACL "
    "QPS RPS SLA SLO SLI E2E QA UTC GMT NOT AND THE FIX BUG NEW OLD ALL ANY NONE NULL TRUE FALSE "
    "WARN ERROR FAIL PASS INFO DEBUG NOTE BREAKING FEATURE TRACE FATAL GET POST PUT PATCH DELETE "
    "HEAD OPTIONS YES NO".split()
)
# What the code says an abbreviation means must say it this many times more often than any
# other meaning.
DOMINANCE = 3.0
# Abbreviations worked out from the code per lookup (each reads code text); the rest of a long
# text's capitals are only matched against the configured and documented terms.
MAX_DERIVED = 4

# Declarations of a variable `{v}` (or its plural) with a type, as the languages write them:
# Go parameters and receivers `(cq *kueue.ClusterQueue`, `var cq ClusterQueue`, literals
# `cq := &kueue.ClusterQueue{`, annotations `cq: ClusterQueue`, Java/C# `ClusterQueue cq =`.
_VARIABLE_PATTERNS = (
    r"[(,]\s*{v}s?\s+(?:\*|\[\]\*?)?(?:\w+\.)?([A-Z]\w*)",
    r"\bvar\s+{v}s?\s+(?:\*|\[\]\*?)?(?:\w+\.)?([A-Z]\w*)",
    r"(?<![\w.$]){v}s?\s*:?=\s*&?(?:\w+\.)?([A-Z]\w*)\s*\{{",
    r"(?<![\w.$]){v}s?\s*:\s*(?:\w+\.)?([A-Z]\w*)",
    r"\b([A-Z]\w*)(?:<[^<>\n]*>)?\s+{v}s?\s*[=;,)]",
)
_ABBREV_RE = re.compile(r"(?<![\w.$/-])([A-Z][A-Z0-9]{1,5})(s?)(?![\w$/-])")
_CAMEL_WORD_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\d|\b)|[A-Z]?[a-z]+|\d+")
_GLOSSARY_FILE_RE = re.compile(r"(?:^|/)(?:glossary|terminology)(?:\.[\w-]+)?\.mdx?$", re.I)
_STEERING_FILES = ("README.md", "CONTRIBUTING.md", "AGENTS.md", "docs/README.md")
_GLOSSARY_HEADING_RE = re.compile(
    r"^(#{1,6})[ \t]+(?:glossary|terminology|terms|abbreviations|acronyms)[ \t#]*$", re.I | re.M
)
_HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t#]*$", re.M)
_GLOSSARY_WORD_RE = re.compile(r"\b(?:glossary|terminology|abbreviations|acronyms)\b", re.I)
_LIST_ENTRY_RE = re.compile(
    r"^\s*[-*+]\s+(?:\*\*|__|`)(?P<term>[^*_`\n]{1,40})(?:\*\*|__|`)\s*(?:\([^)\n]*\))?"
    r"\s*[:\u2013\u2014-]?\s*(?P<text>.*)$",
    re.M,
)
_TABLE_ROW_RE = re.compile(r"^\|\s*(?P<term>[^|\n]{1,40}?)\s*\|\s*(?P<text>[^|\n]+?)\s*\|", re.M)
_DEFINITION_LIST_RE = re.compile(r"^(?P<term>[^\s:#|>-][^\n]{0,39})\n:\s+(?P<text>.+)$", re.M)
_BACKTICK_RE = re.compile(r"`([A-Za-z_][\w.:]*)`")
_LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_MARKUP_RE = re.compile(r"[*_`]")


@dataclass(frozen=True)
class Term:
    """A word or abbreviation and the code names it stands for."""

    term: str  # as the project writes it: "KCP", "admission check"
    names: tuple[str, ...]
    source: str  # ".glowfin.toml", the glossary file, or "code"

    @property
    def note(self) -> str:
        return f"{self.term} means {', '.join(self.names)}"


class Glossary:
    """The terms of one repository, looked up in a question or an issue.

    ``search`` finds the code chunks whose text holds any of some strings (the chunk store's
    exact-text scan); without it, abbreviations are read from the symbol table alone.
    """

    def __init__(
        self,
        terms: Iterable[Term],
        table: SymbolTable | None = None,
        search: Callable[[Sequence[str]], Sequence[Any]] | None = None,
    ) -> None:
        self.table = table
        self.search = search
        self.abbreviations: dict[str, Term] = {}
        self.phrases: dict[str, Term] = {}
        for term in terms:
            if is_abbreviation(term.term):
                self.abbreviations.setdefault(term.term, term)
            else:
                self.phrases.setdefault(term.term.lower(), term)
        words = sorted(self.phrases, key=len, reverse=True)
        self._phrase_re = (
            re.compile(r"(?<![\w-])(" + "|".join(map(re.escape, words)) + r")s?(?![\w-])", re.I)
            if words
            else None
        )
        self._initials: dict[str, list[str]] | None = None
        self._types: set[str] = set()
        self._name_words: set[str] = set()
        self._derived: dict[str, Term | None] = {}

    @property
    def listed(self) -> int:
        """How many terms the config and glossary pages define. Abbreviations the code explains
        are worked out when a text uses them, so a glossary listing none still finds those."""
        return len(self.abbreviations) + len(self.phrases)

    def find(self, text: str) -> list[Term]:
        """The terms ``text`` uses, in the order it uses them. Abbreviations match as written
        (``KCP``, plural ``KCPs``); phrases in any case."""
        found: dict[str, Term] = {}
        derived = 0
        for match in _ABBREV_RE.finditer(text):
            token = match.group(1)
            term = self.abbreviations.get(token)
            if term is None and token in self._derived:
                term = self._derived[token]
            elif term is None and self._worth_deriving(token) and derived < MAX_DERIVED:
                derived += 1
                term = self._from_code(token)
            if term is not None:
                found.setdefault(term.term, term)
        if self._phrase_re is not None:
            for match in self._phrase_re.finditer(text):
                term = self.phrases[match.group(1).lower()]
                found.setdefault(term.term, term)
        return list(found.values())

    def _from_code(self, token: str) -> Term | None:
        """The type ``token`` abbreviates, when the code makes it clear: first from what the
        code calls variables of each type (``cq *ClusterQueue``, ``wl *Workload``), then, when
        the code doesn't use the abbreviation in its own names (``TASFlavorSnapshot``: there it
        is a word of its own), from the initials of its types (``KubeadmControlPlane``)."""
        self._index()
        term = None
        # A ClusterQueueSnapshot or ClusterQueueReference variable is still a cluster queue:
        # count it for the type whose initials the abbreviation is.
        bases = sorted(self._initials.get(token, []) if self._initials else [], key=len)
        votes: dict[str, int] = defaultdict(int)
        for name, count in self._variable_types(token.lower()).items():
            votes[next((b for b in bases if name.startswith(b)), name)] += count
        named = _dominant(votes, at_least=3)
        if named is not None and token not in _CAMEL_WORD_RE.findall(named):
            term = Term(token, (named,), "code")
        elif token not in self._name_words and token.lower() not in self._name_words:
            names = sorted(set(self._initials.get(token, []) if self._initials else []))
            if names:
                uses = self._uses(names)
                best = _dominant(uses, at_least=2)
                if best is not None:
                    term = Term(token, (best,), "code")
        self._derived[token] = term
        return term

    def _worth_deriving(self, token: str) -> bool:
        return not (self.table is None or token in COMMON_ACRONYMS or token in self.table.by_name)

    def _index(self) -> None:
        if self._initials is not None or self.table is None:
            return
        self._initials = defaultdict(list)
        for d in self.table.defs:
            words = _CAMEL_WORD_RE.findall(d.name)
            self._name_words.update(words)
            if words:
                self._name_words.add(words[0].lower())
            if d.kind in TYPE_KINDS and not d.parent:
                self._types.add(d.name)
                initials = acronym(d.name)
                if len(initials) >= 2:
                    self._initials[initials].append(d.name)

    def _variable_types(self, variable: str) -> dict[str, int]:
        """How often the code declares a variable, parameter or receiver called ``variable``
        (or its plural) with each of the repository's types."""
        if self.search is None:
            return {}
        counts: dict[str, int] = defaultdict(int)
        patterns = [re.compile(p.format(v=re.escape(variable))) for p in _VARIABLE_PATTERNS]
        for chunk in self.search([variable]):
            body = chunk.body
            for pattern in patterns:
                for match in pattern.finditer(body):
                    if match.group(1) in self._types:
                        counts[match.group(1)] += 1
        return counts

    def _uses(self, names: Sequence[str]) -> dict[str, int]:
        """How much the code uses each type: the files whose text names it, or (with no text
        to read) its methods and the calls to it."""
        if self.search is not None:
            chunks = self.search(names)
            return {n: name_spread(chunks, n) for n in names}
        assert self.table is not None
        methods: dict[str, int] = defaultdict(int)
        wanted = set(names)
        for d in self.table.defs:
            if d.parent in wanted:
                methods[d.parent] += 1
        return {n: methods[n] + len(self.table.refs_by_name.get(n, [])) for n in names}


def _dominant(counts: dict[str, int], *, at_least: int) -> str | None:
    """The name counted at least ``at_least`` times and DOMINANCE times more than any other."""
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])
    if not ranked or ranked[0][1] < at_least:
        return None
    second = ranked[1][1] if len(ranked) > 1 else 0
    return ranked[0][0] if ranked[0][1] >= DOMINANCE * second else None


def with_terms(query: str, terms: Sequence[Term]) -> str:
    """``query`` with the code names its project terms stand for, for search."""
    names = [n for term in terms for n in term.names if n not in query]
    return f"{query} ({', '.join(dict.fromkeys(names))})" if names else query


def is_abbreviation(term: str) -> bool:
    return bool(re.fullmatch(r"[A-Z][A-Z0-9]{1,5}", term))


def acronym(name: str) -> str:
    """The initials of a CamelCase name: ``ClusterQueue`` is ``CQ``, ``HTTPRoute`` is ``HR``."""
    return "".join(word[0].upper() for word in _CAMEL_WORD_RE.findall(name) if word[0].isalpha())


def name_spread(chunks: Iterable[object], name: str) -> int:
    """The number of files among ``chunks`` (index chunks) whose text uses ``name`` as a word."""
    word = re.compile(rf"(?<![\w$]){re.escape(name)}(?![\w$])")
    return len(
        {
            c.file_path  # type: ignore[attr-defined]
            for c in chunks
            if name in c.body and word.search(c.body)  # type: ignore[attr-defined]
        }
    )


# --- building it ---------------------------------------------------------------------------------


def build_glossary(
    root: Path | None,
    table: SymbolTable | None,
    files: Iterable[str] = (),
    search: Callable[[Sequence[str]], Sequence[Any]] | None = None,
) -> Glossary:
    """The glossary of the repository checked out at ``root`` (its indexed ``files``)."""
    terms: list[Term] = []
    if root is not None and table is not None:
        terms += config_terms(root, table)
        for path in glossary_files(files):
            try:
                text = (root / path).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if not _GLOSSARY_FILE_RE.search(path):
                text = glossary_section(text)
            terms += doc_terms(text, table, path)
    return Glossary(terms, table, search)


def config_terms(root: Path, table: SymbolTable) -> list[Term]:
    """``[glossary]`` in the repository's ``.glowfin.toml``: terms whose names the code defines."""
    for name in (".glowfin.toml", ".repolens.toml"):
        path = root / name
        if not path.is_file():
            continue
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            logger.warning("Couldn't read the glossary in %s: %s", path, exc)
            return []
        entries = data.get("glossary") or {}
        terms = []
        for term, value in entries.items() if isinstance(entries, dict) else ():
            names = [value] if isinstance(value, str) else value
            if not isinstance(names, list):
                continue
            defined = tuple(n for n in names if isinstance(n, str) and table.lookup(n))
            if defined:
                terms.append(Term(str(term).strip(), defined, name))
            else:
                logger.warning("Glossary term %r in %s names nothing the code defines", term, name)
        return terms
    return []


def glossary_files(files: Iterable[str]) -> list[str]:
    """The glossary pages, then the files that may hold a glossary section."""
    files = list(files)
    pages = sorted(f for f in files if _GLOSSARY_FILE_RE.search(f))
    steering = [f for f in _STEERING_FILES if f in set(files)]
    return pages + steering


def glossary_section(text: str) -> str:
    """The "Glossary" (or "Terminology") section of a Markdown document, if it has one."""
    match = _GLOSSARY_HEADING_RE.search(text)
    if match is None:
        return ""
    level = len(match.group(1))
    rest = text[match.end() :]
    for heading in _HEADING_RE.finditer(rest):
        if len(heading.group(1)) <= level:
            return rest[: heading.start()]
    return rest


def doc_terms(text: str, table: SymbolTable, source: str) -> list[Term]:
    """The entries of a glossary text whose definitions name code: headings with a paragraph
    under them, bold or code list items, table rows and definition lists."""
    entries: list[tuple[str, str]] = []
    headings = list(_HEADING_RE.finditer(text))
    for i, heading in enumerate(headings):
        following = headings[i + 1] if i + 1 < len(headings) else None
        body = text[heading.end() : following.start() if following else len(text)].strip()
        term = _clean(heading.group(2))
        if len(term) <= 1 or not body:  # the alphabet index ("## A") or an empty section
            continue
        # The page's title ("Glossary", "Kueue terminology") and sections that hold entries
        # under deeper headings ("## Control plane terms") introduce entries; they aren't one.
        if _GLOSSARY_WORD_RE.search(term) or (
            following is not None and len(following.group(1)) > len(heading.group(1))
        ):
            continue
        entries.append((term, body))
    entries += [(_clean(m["term"]), m["text"]) for m in _LIST_ENTRY_RE.finditer(text)]
    for row in _TABLE_ROW_RE.finditer(text):
        term = _clean(row["term"])
        if term and not set(term) <= set("-: ") and term.lower() not in ("term", "name"):
            entries.append((term, row["text"]))
    entries += [(_clean(m["term"]), m["text"]) for m in _DEFINITION_LIST_RE.finditer(text)]
    terms: dict[str, Term] = {}
    for term, definition in entries:
        if not term or len(term.split()) > 4:
            continue
        names = _names_in(term, definition, table)
        if names and term.lower() not in {n.lower() for n in names}:
            terms.setdefault(term, Term(term, names, source))
    return list(terms.values())


def _names_in(term: str, definition: str, table: SymbolTable) -> tuple[str, ...]:
    """The code names a glossary entry means: the names its definition puts in backticks, or
    the type its leading words name, or (for "Machine Deployment") the term's own words."""
    first = _LINK_RE.sub(r"\1", definition.strip().split("\n\n", 1)[0])
    named = [n for n in _BACKTICK_RE.findall(first) if n in table.by_name]
    if named:
        return tuple(dict.fromkeys(named))[:3]
    for words in (_words(first), _words(term)):
        for size in range(min(5, len(words)), 1, -1):
            candidate = "".join(w[:1].upper() + w[1:] for w in words[:size])
            if any(d.kind in TYPE_KINDS for d in table.by_name.get(candidate, [])):
                if not is_abbreviation(term) or acronym(candidate) in (term, term[:-1]):
                    return (candidate,)
                break
    return ()


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Z]{2,}(?![a-z])|[A-Za-z][a-z0-9]*", _MARKUP_RE.sub("", text))[:6]


def _clean(term: str) -> str:
    return _MARKUP_RE.sub("", _LINK_RE.sub(r"\1", term)).strip().rstrip(":")
