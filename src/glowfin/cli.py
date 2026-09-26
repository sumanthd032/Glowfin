"""Glowfin command-line interface.

Thin typer wrapper over the same engine the server uses: ``index`` runs the ingestion pipeline,
``ask`` runs the grounded answer flow and prints it with citations, ``drift`` prints the drift
report (and powers CI via ``--ci``), and ``serve`` starts the FastAPI server.
"""

from __future__ import annotations

import asyncio
import json
import sys

import click
import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.text import Text

from glowfin.api.engine import LLMUnavailableError, answer_events, build_state, run_drift
from glowfin.generation.validator import CITATION_RE
from glowfin.utils.logger import configure_logging, get_logger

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
) -> None:
    """Index a repository on disk."""
    state = build_state()
    with console.status(f"Indexing {path} ..."):
        result = state.pipeline.index(path, name=name)
    console.print(
        Panel.fit(
            f"[bold]{result.name}[/bold]  (id: {result.repo_id})\n"
            f"files: {result.num_files}   chunks: {result.num_chunks}\n"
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
    state = build_state()
    record = state.metadata.get_repo(repo)
    if record is None:
        console.print(f"[red]Repo {escape(repr(repo))} not found.[/red]")
        raise typer.Exit(1)

    try:
        reporter = asyncio.run(run_drift(state, record))
    except LLMUnavailableError as exc:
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

    uvicorn.run("glowfin.server:create_app", host=host, port=port, factory=True)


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
