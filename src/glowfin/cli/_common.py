"""Helpers the commands share: local models, finding the repository a command is about,
links to code, and printing.

Commands call these through the module (``_common.ensure_models()``), so tests can replace them.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer
from rich.console import Console
from rich.markup import escape

from glowfin.cli._app import err

if TYPE_CHECKING:
    from glowfin.models import ModelSpec
    from glowfin.storage.metadata import MetadataStore, RepoRecord

REPO_HELP = (
    "The repository: its name, id (the first characters are enough), folder or URL. "
    "Default: the repository the current folder is in."
)


# --- local models ------------------------------------------------------------------------


def configured_models() -> list[ModelSpec]:
    """The models the current configuration uses: embedder, rerankers, NLI checker."""
    from glowfin.config import get_config
    from glowfin.models import configured_models as models_for

    return models_for(get_config())


def ensure_models() -> None:
    """Download any missing model once, up front, with a clear message instead of a surprise."""
    from glowfin.models import ModelNotAvailableError, download, is_cached

    missing = [spec for spec in configured_models() if not is_cached(spec)]
    if not missing:
        return
    err.print(
        "[bold]First run:[/bold] downloading the local models Glowfin needs (about 1 GB). This "
        "happens once; after that Glowfin works offline (apart from your LLM provider)."
    )
    for spec in missing:
        err.print(f"  • {spec.name} ({spec.role})")
        try:
            download(spec)
        except ModelNotAvailableError as exc:
            err.print(f"[red]{escape(str(exc))}[/red]")
            raise typer.Exit(1) from None


def preload_models() -> None:
    """Load the search models in the background while the rest of the command starts up.

    The NLI checker is left out on purpose: loading it now would compete with reranking for
    the CPU, and the engine loads it while the LLM writes the answer instead.
    """
    from glowfin.config import get_config
    from glowfin.models import preload

    config = get_config()
    rerankers = [config.retrieval.reranker, config.retrieval.precise_reranker]
    preload(config.index.embedding_model, [name for name in rerankers if name])


# --- finding the repository ----------------------------------------------------------------


class AmbiguousRepoError(LookupError):
    def __init__(self, target: str, matches: list[RepoRecord]) -> None:
        super().__init__(f"{target!r} matches {len(matches)} repositories.")
        self.matches = matches


_OWNER_REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$")


def is_url(text: str) -> bool:
    return "://" in text or bool(re.match(r"^[\w.-]+@[\w.-]+:", text))


def _web_key(url: str) -> str | None:
    """``https://github.com/psf/requests.git`` or ``git@github.com:psf/requests`` ->
    ``github.com/psf/requests``."""
    from glowfin.utils.links import web_url_from_remote

    web = web_url_from_remote(url)
    return web.split("://", 1)[1].lower() if web else None


def _repo_web_key(repo: RepoRecord) -> str | None:
    from glowfin.utils.links import forge_for

    forge = forge_for(str(Path(repo.source).resolve()))
    return forge.web_url.split("://", 1)[1].lower() if forge else None


def repo_at(repos: list[RepoRecord], path: Path) -> RepoRecord | None:
    """The indexed repository whose folder is ``path`` or contains it (the innermost one)."""
    best: tuple[int, str, RepoRecord] | None = None
    for repo in repos:
        try:
            source = Path(repo.source).resolve()
        except OSError:
            continue
        if path == source or source in path.parents:
            key = (len(source.parts), repo.updated_at, repo)
            if best is None or key[:2] > best[:2]:
                best = key
    return best[2] if best else None


def _one(target: str, matches: list[RepoRecord]) -> RepoRecord:
    if len(matches) == 1 or len({m.source for m in matches}) == 1:
        return max(matches, key=lambda r: r.updated_at)
    raise AmbiguousRepoError(target, matches)


def match_repo(repos: list[RepoRecord], target: str | None, cwd: Path) -> RepoRecord | None:
    """The indexed repository ``target`` names, in this order: exact id, folder (it, or a
    folder inside it), name, URL or ``owner/repo``, id prefix. Without a target, the
    repository the current folder is in."""
    if not target:
        return repo_at(repos, cwd.resolve())
    for repo in repos:
        if repo.id == target:
            return repo
    path = Path(target).expanduser()
    if path.exists() and (inside := repo_at(repos, path.resolve())):
        return inside
    named = [r for r in repos if r.name.lower() == target.lower()]
    if named:
        return _one(target, named)
    if is_url(target) or _OWNER_REPO_RE.match(target):
        wanted = _web_key(target) if is_url(target) else target.lower().removesuffix(".git")
        if wanted:
            hits = [
                r
                for r in repos
                if (key := _repo_web_key(r)) and (key == wanted or key.endswith("/" + wanted))
            ]
            if hits:
                return _one(target, hits)
    if len(target) >= 4:
        prefixed = [r for r in repos if r.id.startswith(target.lower())]
        if prefixed:
            return _one(target, prefixed)
    return None


def indexable(target: str | None, cwd: Path) -> str | None:
    """What could be indexed for a target that isn't indexed yet: a folder's git checkout (or
    the folder itself), or a clone URL. ``None`` when there is nothing sensible to offer."""
    from glowfin.storage.sources import git_root

    if not target:
        root = git_root(cwd.resolve())
        return str(root) if root else None
    path = Path(target).expanduser()
    if path.exists():
        folder = path.resolve() if path.is_dir() else path.resolve().parent
        return str(git_root(folder) or folder)
    if is_url(target):
        from glowfin.api.security import is_safe_clone_url

        return target if is_safe_clone_url(target) else None
    return None


def metadata_store() -> MetadataStore:
    from glowfin.config import get_config
    from glowfin.storage.metadata import MetadataStore

    return MetadataStore(get_config().data_dir)


def interactive() -> bool:
    return sys.stdin.isatty() and sys.stderr.isatty()


def resolve_repo(
    target: str | None,
    metadata: MetadataStore | None = None,
    *,
    index: Callable[[str], RepoRecord] | None = None,
) -> RepoRecord:
    """The repository a command is about (see :func:`match_repo`).

    When it isn't indexed yet and ``index`` is given, offers to index it first (only when
    someone is at the terminal to answer). Otherwise explains what to run, and exits.
    """
    metadata = metadata or metadata_store()
    repos = metadata.list_repos()
    cwd = Path.cwd()
    try:
        found = match_repo(repos, target, cwd)
    except AmbiguousRepoError as exc:
        err.print(f"[red]{escape(str(exc))}[/red] Name one by its id:")
        for repo in exc.matches:
            err.print(f"  {repo.id[:8]}  {escape(repo.name)}  {escape(display_path(repo.source))}")
        raise typer.Exit(2) from None
    if found is not None:
        return found
    candidate = indexable(target, cwd)
    if candidate is None:
        if target:
            err.print(f"[red]No indexed repository matches {escape(repr(target))}.[/red]")
        else:
            err.print(
                "[red]The current folder isn't in an indexed repository.[/red] Pass --repo, or "
                "run the command inside a repository."
            )
        err.print(
            "See them with: glowfin list" if repos else "Index one with: glowfin index <folder>"
        )
        raise typer.Exit(1)
    shown = candidate if is_url(candidate) else display_path(candidate)
    if (
        index is not None
        and interactive()
        and typer.confirm(f"{shown} isn't indexed yet. Index it now?", default=True, err=True)
    ):
        return index(candidate)
    err.print(f"[red]{escape(shown)} isn't indexed yet.[/red] Index it with:")
    err.print(f"  glowfin index {escape(shlex.quote(candidate))}")
    raise typer.Exit(1)


def complete_repo(incomplete: str) -> list[tuple[str, str]]:
    """Shell completion for repository arguments: indexed repository names."""
    try:
        repos = metadata_store().list_repos()
    except Exception:  # noqa: BLE001 - completion must never print a traceback into the shell
        return []
    prefix = incomplete.lower()
    return [
        (repo.name, display_path(repo.source))
        for repo in repos
        if repo.name.lower().startswith(prefix)
    ]


# --- printing -------------------------------------------------------------------------------


def display_path(path: str | Path) -> str:
    """``/home/me/code/app`` -> ``~/code/app``."""
    text = str(path)
    home = str(Path.home())
    return "~" + text[len(home) :] if text == home or text.startswith(home + "/") else text


def ago(timestamp: str | None) -> str:
    """``2026-10-05T14:00:00+00:00`` -> ``3 hours ago``."""
    if not timestamp:
        return "never"
    try:
        when = datetime.fromisoformat(timestamp)
    except ValueError:
        return timestamp
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    seconds = max(0, int((datetime.now(UTC) - when).total_seconds()))
    for size, unit in ((86_400 * 30, "month"), (86_400, "day"), (3_600, "hour"), (60, "minute")):
        if seconds >= size:
            count = seconds // size
            return f"{count} {unit}{'s' if count != 1 else ''} ago"
    return "just now"


def code_link(editor: str, root: str | Path, file: str, line: int = 1) -> str:
    """A link that opens ``file`` (relative to ``root``) at ``line``: in the configured editor,
    else as a file URL. Terminals that support hyperlinks make it clickable."""
    from glowfin.utils.links import editor_url

    path = Path(root) / file
    return editor_url(editor, path, line) or path.resolve().as_uri()


def emit_json(data: Any) -> None:
    sys.stdout.write(json.dumps(data, indent=2, default=str, ensure_ascii=False) + "\n")


def print_usage(data: dict[str, Any], out: Console) -> None:
    if data.get("cached_answer"):
        out.print("[dim]Answered from cache: no tokens used.[/dim]")
        return
    if not data.get("calls"):
        return
    cached = data.get("cached_tokens", 0)
    note = f" ({cached:,} from the provider's cache)" if cached else ""
    out.print(
        f"[dim]Tokens: {data['prompt_tokens']:,} in{note}, "
        f"{data['completion_tokens']:,} out, {data['calls']} call(s).[/dim]"
    )
