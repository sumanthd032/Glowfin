"""Zero-token drift check 1: names and files the docs mention that the code removed.

Documentation goes stale most often by naming something the code renamed or removed: a
function, a flag, a subcommand, an environment variable, a Make target, a package script, a
file. This check reads the mentions in code formatting (:mod:`glowfin.drift.mentions`) and
reports one only with evidence (:mod:`glowfin.drift.history`):

1. **absent now**: not a word in any tracked file that isn't documentation (so a name kept in a
   Makefile, a CI file, a YAML manifest or a struct tag still counts as existing);
2. **removed**: a word in the project's own files at an earlier commit on ``HEAD``'s
   first-parent history; the commit that removed it is found and shown;
3. **owned** (for high confidence): just before the removal, the project *defined* it (a
   ``def``/``func``/``class``, a struct field or JSON tag, a flag definition, an environment
   read, a Make target, a ``package.json`` script). A name the project only *used* (a call into
   someone else's library) is reported at low confidence, since the docs may well be about that
   library.

Names that never existed here (placeholders, other tools' flags, other projects' APIs) have no
history and are never reported.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from glowfin.drift.docset import DocRole
from glowfin.drift.mentions import Mention, mentions

if TYPE_CHECKING:
    from glowfin.drift.docset import Tree
    from glowfin.drift.history import History, Removal
    from glowfin.drift.project import Project
    from glowfin.drift.statements import Statement

Confidence = Literal["high", "medium", "low"]
CONFIDENCE_ORDER: dict[str, int] = {"low": 0, "medium": 1, "high": 2}

_ENV_READ_RE = re.compile(
    r"getenv|LookupEnv|environ|env::var|env!|process\.env|ENV\[|ENV\.fetch|System\.getenv|"
    r"envvar|env_var|EnvVar|envVar|os\.Getenv|envconfig|\benv\b|Env\(|getEnv|import\.meta\.env",
    re.IGNORECASE,
)
_DEF_KEYWORDS = (
    r"def|class|func|fn|function|type|struct|enum|interface|trait|module|macro_rules!|const|"
    r"let|var|val|static|record|object|typedef|union|namespace|package|alias"
)
_MAKEFILE_RE = re.compile(r"(^|/)(Makefile|makefile|GNUmakefile|[^/]+\.mk)$")


@dataclass(frozen=True)
class Evidence:
    """Why a reference is reported: the commit that removed it and where it was before."""

    commit: str | None = None  # full sha; None for uncommitted changes
    date: str | None = None
    subject: str | None = None
    before: tuple[tuple[str, int, str], ...] = ()  # (file, line, text) just before the removal
    defined: bool = False  # the project defined it (vs only used it)
    read_from_env: bool = False  # an environment variable, not a constant or a setting
    published: bool = False  # the commit is on the remote's branch (a forge link to it works)

    def to_dict(self) -> dict[str, object]:
        return {
            "commit": self.commit,
            "date": self.date,
            "subject": self.subject,
            "before": [list(b) for b in self.before],
            "defined": self.defined,
            "read_from_env": self.read_from_env,
            "published": self.published,
        }


@dataclass(frozen=True)
class StaleReference:
    statement: Statement
    kind: str
    name: str  # as the docs write it
    suggestion: str | None
    confidence: Confidence = "high"
    evidence: Evidence = field(default_factory=Evidence)
    program: str | None = None

    @property
    def reason(self) -> str:
        what = {
            "identifier": f"`{self.name}` is no longer in the code",
            "flag": f"`{self.program or 'the program'}` no longer has the flag `{self.name}`",
            "subcommand": f"`{self.program or 'the program'}` no longer has the command "
            f"`{self.name.split()[-1]}`",
            "env": f"The code no longer reads `{self.name}`"
            if self.evidence.read_from_env
            else f"`{self.name}` is no longer in the code",
            "make": f"The Makefile no longer has the target `{self.name.split()[-1]}`",
            "script": f"`package.json` no longer has the script `{self.name.split()[-1]}`",
            "path": f"`{self.name}` no longer exists",
        }.get(self.kind, f"`{self.name}` is gone")
        e = self.evidence
        if e.commit:
            when = f"; it was removed in {e.commit[:9]} ({e.date}, “{_short(e.subject or '')}”)"
        else:
            when = "; it was removed in uncommitted changes"
        hint = f" It is now `{self.suggestion}`." if self.suggestion else ""
        if self.kind == "path" and self.suggestion:
            hint = f" It moved to `{self.suggestion}`."
        return f"{what}{when}.{hint}"


def _short(text: str, limit: int = 72) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def check_references(
    statements: list[Statement],
    project: Project,
    history: History,
    tree: Tree,
    roles: dict[str, DocRole] | None = None,
) -> list[StaleReference]:
    """Every mention in ``statements`` of something the code removed (see the module docstring)."""
    roles = roles or {}
    own = _doc_definitions(statements)
    found = [
        m
        for s in statements
        for m in mentions(s, project)
        if not (m.kind == "path" and _readers_file(m, roles.get(s.doc_file), tree))
    ]
    words = {v for m in found if m.kind != "path" for v in _variants(m)}
    present = history.present_now(words)

    absent: list[Mention] = []
    path_candidates: dict[Mention, list[str]] = {}
    for m in found:
        if m.kind == "path":
            options = _path_options(m, tree)
            if not _path_exists(options, tree):
                absent.append(m)
                path_candidates[m] = options
    # Paths the ignore files cover are build outputs or local files (``./configure``,
    # ``target/release/rg``, ``.env``): not being in git is how they are meant to be.
    ignored = history.ignored(p for ps in path_candidates.values() for p in ps)
    for m, options in list(path_candidates.items()):
        if any(o in ignored for o in options):
            absent.remove(m)
            del path_candidates[m]
    # A flag whose spelling is gone while a variable of the same words remains
    # (``--resource-name`` renamed, ``resourceName`` kept): stale if the flag was a literal.
    respelled: set[Mention] = set()
    for m in found:
        if m.kind == "path":
            continue
        if m.kind == "make" and project.make_target_exists(m.lookup):
            continue
        elif m.kind == "script" and m.lookup in project.scripts:
            continue
        elif not any(v in present for v in _variants(m)):
            absent.append(m)
        elif m.kind == "flag" and "-" in m.lookup and m.lookup not in present:
            absent.append(m)
            respelled.add(m)

    removed = history.removals({m.lookup for m in absent if m.kind != "path"})
    removed_paths = history.path_removals({p for ps in path_candidates.values() for p in ps})

    out: list[StaleReference] = []
    seen: set[tuple[str, int, str]] = set()
    for m in absent:
        removal: Removal | None
        suggestion: str | None
        if m.kind == "path":
            removal = next(
                (removed_paths[p] for p in path_candidates[m] if p in removed_paths), None
            )
            suggestion = removal.renamed_to if removal else None
            defined = removal is not None
        else:
            removal = removed.get(m.lookup)
            if removal is None:
                continue
            if m.kind == "identifier" and m.lookup.lower() in own.get(m.statement.doc_file, ()):
                # The doc's own example defines it ("simple_page = Blueprint(...)"): only drift
                # if the project's source, not just an example app, had it.
                if not any(_in_source(path) for path, _, _ in removal.before):
                    continue
            defined = _defined(m, removal.before)
            if m.kind == "flag" and not m.attributed and not defined:
                continue  # no program named and never defined here: another tool's flag
            if m in respelled and (
                not _literal_flag(m, removal.before) or _derived_flag(m, history)
            ):
                continue  # the flag comes from the variable's name (clap, typer): still there
            suggestion = _suggestion(m, removal.renamed_to)
        if removal is None:
            continue
        doc = m.statement.doc_file
        key = (doc, m.statement.line, m.lookup)
        if key in seen:
            continue
        seen.add(key)
        env_only = m.kind == "env" and not _owned(m, removal.before)
        confidence = _confidence(m, defined, roles.get(doc, DocRole.CURRENT), project, env_only)
        if m in respelled and removal.renamed_to is None and confidence == "high":
            # The literal went away without a visible rename: perhaps now derived from the
            # variable (``#[arg(long)] resource_name``), so a person should look.
            confidence = "medium"
        commit = removal.commit
        out.append(
            StaleReference(
                m.statement,
                m.kind,
                m.shown,
                suggestion,
                confidence,
                Evidence(
                    commit.sha if commit else None,
                    commit.date if commit else None,
                    commit.subject if commit else None,
                    tuple(_shown_lines(m, removal.before)),
                    defined,
                    m.kind == "env" and _env_read(m, removal.before),
                    bool(commit and history.published(commit.sha)),
                ),
                m.program,
            )
        )
    return out


# Names an example in the doc itself defines: "simple_page = Blueprint(...)", "def show():".
_DOC_DEF_RE = re.compile(
    r"\b(?:def|class|func|fn|function|type|struct|enum|interface|trait|const|let|var|val|"
    r"module|macro)\s+\*?([A-Za-z_]\w*)|^\s*([A-Za-z_]\w*)\s*(?::[^=]+)?:?=(?!=)"
)


def _doc_definitions(statements: list[Statement]) -> dict[str, set[str]]:
    """Per doc file, the names its own code examples define: those are the example's, not the
    project's, so their absence from the code is not drift."""
    out: dict[str, set[str]] = {}
    for s in statements:
        if s.block is None:
            continue
        for match in _DOC_DEF_RE.finditer(s.text):
            out.setdefault(s.doc_file, set()).add((match.group(1) or match.group(2)).lower())
    return out


# Files every project may have. Named on their own in user-facing docs ("add this to your
# `.pre-commit-config.yaml`"), they mean the reader's project, not this repository.
_COMMON_FILES = frozenset(
    {
        ".travis.yml", ".gitlab-ci.yml", ".circleci", "appveyor.yml", "azure-pipelines.yml",
        "jenkinsfile", ".drone.yml", ".pre-commit-config.yaml", ".pre-commit-hooks.yaml",
        ".golangci.yml", ".golangci.yaml", ".eslintrc", ".eslintrc.js", ".eslintrc.json",
        ".eslintrc.cjs", "eslint.config.js", "eslint.config.mjs", ".prettierrc",
        ".prettierrc.json", "prettier.config.js", "tsconfig.json", "jsconfig.json",
        ".editorconfig", ".gitignore", ".gitattributes", ".dockerignore", ".npmrc", ".nvmrc",
        ".python-version", ".tool-versions", "renovate.json", ".flake8", "setup.cfg", "tox.ini",
        "mypy.ini", "pytest.ini", "ruff.toml", ".ruff.toml", ".rubocop.yml", "rustfmt.toml",
        "clippy.toml", "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
        "pnpm-workspace.yaml", "pyproject.toml", "setup.py", "requirements.txt",
        "requirements-dev.txt", "pipfile", "pipfile.lock", "poetry.lock", "uv.lock",
        "cargo.toml", "cargo.lock", "go.mod", "go.sum", "gemfile", "gemfile.lock", "pom.xml",
        "build.gradle", "build.gradle.kts", "settings.gradle", "makefile", "cmakelists.txt",
        "dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml",
        "_config.yml", "mkdocs.yml", "book.toml", "hugo.toml", "netlify.toml", "vercel.json",
        "vite.config.js", "vite.config.ts", "webpack.config.js", "babel.config.js", ".babelrc",
        ".env", ".envrc", ".env.example", "readme.md", "license", "changelog.md",
        "codeowners", "dependabot.yml",
    }
)  # fmt: skip
_CONTRIBUTOR_DIRS = frozenset(
    "developer developers development dev devel contributing contributors contributor "
    "internals hacking maintainers maintainer".split()
)
_CONTRIBUTOR_STEMS = frozenset(
    "contributing development developing hacking agents claude maintainers building build "
    "install releasing release".split()
)


def _readers_file(m: Mention, role: DocRole | None, tree: Tree) -> bool:
    """A well-known project file named on its own in a doc written for the project's users."""
    path = m.lookup.removeprefix("./").strip("/")
    if "/" in path or path.lower() not in _COMMON_FILES:
        return False
    doc = m.statement.doc_file
    parts = doc.lower().split("/")
    stem = posixpath.splitext(parts[-1])[0]
    if role == DocRole.PROCESS or stem in _CONTRIBUTOR_STEMS:
        return False
    if any(p in _CONTRIBUTOR_DIRS for p in parts[:-1]):
        return False
    folder = posixpath.dirname(doc)
    if folder and not re.search(r"(^|/)(docs?|documentation|site|website|guides?)(/|$)", folder):
        # A README next to the code it describes (web/ui/README.md): about this repository.
        if any(f"{folder}/{marker}" in tree.files for marker in _PROJECT_MARKERS):
            return False
    return True


def _variants(m: Mention) -> list[str]:
    """Spellings of a name that count as the same in the code (``dry-run``, ``dry_run``,
    ``dryRun``)."""
    name = m.lookup
    out = [name]
    if m.kind in {"flag", "subcommand", "script", "make"}:
        parts = re.split(r"[-_]", name)
        out += ["_".join(parts), "-".join(parts), parts[0] + "".join(p.title() for p in parts[1:])]
    if m.kind == "identifier" and re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+){2,}", name):
        # Metric-style names are assembled: namespace + subsystem + name, and client libraries
        # add _total, _count, _sum, _bucket. Any tail of two or more parts counts.
        bare = re.sub(r"_(total|count|sum|bucket|created|info|seconds_total)$", "", name)
        parts = bare.split("_")
        out += ["_".join(parts[i:]) for i in range(len(parts) - 1)]
    return list(dict.fromkeys(v for v in out if v))


def _path_options(m: Mention, tree: Tree) -> list[str]:
    """Where a path in a doc may point: from the repository root, from the doc's folder, and
    from the root of the sub-project the doc is in."""
    path = m.lookup.strip("/")
    doc_dir = posixpath.dirname(m.statement.doc_file)
    options = [path]
    if doc_dir:
        options.append(posixpath.normpath(posixpath.join(doc_dir, path)))
        parts = doc_dir.split("/")
        for i in range(len(parts), 0, -1):
            base = "/".join(parts[:i])
            if any(f"{base}/{marker}" in tree.files for marker in _PROJECT_MARKERS):
                options.append(f"{base}/{path}")
                break
    return [o for o in dict.fromkeys(options) if not o.startswith("..")]


_PROJECT_MARKERS = ("go.mod", "package.json", "pyproject.toml", "Cargo.toml", "setup.py", "pom.xml")


def _path_exists(options: list[str], tree: Tree) -> bool:
    for option in options:
        if option in tree.files or option in tree.dirs:
            return True
    tail = "/" + options[0]
    return any(f.endswith(tail) for f in tree.files) or any(d.endswith(tail) for d in tree.dirs)


def _definition_patterns(m: Mention) -> list[re.Pattern[str]]:
    name = re.escape(m.lookup)
    snake = re.escape(re.sub(r"[-]", "_", m.lookup))
    flags = re.IGNORECASE
    if m.kind == "identifier":
        return [
            # declarations: def, class, func (and Go methods), type, const, ...
            re.compile(rf"\b(?:{_DEF_KEYWORDS})\s+(?:\([^)]*\)\s*)?\*?{name}\b", flags),
            re.compile(rf"^\s*{name}\s+[\*\[\]\w.]+\s*`", flags),  # Go struct field with a tag
            re.compile(
                rf"^\s*[A-Z]\w*\s+[\*\[\]\w.]+\s*`[^`]*\b(?:json|yaml):\"{name}[,\"]", flags
            ),
            re.compile(rf"(?:json|yaml|toml|xml|protobuf|mapstructure):\"{name}[,\"]", flags),
            re.compile(rf"#define\s+{name}\b", flags),
            re.compile(rf"^{name}\s*(?::[^=]+)?=(?!=)", flags),  # module-level constant
            re.compile(rf"^\s+{name}\s*:\s*[\w\[\]|., ]+=", flags),  # annotated class field
            re.compile(rf"^\s*(?:export\s+)?(?:const|let|var)\s+{name}\b", flags),
            re.compile(rf"\battr_\w+\s.*:{name}\b", flags),
            re.compile(rf"\bName:\s*\"{name}\"", flags),  # Prometheus metrics, cobra commands
            # C, C++, Java, C#: "static int name(", "CURL_EXTERN void *name(" (not calls)
            re.compile(
                r"^\s*(?!(?:return|else|case|throw|new|await|yield|delete|goto|sizeof|if|while|"
                r"for|switch|do)\b)(?:[A-Za-z_][\w:<>,\[\]]*[\s*&]+)+\**" + name + r"\s*\(",
                flags,
            ),
            re.compile(rf"\{{\{{-?\s*define\s+\"{name}\"", flags),  # Go templates
        ]
    if m.kind == "flag":
        return [
            re.compile(rf"[\"'`](?:--?)?{name}(?:[=\"'`])", flags),
            re.compile(rf"\blong\s*=\s*[\"']{name}[\"']", flags),
            re.compile(rf"\b{snake}\b.*\b(?:Option|option|arg|Arg|flag|Flag|argument)\b", flags),
        ]
    if m.kind == "subcommand":
        return [
            re.compile(rf"[\"'`]{name}[\"'`]", flags),
            re.compile(rf"\b(?:def|func|fn|function)\s+{snake}\b", flags),
            re.compile(rf"\bUse:\s*[\"']{name}\b", flags),
        ]
    if m.kind == "env":
        return [
            re.compile(rf"[\"'`]{name}[\"'`]", flags),
            re.compile(rf"\$\{{?{name}\b", flags),
            re.compile(rf"^\s*(?:export\s+)?{name}\s*[?:+]?=", flags),
            re.compile(rf"\bENV\s+{name}\b", flags),
        ]
    return []


def _defined(m: Mention, before: list[tuple[str, int, str]]) -> bool:
    """Whether the lines that had a name just before its removal define it (vs use it)."""
    if m.kind == "make":
        return any(
            _MAKEFILE_RE.search(path)
            and re.match(rf"^\s*(?:\.PHONY\s*:.*\b)?{re.escape(m.lookup)}\b\s*:?", text)
            for path, _, text in before
        )
    if m.kind == "script":
        return any(
            path.endswith("package.json")
            and re.search(rf"[\"']{re.escape(m.lookup)}[\"']\s*:", text)
            for path, _, text in before
        )
    return _env_read(m, before) or _owned(m, before)


def _literal_flag(m: Mention, before: list[tuple[str, int, str]]) -> bool:
    """Whether the project's source spelled the flag out (``"resource-name"``,
    ``long = "resource-name"``) rather than deriving it from a variable's name."""
    literal = _definition_patterns(m)[:2]
    return any(
        not _is_test_path(path) and any(p.search(text) for p in literal) for path, _, text in before
    )


# Declarations a command-line parser turns into a flag named after them: a clap, structopt,
# argh or bpaf struct field (``#[arg(long)] no_sources: bool``), a typer parameter, a kong
# struct field (``NoSources bool `help:"..."` ``).
_RUST_FLAG_ATTR_RE = re.compile(r"#\[(?:arg|clap|structopt|argh|bpaf|option)\s*\(")
_RUST_FIELD_END_RE = re.compile(r"[,{};]\s*(?://.*)?$")
_KONG_TAG_RE = re.compile(r"`[^`]*\b(?:help|short|default|env|enum|placeholder|negatable):\"")


def _derived_flag(m: Mention, history: History) -> bool:
    """Whether today's code still declares a flag spelled ``m`` by deriving it from a name
    (so the flag exists although its spelling appears nowhere)."""
    variants = [v for v in _variants(m) if v != m.lookup]
    for path, _, text, before in history.lines_now(variants):
        if _is_test_path(path):
            continue
        for v in variants:
            name = re.escape(v)
            if path.endswith(".rs"):
                field_re = rf"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:r#)?{name}\s*:"
                if re.match(field_re, text) and _rust_long_flag(before):
                    return True
            elif path.endswith(".py"):
                param = rf"^\s*{name}\s*:"
                if re.match(param, text) and re.search(r"typer|Option\(|Argument\(", text):
                    return True
            elif path.endswith(".go"):
                kong = rf"^\s*{name}\s+[\w\[\]*.]+\s+`"
                tagged = _KONG_TAG_RE.search(text) and "name:" not in text
                if re.match(kong, text, re.IGNORECASE) and tagged:
                    return True
    return False


def _rust_long_flag(before: list[str]) -> bool:
    """Whether the attributes right above a struct field make it a long flag named after the
    field: ``#[arg(long)]`` or ``#[arg(\n    long,\n    env = ...\n)]``, not ``long = "x"``."""
    attributes: list[str] = []
    for line in reversed(before):
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        if not attributes and _RUST_FIELD_END_RE.search(stripped) and not stripped.endswith(")]"):
            break  # the previous field: this one has no attributes
        attributes.append(stripped)
        if stripped.startswith("#["):
            if _RUST_FLAG_ATTR_RE.match(stripped):
                text = " ".join(reversed(attributes))
                return bool(re.search(r"\blong\b(?!\s*=)", text))
            attributes = []  # another attribute (#[serde], #[doc]): keep looking above it
            continue
    return False


def _owned(m: Mention, before: list[tuple[str, int, str]]) -> bool:
    patterns = _definition_patterns(m)
    if m.kind == "env":
        # An UPPER_CASE name is also a constant or a setting: "MAX_FORM_PARTS = 1000",
        # "#define CURL_MAX_WRITE_SIZE", or a key of a defaults table ("MAX_FORM_PARTS": 1000).
        name = re.escape(m.lookup)
        patterns = [
            *_definition_patterns(Mention(m.statement, "identifier", m.shown, m.lookup)),
            re.compile(rf"^\s*[\"']{name}[\"']\s*[:=]"),
        ]
    for path, _, text in before:
        if _is_test_path(path):
            continue  # tests use names; they don't define the project's API
        if any(p.search(text) for p in patterns) or _schema_key(m, path, text):
            return True
    return False


def _env_read(m: Mention, before: list[tuple[str, int, str]]) -> bool:
    """Whether the code read ``m`` from the environment (or a build file set it)."""
    if m.kind != "env":
        return False
    patterns = _definition_patterns(m)
    return any(
        not _is_test_path(path)
        and any(p.search(text) for p in patterns)
        and (
            _ENV_READ_RE.search(text)
            or re.search(r"\$\{?|^\s*(export\s+)?\w+\s*[?:+]?=|ENV\s", text)
        )
        for path, _, text in before
    )


_TEST_PATH_RE = re.compile(
    r"(^|/)(tests?|testing|testdata|test-data|e2e|integration|fixtures?|spec|__tests__|mocks?)/|"
    r"(_test\.go|_test\.py|\.test\.[jt]sx?|\.spec\.[jt]sx?|_spec\.rb|Test\.java)$|(^|/)test_[^/]+\.py$"
)
_SCHEMA_PATH_RE = re.compile(r"(^|/)(crds?|schemas?|openapi|api|apis)(/|\.)|\.schema\.json$", re.I)


_EXAMPLE_PATH_RE = re.compile(
    r"(^|/)(examples?|samples?|demos?|tutorials?|docs?|docs_src|site|website)/", re.IGNORECASE
)


def _in_source(path: str) -> bool:
    """The project's own source, not its tests, examples or documentation site."""
    return not _is_test_path(path) and not _EXAMPLE_PATH_RE.search(path)


def _is_test_path(path: str) -> bool:
    return bool(_TEST_PATH_RE.search(path))


def _schema_key(m: Mention, path: str, text: str) -> bool:
    """A field declared in a schema (a CRD, an OpenAPI or JSON schema): ``  name:`` there."""
    if m.kind != "identifier" or not _SCHEMA_PATH_RE.search(path):
        return False
    if not path.endswith((".yaml", ".yml", ".json")):
        return False
    return bool(re.match(rf"^\s*[\"']?{re.escape(m.lookup)}[\"']?\s*:", text, re.IGNORECASE))


def _suggestion(m: Mention, renamed: str | None) -> str | None:
    if not renamed:
        return None
    if m.kind == "flag":
        return (
            "--" + renamed.lstrip("-").replace("_", "-")
            if "_" in renamed or "-" in renamed
            else f"--{renamed}"
        )
    if m.kind == "identifier" and m.shown != m.lookup:
        prefix = m.shown.removesuffix("()")[: -len(m.lookup)]
        return prefix + renamed + ("()" if m.shown.endswith("()") else "")
    return renamed


def _confidence(
    m: Mention, defined: bool, role: DocRole, project: Project, env_only: bool = False
) -> Confidence:
    if m.kind == "path":
        level: Confidence = "high"
    elif not defined:
        level = "low"  # the project only used it: likely someone else's name
    else:
        level = "high"
    if m.kind == "flag" and not m.attributed and level == "high":
        level = "medium"
    if env_only and level == "high" and m.lookup.split("_", 1)[0] not in project.prefixes:
        # Read from the environment, without the project's prefix: perhaps a variable of a tool
        # the docs describe rather than the project's own.
        level = "medium"
    if role != DocRole.CURRENT and level == "high":
        level = "medium"
    return level


def _shown_lines(m: Mention, before: list[tuple[str, int, str]]) -> list[tuple[str, int, str]]:
    """Up to three lines to show as "where it was", definitions first."""
    if m.kind in {"path"}:
        return []
    patterns = _definition_patterns(m)
    ranked = sorted(before, key=lambda b: not any(p.search(b[2]) for p in patterns))
    return [(path, line, text.strip()[:200]) for path, line, text in ranked[:3]]
