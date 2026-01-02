"""Main CLI application for dbt-autodoc."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.panel import Panel

from dbt_autodoc import __version__
from dbt_autodoc.cli.commands import generate, init, profile, validate
from dbt_autodoc.utils.logging import console, error_console, setup_logging

# Create the main Typer app
app = typer.Typer(
    name="dbt-autodoc",
    help="Auto-generate dbt documentation using LLMs and data profiling.",
    no_args_is_help=True,
    rich_markup_mode="rich",
    add_completion=True,
)

# Add command modules
app.add_typer(generate.app, name="generate")
app.add_typer(profile.app, name="profile")
app.add_typer(init.app, name="init")
app.add_typer(validate.app, name="validate")


def version_callback(value: bool) -> None:
    """Print version and exit."""
    if value:
        console.print(f"[bold]dbt-autodoc[/bold] version {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        Optional[bool],
        typer.Option(
            "--version",
            "-V",
            help="Show version and exit.",
            callback=version_callback,
            is_eager=True,
        ),
    ] = None,
) -> None:
    """
    [bold]dbt-autodoc[/bold] - Auto-generate dbt documentation using LLMs.

    Profile your dbt models by sampling data from the warehouse, then use
    an LLM (Azure OpenAI/OpenAI) to generate rich documentation with
    column descriptions and tests.

    [dim]Get started:[/dim]
        dbt-autodoc init          Create a configuration file
        dbt-autodoc validate      Validate configuration and connections
        dbt-autodoc generate      Generate documentation for your models

    [dim]For more information:[/dim]
        dbt-autodoc <command> --help
    """
    pass


# Cache subcommand group
cache_app = typer.Typer(
    name="cache",
    help="Manage the dbt-autodoc cache.",
    no_args_is_help=True,
)
app.add_typer(cache_app, name="cache")


@cache_app.command("clear")
def cache_clear(
    config: Annotated[
        Optional[Path],
        typer.Option("--config", "-c", help="Path to config file."),
    ] = None,
    profiles: Annotated[
        bool,
        typer.Option("--profiles", help="Clear profile cache only."),
    ] = False,
    embeddings: Annotated[
        bool,
        typer.Option("--embeddings", help="Clear embeddings cache only."),
    ] = False,
    all_caches: Annotated[
        bool,
        typer.Option("--all", help="Clear all caches."),
    ] = False,
) -> None:
    """Clear cached data (profiles, embeddings, etc.)."""
    from dbt_autodoc.config import load_config
    from dbt_autodoc.config.loader import ConfigurationError

    try:
        cfg = load_config(config)
    except ConfigurationError as e:
        error_console.print(f"[error]Error:[/error] {e}")
        raise typer.Exit(1)

    cache_dir = cfg.processing.incremental.cache_dir
    vector_dir = cfg.context.vector_store.persist_directory

    cleared = []

    if all_caches or profiles:
        if cache_dir.exists():
            import shutil

            shutil.rmtree(cache_dir)
            cleared.append("profiles")

    if all_caches or embeddings:
        if vector_dir.exists():
            import shutil

            shutil.rmtree(vector_dir)
            cleared.append("embeddings")

    if cleared:
        console.print(f"[success]Cleared cache:[/success] {', '.join(cleared)}")
    else:
        console.print("[warning]No caches cleared. Use --all, --profiles, or --embeddings.[/warning]")


@cache_app.command("show")
def cache_show(
    config: Annotated[
        Optional[Path],
        typer.Option("--config", "-c", help="Path to config file."),
    ] = None,
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Show detailed cache contents."),
    ] = False,
) -> None:
    """Show cache statistics."""
    from dbt_autodoc.config import load_config
    from dbt_autodoc.config.loader import ConfigurationError

    try:
        cfg = load_config(config)
    except ConfigurationError as e:
        error_console.print(f"[error]Error:[/error] {e}")
        raise typer.Exit(1)

    cache_dir = cfg.processing.incremental.cache_dir
    vector_dir = cfg.context.vector_store.persist_directory

    def get_dir_size(path: Path) -> tuple[int, int]:
        """Get total size and file count for a directory."""
        if not path.exists():
            return 0, 0
        total_size = 0
        file_count = 0
        for f in path.rglob("*"):
            if f.is_file():
                total_size += f.stat().st_size
                file_count += 1
        return total_size, file_count

    def format_size(size: int) -> str:
        """Format bytes to human-readable size."""
        for unit in ["B", "KB", "MB", "GB"]:
            if size < 1024:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"

    console.print(Panel("[bold]Cache Statistics[/bold]", expand=False))

    # Profile cache
    size, count = get_dir_size(cache_dir)
    status = "[green]exists[/green]" if cache_dir.exists() else "[dim]not created[/dim]"
    console.print(f"\n[bold]Profile Cache[/bold] ({status})")
    console.print(f"  Path: {cache_dir}")
    console.print(f"  Size: {format_size(size)}")
    console.print(f"  Files: {count}")

    # Vector store
    size, count = get_dir_size(vector_dir)
    status = "[green]exists[/green]" if vector_dir.exists() else "[dim]not created[/dim]"
    console.print(f"\n[bold]Vector Store[/bold] ({status})")
    console.print(f"  Path: {vector_dir}")
    console.print(f"  Size: {format_size(size)}")
    console.print(f"  Files: {count}")


if __name__ == "__main__":
    app()
