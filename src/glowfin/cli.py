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
from typing import TYPE_CHECKING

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
) -> None:
    """Index a repository on disk (again: only files that changed are re-processed)."""
    from rich.progress import BarColumn, Progress, TextColumn, TimeRemainingColumn

    from glowfin.api.engine import build_state
    from glowfin.storage.pipeline import IndexProgress

    _ensure_models()
    state = build_state()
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
    from glowfin.api.engine import answer_events, build_state
    from glowfin.generation.validator import CITATION_RE

    state = build_state()
    record = state.metadata.get_repo(repo)
    if record is None:
        console.print(f"[red]Repo {escape(repr(repo))} not found.[/red]")
        raise typer.Exit(1)

    async def run() -> bool:
        citations: list[dict[str, object]] = []
        answer: list[str] = []
        failed = False
        async for event in answer_events(state, record, query):
            kind, data = event["event"], json.loads(event["data"])
            if kind == "token":
                answer.append(data["text"])
            elif kind == "citation":
                citations.append(data)
            elif kind == "grounding":
                # Plain Text (not markup), so [path:start-end] citations aren't eaten as tags.
                text = Text("".join(answer))
                text.highlight_regex(CITATION_RE.pattern, style="cyan")
                console.print(text)
                console.print(f"\n[bold]Grounding:[/bold] {data['score']:.2f} ({data['verdict']})")
                if data.get("below_threshold"):
                    console.print(
                        "[yellow]Low grounding: check the cited code before relying on this "
                        "answer.[/yellow]"
                    )
            elif kind == "error":
                console.print(f"\n[red]{escape(data['message'])}[/red]")
                failed = True
        if citations:
            console.print("\n[bold]Citations:[/bold]")
            for c in citations:
                sym = f" ({c['symbol']})" if c.get("symbol") else ""
                console.print(escape(f"  • {c['file']}:{c['start']}-{c['end']}{sym}"))
        return not failed

    if not asyncio.run(run()):
        raise typer.Exit(1)


@app.command()
def drift(
    repo: str = typer.Option(..., "--repo", "-r", help="Repo id to check."),
    ci: bool = typer.Option(False, "--ci", help="Exit non-zero if drift is contradicted."),
) -> None:
    """Detect documentation drift for an indexed repository."""
    _ensure_models()
    _preload_models()
    from glowfin.api.engine import (
        IndexOutdatedError,
        LLMUnavailableError,
        build_state,
        run_drift,
    )

    state = build_state()
    record = state.metadata.get_repo(repo)
    if record is None:
        console.print(f"[red]Repo {escape(repr(repo))} not found.[/red]")
        raise typer.Exit(1)

    try:
        reporter = asyncio.run(run_drift(state, record))
    except (IndexOutdatedError, LLMUnavailableError) as exc:
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(1) from None
    console.print(reporter.to_markdown())
    if ci and reporter.has_contradictions():
        console.print("[red]Drift detected: documentation contradicts code.[/red]")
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
