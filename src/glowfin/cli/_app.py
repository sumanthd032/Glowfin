"""The Typer application, its command groups, and the consoles commands print to."""

from __future__ import annotations

import os

import typer
from rich.console import Console

from glowfin.utils.logger import configure_logging

# Help panels: `glowfin --help` lists commands grouped by what they are for.
REPOS = "Repositories"
QUESTIONS = "Questions"
EXPLORE = "Exploring the code"
DOCS = "Documentation"
INTEGRATIONS = "Integrations"
SETUP = "Setup"

# Rich's own "pretty exception" boxes dump every internal frame (file paths, library source)
# at the user; main() renders a clean summary instead, so that machinery is off.
app = typer.Typer(
    help="Glowfin answers questions about a codebase with every sentence cited and checked "
    "against the lines it cites, and finds documentation that no longer matches the code.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    context_settings={"help_option_names": ["-h", "--help"]},
)
models_app = typer.Typer(
    help="Download and inspect the local models Glowfin runs.", no_args_is_help=True
)
config_app = typer.Typer(
    help="Show and change settings (the same ones as the web app's Settings page).",
    no_args_is_help=True,
)

console = Console()
# Progress and messages for commands whose stdout may be read by tools (JSON, SARIF reports).
err = Console(stderr=True, soft_wrap=True)


def _show_version(value: bool) -> None:
    if value:
        from glowfin import __version__

        console.print(f"glowfin {__version__}", highlight=False)
        raise typer.Exit()


@app.callback()
def _main(
    verbose: bool = typer.Option(
        False, "--verbose", "-v", help="Show full tracebacks and debug logging."
    ),
    version: bool = typer.Option(
        False,
        "--version",
        "-V",
        callback=_show_version,
        is_eager=True,
        help="Show the installed version and exit.",
    ),
) -> None:
    if verbose:
        configure_logging("DEBUG", force=True)
    elif not os.environ.get("GLOWFIN_LOG_LEVEL"):
        # Commands report what they did themselves; progress logs would repeat it.
        # (`glowfin serve` sets the configured level again for its request logs.)
        configure_logging("WARNING", force=True)
