"""Glowfin command-line interface.

Thin typer wrapper over the same engine the server uses: ``index`` runs the ingestion pipeline,
``ask`` runs the grounded answer flow and prints it with citations, ``drift`` prints the drift
report (and powers CI via ``--ci``), ``serve`` starts the FastAPI server, and ``models`` manages
the local model files.

Heavy modules (the engine, storage, model runtime, LLM SDKs) are imported inside the commands
that need them, so ``glowfin --help`` and typos answer instantly.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import click
import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from glowfin.utils.logger import configure_logging, get_logger

if TYPE_CHECKING:
    from glowfin.models import ModelSpec

logger = get_logger("cli")
# Rich's own "pretty exception" boxes still dump every internal frame (file paths,
# library source) straight at the user. We render our own clean summary in main()
# instead, so that machinery is turned off here.
app = typer.Typer(
    help="Glowfin: grounded code Q&A and doc-drift detection.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)
console = Console()
# Progress and messages for commands whose stdout may be a report (JSON, SARIF) read by tools.
_stderr = Console(stderr=True, soft_wrap=True)
models_app = typer.Typer(
    help="Download and inspect the local models Glowfin runs.", no_args_is_help=True
)
app.add_typer(models_app, name="models")


@app.callback()
def _main(
    verbose: bool = typer.Option(
        False, "--verbose", "-v", help="Show full tracebacks and debug logging."
    ),
) -> None:
    if verbose:
        configure_logging("DEBUG", force=True)


@app.command()
def index(
    path: str = typer.Argument(..., help="Path to the repository to index."),
    name: str = typer.Option(None, "--name", "-n", help="Display name for the repo."),
    full: bool = typer.Option(
        False, "--full", help="Rebuild everything instead of updating only changed files."
    ),
    ref: str = typer.Option(
        None, "--ref", help="Index this tag, branch or commit instead of the working tree."
    ),
) -> None:
    """Index a repository on disk (again: only files that changed are re-processed)."""
    from rich.progress import BarColumn, Progress, TextColumn, TimeRemainingColumn

    from glowfin.api.engine import build_state
    from glowfin.storage.pipeline import IndexProgress

    _ensure_models()
    state = build_state()
    if ref:
        from glowfin.storage.snapshots import SnapshotError, checkout_ref

        try:
            snapshot, sha = checkout_ref(path, ref, state.data_dir)
        except SnapshotError as exc:
            console.print(f"[red]{escape(str(exc))}[/red]")
            raise typer.Exit(1) from None
        console.print(f"Indexing {escape(ref)} ({sha[:10]}) from a snapshot of {escape(path)}")
        name = name or f"{Path(path).expanduser().resolve().name}@{ref}"
        path = str(snapshot)
    labels = {
        "scan": "Scanning files",
        "parse": "Reading code",
        "embed": "Embedding",
        "store": "Writing index",
        "done": "Done",
    }
    with Progress(
        TextColumn("[bold]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        TimeRemainingColumn(),
        console=console,
        transient=True,
    ) as bar:
        task = bar.add_task(labels["scan"], total=None)

        def on_progress(event: IndexProgress) -> None:
            bar.update(
                task,
                description=labels.get(event.stage, event.stage),
                completed=event.current,
                total=event.total or None,
            )

        result = state.pipeline.index(path, name=name, on_progress=on_progress, full=full)
    if result.full_rebuild:
        what = f"built from scratch, {result.embedded_chunks} chunks embedded"
    elif result.changed_files or result.removed_files:
        what = (
            f"{result.changed_files} changed and {result.removed_files} removed files updated, "
            f"{result.embedded_chunks} chunks embedded"
        )
    else:
        what = "already up to date"
    console.print(
        Panel.fit(
            f"[bold]{escape(result.name)}[/bold]  (id: {result.repo_id})\n"
            f"files: {result.num_files}   chunks: {result.num_chunks}   ({what})\n"
            f"languages: {', '.join(result.languages) or 'none'}",
            title="✓ Indexed",
            border_style="green",
        )
    )


@app.command()
def ask(
    query: str = typer.Argument(..., help="Question to ask about the repository."),
    repo: str = typer.Option(..., "--repo", "-r", help="Repo id to query."),
) -> None:
    """Ask a grounded question about an indexed repository."""
    _ensure_models()
    _preload_models()
    from glowfin.api.engine import build_state

    state = build_state()
    record = _repo_or_exit(state, repo)
    if not asyncio.run(_stream_answer(state, record, query)):
        raise typer.Exit(1)


@app.command()
def explain(
    location: str = typer.Argument(..., help="FILE:LINE, relative to the repository root."),
    repo: str = typer.Option(..., "--repo", "-r", help="Repo id to query."),
) -> None:
    """Explain the function, method or class at FILE:LINE, with its callers and callees."""
    path, _, line = location.rpartition(":")
    if not path or not line.isdigit():
        console.print("[red]Give the location as FILE:LINE, for example src/app/main.py:42.[/red]")
        raise typer.Exit(2)
    _ensure_models()
    _preload_models()
    from glowfin.api.engine import Focus, build_state, focus_chunks

    state = build_state()
    record = _repo_or_exit(state, repo)
    focus = Focus(path, int(line))
    name, _ = focus_chunks(state, record.id, focus)
    if name is None:
        console.print(
            f"[red]Nothing is defined at {escape(location)} in the index (re-index if the file "
            "changed).[/red]"
        )
        raise typer.Exit(1)
    query = f"Explain what `{name}` in {path} does, how it works and where it is used."
    if not asyncio.run(_stream_answer(state, record, query, focus=focus)):
        raise typer.Exit(1)


# The tour `glowfin guide` writes: a heading and the question each section answers.
GUIDE_SECTIONS = (
    ("What it does", "What does this project do, and how is the code organised?"),
    ("Where it starts", "What is the main entry point, and what happens when it runs?"),
    ("Running it", "How do I install, run and test this project?"),
    ("Configuration", "How is configuration read, and what are the most important settings?"),
    ("Key parts", "What are the key modules, and how do they work together?"),
)


@app.command()
def guide(
    repo: str = typer.Option(..., "--repo", "-r", help="Repo id to describe."),
    out: Path = typer.Option(
        None, "--out", "-o", help="Write the guide to this Markdown file (default: print it)."
    ),
) -> None:
    """Write a verified tour of a repository: what it does, where it starts, how to run it.

    Each section is a grounded answer; every sentence cites the code that supports it, and
    sentences that can't be verified are left out. Costs one LLM call per section.
    """
    _ensure_models()
    _preload_models()
    from datetime import UTC, datetime

    from glowfin.api.engine import answer_events, build_state

    state = build_state()
    record = _repo_or_exit(state, repo)

    async def section(question: str) -> str:
        text: list[str] = []
        async for event in answer_events(state, record, question):
            if event["event"] == "token":
                text.append(json.loads(event["data"])["text"])
        return "".join(text).strip()

    version = f" at commit {record.head_sha[:10]}" if record.head_sha else ""
    parts = [
        f"# {record.name}: a guide",
        "",
        f"_Written by Glowfin from the code{version} on {datetime.now(UTC).date()}. Every "
        "sentence cites the lines it is based on, and was checked against them._",
    ]
    with console.status("Writing the guide ...") as spinner:
        for heading, question in GUIDE_SECTIONS:
            spinner.update(f"{heading} ...")
            body = asyncio.run(section(question))
            parts += ["", f"## {heading}", "", body or "_Not found in this codebase._"]
    markdown = "\n".join(parts) + "\n"
    if out is None:
        console.print(Text(markdown))
    else:
        out.write_text(markdown, encoding="utf-8")
        console.print(f"Wrote {escape(str(out))}")


def _repo_or_exit(state: Any, repo: str) -> Any:
    record = state.metadata.get_repo(repo)
    if record is None:
        console.print(f"[red]Repo {escape(repr(repo))} not found.[/red]")
        raise typer.Exit(1)
    return record


async def _stream_answer(state: Any, record: Any, query: str, focus: Any = None) -> bool:
    """Print an answer as it streams in: progress, verified sentences, checks, citations, cost."""
    from glowfin.api.engine import answer_events
    from glowfin.generation.validator import CITATION_RE

    citations: list[dict[str, object]] = []
    failed = False
    with console.status("Searching the code ...") as spinner:
        async for event in answer_events(state, record, query, focus=focus):
            kind, data = event["event"], json.loads(event["data"])
            if kind == "status":
                spinner.update(f"{data['message']} ...")
            elif kind == "token":
                # Plain Text (not markup), so [path:start-end] citations aren't eaten as tags.
                text = Text(data["text"].strip())
                text.highlight_regex(CITATION_RE.pattern, style="cyan")
                console.print(text)
            elif kind == "citation":
                citations.append(data)
            elif kind == "notice":
                console.print(f"[yellow]{escape(data['message'])}[/yellow]")
            elif kind == "grounding":
                _print_grounding(data)
            elif kind == "usage":
                _print_usage(data)
            elif kind == "error":
                console.print(f"\n[red]{escape(data['message'])}[/red]")
                failed = True
    if citations:
        console.print("\n[bold]Citations:[/bold]")
        for c in citations:
            sym = f" ({c['symbol']})" if c.get("symbol") else ""
            end = f"-{c['end']}" if c["end"] != c["start"] else ""
            console.print(escape(f"  • {c['file']}:{c['start']}{end}{sym}"))
    return not failed


def _print_grounding(data: dict[str, Any]) -> None:
    console.print(f"\n[bold]Grounding:[/bold] {data['score']:.2f} ({data['verdict']})")
    weak = [s for s in data.get("sentences", []) if s["label"] != "verified"]
    if weak:
        console.print(
            f"[yellow]{len(weak)} sentence(s) only weakly supported by the code they cite:[/yellow]"
        )
        for sentence in weak:
            console.print(Text(f"  • {sentence['text']}", style="yellow"))
    elif data.get("below_threshold"):
        console.print(
            "[yellow]Low grounding: check the cited code before relying on this answer.[/yellow]"
        )


def _print_usage(data: dict[str, Any], out: Console | None = None) -> None:
    out = out or console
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


@app.command()
def usage() -> None:
    """Show today's LLM token use per model (and the daily budget, if one is set)."""
    from glowfin.config import get_config
    from glowfin.storage.metadata import MetadataStore

    config = get_config()
    rows = MetadataStore(config.data_dir).usage_by_model()
    if not rows:
        console.print("No LLM tokens used today.")
        return
    table = Table(show_edge=False, header_style="bold")
    table.add_column("Model")
    for column in ("Calls", "In", "Cached", "Out", "Counted"):
        table.add_column(column, justify="right")
    shares: list[str] = []
    for row in rows:
        counted = row["prompt_tokens"] + row["completion_tokens"] - row["cached_tokens"]
        table.add_row(
            row["model"],
            f"{row['calls']:,}",
            f"{row['prompt_tokens']:,}",
            f"{row['cached_tokens']:,}",
            f"{row['completion_tokens']:,}",
            f"{counted:,}",
        )
        limit = _FREE_TIER_DAILY.get((row["backend"], row["model"]))
        if limit:
            shares.append(
                f"{row['model']}: {counted / limit:.0%} of Groq's free {limit:,} tokens a day"
            )
    console.print(table)
    for line in shares:
        console.print(line)
    budget = config.generation.daily_token_budget
    if budget:
        used = sum(r["prompt_tokens"] + r["completion_tokens"] - r["cached_tokens"] for r in rows)
        console.print(f"Daily budget: {used:,} of {budget:,} tokens used.")
    console.print(
        "[dim]Counted = in + out - cached: what providers like Groq count against limits.[/dim]"
    )


# Free-tier daily token limits for the default models (Groq documents them per model).
_FREE_TIER_DAILY = {
    ("groq", "openai/gpt-oss-120b"): 200_000,
    ("groq", "openai/gpt-oss-20b"): 200_000,
}


@app.command()
def drift(
    path: str = typer.Argument(".", help="Repository to check (indexed first if needed)."),
    repo: str = typer.Option(None, "--repo", "-r", help="Check an indexed repository by id."),
    ci: bool = typer.Option(
        False, "--ci", help="Exit with code 1 if any documentation is stale or contradicted."
    ),
    no_llm: bool = typer.Option(
        False,
        "--no-llm",
        help="Only the checks that need no LLM, models or index (names, commands, flags, "
        "environment variables, files and documented values).",
    ),
    fmt: str = typer.Option(
        "markdown", "--format", "-f", help="markdown, json, sarif or github (annotations)."
    ),
    out: list[Path] = typer.Option(
        None,
        "--out",
        "-o",
        help="Write the report to this file (repeat for several). The format comes from the "
        "extension (.md, .json, .sarif), else from --format.",
    ),
    baseline: Path = typer.Option(
        None, "--baseline", help="A previous JSON report: findings already in it are not reported."
    ),
    changed_since: str = typer.Option(
        None,
        "--changed-since",
        help="Only report drift in docs changed, or caused by code changed, since this git ref.",
    ),
) -> None:
    """Find documentation that no longer matches the code."""
    if fmt not in {"markdown", "json", "sarif", "github"}:
        _stderr.print("[red]--format must be markdown, json, sarif or github.[/red]")
        raise typer.Exit(2)
    reporter, root = asyncio.run(_drift_report(path, repo, no_llm))
    if reporter.notice:
        _stderr.print(f"[yellow]{escape(reporter.notice)}[/yellow]")
    if changed_since:
        from glowfin.drift.changes import ChangeError, changes_since

        try:
            change = changes_since(root, changed_since)
        except ChangeError as exc:
            _stderr.print(f"[red]{escape(str(exc))}[/red]")
            raise typer.Exit(1) from None
        known = {f.fingerprint for f in reporter.findings if not change.caused(f)}
        reporter = reporter.without(known)
    if baseline:
        try:
            data = json.loads(baseline.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            _stderr.print(f"[red]Can't read the baseline {escape(str(baseline))}: {exc}[/red]")
            raise typer.Exit(1) from None
        reporter = reporter.without({str(f.get("fingerprint")) for f in data.get("findings", [])})
    _write_drift(reporter, fmt, out or [])
    if (ci or _ci_mode()) and reporter.problems:
        _stderr.print("[red]Documentation drift found.[/red]")
        raise typer.Exit(1)


def _ci_mode() -> bool:
    from glowfin.config import get_config

    return get_config().drift.ci_mode


async def _drift_report(path: str, repo: str | None, no_llm: bool) -> tuple[Any, Path]:
    from glowfin.api.engine import IndexOutdatedError, LLMUnavailableError
    from glowfin.drift.reporter import DriftReporter

    if no_llm and repo is None:
        from glowfin.config import get_config
        from glowfin.drift.runner import OfflineState, detect_drift
        from glowfin.storage.metadata import RepoRecord

        root = Path(path).expanduser().resolve()
        if not root.is_dir():
            _stderr.print(f"[red]Not a directory: {escape(str(root))}[/red]")
            raise typer.Exit(1)
        record = RepoRecord(id="offline", name=root.name, source=str(root))
        with _stderr.status("Checking the docs ..."):
            run = await detect_drift(OfflineState(get_config(), root), record, llm=None)
        return DriftReporter(run.findings, repo_name=root.name), root

    _ensure_models()
    _preload_models()
    from glowfin.api.engine import build_state, run_drift

    state = build_state()
    if repo is not None:
        record = _repo_or_exit(state, repo)
    else:
        with _stderr.status(f"Indexing {escape(path)} ..."):
            indexed = state.pipeline.index(path)
        found = state.metadata.get_repo(indexed.repo_id)
        assert found is not None
        record = found
    with _stderr.status("Checking the docs ...") as spinner:

        def progress(stage: str, current: int, total: int) -> None:
            from glowfin.api.engine import _DRIFT_STAGES

            spinner.update(f"{_DRIFT_STAGES.get(stage, stage)} ...")

        try:
            reporter = await run_drift(state, record, use_llm=not no_llm, progress=progress)
        except (IndexOutdatedError, LLMUnavailableError) as exc:
            _stderr.print(f"[red]{escape(str(exc))}[/red]")
            raise typer.Exit(1) from None
    if reporter.usage and reporter.usage.get("calls"):
        _print_usage(reporter.usage, _stderr)
    return reporter, Path(record.source)


_REPORT_SUFFIXES = {".json": "json", ".sarif": "sarif", ".md": "markdown", ".markdown": "markdown"}


def _render_drift(reporter: Any, fmt: str) -> str:
    from glowfin import __version__

    if fmt == "json":
        return json.dumps(reporter.to_json(), indent=2) + "\n"
    if fmt == "sarif":
        return json.dumps(reporter.to_sarif(__version__), indent=2) + "\n"
    if fmt == "github":
        return str(reporter.to_github())
    return str(reporter.to_markdown())


def _write_drift(reporter: Any, fmt: str, outs: list[Path]) -> None:
    """Write the report to each file (format from its extension), and to stdout when no file
    was given; GitHub annotations always go to stdout, where the runner reads them."""
    for path in outs:
        path.write_text(
            _render_drift(reporter, _REPORT_SUFFIXES.get(path.suffix.lower(), fmt)),
            encoding="utf-8",
        )
        _stderr.print(f"Wrote {escape(str(path))} ({len(reporter.problems)} problem(s))")
    if outs and fmt != "github":
        return
    text = _render_drift(reporter, fmt)
    if fmt == "markdown":
        console.print(Text(text))
    else:
        sys.stdout.write(text)


@app.command()
def check(
    statement: str = typer.Argument(..., help="A statement about the code to verify."),
    repo: str = typer.Option(..., "--repo", "-r", help="Repo id to check against."),
) -> None:
    """Fact-check a statement (from docs, a chat answer, a pull request) against the code."""
    _ensure_models()
    _preload_models()
    from glowfin.api.engine import LLMUnavailableError, build_state, check_statement

    state = build_state()
    record = _repo_or_exit(state, repo)
    with console.status("Checking against the code ..."):
        try:
            finding = asyncio.run(check_statement(state, record, statement))
        except LLMUnavailableError as exc:
            console.print(f"[red]{escape(str(exc))}[/red]")
            raise typer.Exit(1) from None
    verdict = {
        "supported": "[green]Supported by the code[/green]",
        "contradicted": "[red]Contradicted by the code[/red]",
        "stale": "[red]Names something that doesn't exist in the code[/red]",
        "not_found": "[yellow]The code doesn't settle it[/yellow]",
    }[finding.status]
    console.print(verdict)
    if finding.reason:
        console.print(Text(finding.reason))
    if finding.code_file:
        end = f"-{finding.code_end}" if finding.code_end != finding.code_start else ""
        console.print(escape(f"  {finding.code_file}:{finding.code_start}{end}"))
        if finding.code_excerpt:
            console.print(Text(finding.code_excerpt, style="dim"))
    if finding.status in {"contradicted", "stale"}:
        raise typer.Exit(1)


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Host to bind."),
    port: int = typer.Option(8000, "--port", "-p", help="Port to bind."),
) -> None:
    """Start the Glowfin API + UI server."""
    import uvicorn

    from glowfin.api.security import is_loopback
    from glowfin.config import get_config
    from glowfin.server import create_app

    config = get_config()
    if not is_loopback(host) and config.api_token is None:
        console.print(
            f"[yellow]Glowfin is listening on {escape(host)} without an API token, so anyone who "
            "can reach this port can use it. Set GLOWFIN_API_TOKEN to require one, or publish the "
            "port on 127.0.0.1 only (the bundled docker-compose.yml does).[/yellow]"
        )
    _ensure_models()
    _preload_models()  # so the first question doesn't wait for model loading
    uvicorn.run(create_app(config, bind_host=host), host=host, port=port)


def _configured_models() -> list[ModelSpec]:
    """The models the current configuration uses: embedder, rerankers, NLI checker."""
    from glowfin.config import get_config
    from glowfin.models import NLI, resolve

    config = get_config()
    rerankers = [config.retrieval.reranker, config.retrieval.precise_reranker]
    return [
        resolve(config.index.embedding_model, "embedder"),
        *(resolve(name, "cross-encoder") for name in rerankers if name),
        NLI,
    ]


def _ensure_models() -> None:
    """Download any missing model once, up front, with a clear message instead of a surprise."""
    from glowfin.models import ModelNotAvailableError, download, is_cached

    missing = [spec for spec in _configured_models() if not is_cached(spec)]
    if not missing:
        return
    console.print(
        "[bold]First run:[/bold] downloading the local models Glowfin needs. This happens once; "
        "after that Glowfin works offline (apart from your LLM provider)."
    )
    for spec in missing:
        console.print(f"  • {spec.name} ({spec.role})")
        try:
            download(spec)
        except ModelNotAvailableError as exc:
            console.print(f"[red]{escape(str(exc))}[/red]")
            raise typer.Exit(1) from None


def _preload_models() -> None:
    """Load the search models in the background while the rest of the command starts up.

    The NLI checker is left out on purpose: loading it now would compete with reranking for
    the CPU, and the engine loads it while the LLM writes the answer instead.
    """
    from glowfin.config import get_config
    from glowfin.models import preload

    config = get_config()
    rerankers = [config.retrieval.reranker, config.retrieval.precise_reranker]
    preload(config.index.embedding_model, [name for name in rerankers if name])


@models_app.command("pull")
def models_pull() -> None:
    """Download the models now (for example before going offline, or in a CI cache step)."""
    from glowfin.models import is_cached

    _ensure_models()
    for spec in _configured_models():
        state = "[green]ready[/green]" if is_cached(spec) else "[red]missing[/red]"
        console.print(f"{spec.name}: {state}")


@models_app.command("list")
def models_list() -> None:
    """Show the models Glowfin uses, their pinned revisions, and whether they are downloaded."""
    from glowfin.models.store import cached_files

    table = Table(show_edge=False, header_style="bold")
    for column in ("Role", "Model", "Revision", "Status", "On disk"):
        table.add_column(column)
    for spec in _configured_models():
        files = cached_files(spec)
        ready = all(name in files for name in spec.required_files)
        size = sum(path.stat().st_size for path in files.values()) / 1e6
        table.add_row(
            spec.role,
            spec.name,
            spec.revision[:10],
            "[green]downloaded[/green]" if ready else "[yellow]not downloaded[/yellow]",
            f"{size:,.0f} MB" if ready else "-",
        )
    console.print(table)


def main() -> None:
    """Entry point: run the Typer app, turning unexpected crashes into a clean message.

    Typer/Click already exit cleanly for expected control flow (``typer.Exit``,
    ``--help``, argument errors, Ctrl-C). Anything else reaching here is a bug or an
    environment problem the user can't do anything about by reading a stack trace,
    so it's logged (visible with ``--verbose`` or ``GLOWFIN_LOG_LEVEL=DEBUG``) and
    summarized instead of dumped raw.
    """
    try:
        app()
    except (typer.Exit, click.exceptions.ClickException, click.exceptions.Abort):
        raise
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted.[/yellow]")
        sys.exit(130)
    except Exception as exc:  # noqa: BLE001 - last-resort boundary between us and the user
        logger.debug("Unhandled error in %s", sys.argv, exc_info=True)
        console.print(
            Panel.fit(
                f"{exc}",
                title=f"[bold red]✗ {type(exc).__name__}[/bold red]",
                border_style="red",
                subtitle="run with --verbose for the full traceback",
            )
        )
        sys.exit(1)


def legacy_main() -> None:
    """Entry point for the pre-rename ``repolens`` command: the same CLI, plus a notice."""
    Console(stderr=True).print(
        "[yellow]RepoLens is now called Glowfin. `repolens` still works for now, but it will be "
        "removed in a future release: use `glowfin` instead.[/yellow]"
    )
    main()


if __name__ == "__main__":
    main()
