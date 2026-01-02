"""Generate command for documentation generation."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Optional

import typer

from dbt_autodoc.utils.logging import console, error_console

app = typer.Typer(
    help="Generate documentation for dbt models.",
    invoke_without_command=True,
)


@app.callback(invoke_without_command=True)
def generate(
    ctx: typer.Context,
    config: Annotated[
        Optional[Path],
        typer.Option(
            "--config",
            "-c",
            help="Path to config file.",
        ),
    ] = None,
    select: Annotated[
        Optional[list[str]],
        typer.Option(
            "--select",
            "-s",
            help="Model selection patterns (like dbt --select).",
        ),
    ] = None,
    exclude: Annotated[
        Optional[list[str]],
        typer.Option(
            "--exclude",
            "-e",
            help="Models to exclude.",
        ),
    ] = None,
    full_refresh: Annotated[
        bool,
        typer.Option(
            "--full-refresh",
            help="Ignore cache and regenerate all documentation.",
        ),
    ] = False,
    profile_only: Annotated[
        bool,
        typer.Option(
            "--profile-only",
            help="Only profile data, skip LLM generation.",
        ),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help="Show what would be generated without writing.",
        ),
    ] = False,
    workers: Annotated[
        Optional[int],
        typer.Option(
            "--workers",
            "-w",
            help="Number of parallel workers.",
        ),
    ] = None,
    output_dir: Annotated[
        Optional[Path],
        typer.Option(
            "--output-dir",
            "-o",
            help="Override output directory.",
        ),
    ] = None,
    verbose: Annotated[
        int,
        typer.Option(
            "--verbose",
            "-v",
            count=True,
            help="Increase verbosity (can repeat: -vv, -vvv).",
        ),
    ] = 0,
    quiet: Annotated[
        bool,
        typer.Option(
            "--quiet",
            "-q",
            help="Suppress non-error output.",
        ),
    ] = False,
    log_file: Annotated[
        Optional[Path],
        typer.Option(
            "--log-file",
            help="Write logs to file.",
        ),
    ] = None,
) -> None:
    """
    Generate documentation for dbt models.

    This command profiles your dbt models by sampling data from the warehouse,
    then uses an LLM to generate rich documentation with column descriptions
    and test suggestions.

    [bold]Examples:[/bold]
        dbt-autodoc generate
        dbt-autodoc generate --select "staging.*"
        dbt-autodoc generate --full-refresh --workers 8
        dbt-autodoc generate --dry-run --select "marts.customers"

    [bold]Model Selection:[/bold]
        Use --select to filter models using patterns:
        - "staging.*" matches all models in staging
        - "customers" matches models containing "customers"
        - "tag:important" matches models with the "important" tag
    """
    if ctx.invoked_subcommand is not None:
        return

    import asyncio

    from dbt_autodoc.config import load_config
    from dbt_autodoc.config.loader import ConfigurationError
    from dbt_autodoc.utils.logging import setup_logging

    # Setup logging
    level = "WARNING" if quiet else ("DEBUG" if verbose >= 2 else "INFO")
    setup_logging(level=level, log_file=log_file, verbose=verbose)

    # Load configuration
    try:
        cfg = load_config(config)
    except ConfigurationError as e:
        error_console.print(f"[error]Error:[/error] {e}")
        raise typer.Exit(1)

    # Apply CLI overrides
    if workers:
        cfg.processing.parallel.max_workers = workers
    if output_dir:
        cfg.output.directory = output_dir
    if select:
        cfg.processing.select = list(select)
    if exclude:
        cfg.processing.exclude = list(exclude)
    if full_refresh:
        cfg.processing.incremental.enabled = False

    # Run generation
    try:
        asyncio.run(
            _run_generate(
                cfg,
                profile_only=profile_only,
                dry_run=dry_run,
                verbose=verbose,
            )
        )
    except KeyboardInterrupt:
        console.print("\n[warning]Generation cancelled by user.[/warning]")
        raise typer.Exit(130)
    except Exception as e:
        error_console.print(f"[error]Error:[/error] {e}")
        if verbose >= 2:
            import traceback

            error_console.print(traceback.format_exc())
        raise typer.Exit(1)


async def _run_generate(
    cfg,
    profile_only: bool = False,
    dry_run: bool = False,
    verbose: int = 0,
) -> None:
    """Run the documentation generation workflow."""
    from rich.panel import Panel

    from dbt_autodoc.utils.progress import spinner

    console.print(
        Panel(
            "[bold]dbt-autodoc[/bold] - Generating Documentation",
            expand=False,
        )
    )

    # Step 1: Parse dbt manifest
    console.print("\n[bold]Step 1:[/bold] Parsing dbt manifest...")
    with spinner("Loading manifest"):
        from dbt_autodoc.dbt.manifest import parse_manifest

        manifest = parse_manifest(cfg.dbt.project_dir / cfg.dbt.manifest_path)

    model_count = len(manifest.models)
    console.print(f"  Found [model]{model_count}[/model] models")

    # Step 2: Build DAG and determine processing order
    console.print("\n[bold]Step 2:[/bold] Building DAG...")
    with spinner("Building dependency graph"):
        from dbt_autodoc.dbt.dag import build_dag

        dag = build_dag(manifest)

    levels = dag.get_processing_levels()
    console.print(f"  Processing in [bold]{len(levels)}[/bold] levels")

    # Apply model selection
    selected_models = dag.select_models(
        include_patterns=cfg.processing.select,
        exclude_patterns=cfg.processing.exclude,
    )
    console.print(f"  Selected [model]{len(selected_models)}[/model] models for processing")

    if dry_run:
        console.print("\n[dim]Dry run - showing what would be generated:[/dim]")
        for level_idx, level in enumerate(levels):
            level_models = [m for m in level if m in selected_models]
            if level_models:
                console.print(f"\n  Level {level_idx + 1}:")
                for model in level_models:
                    console.print(f"    - {model}")
        console.print("\n[success]Dry run complete.[/success]")
        return

    # Step 3: Profile models
    console.print("\n[bold]Step 3:[/bold] Profiling models...")
    from dbt_autodoc.generator.engine import GenerationEngine

    engine = GenerationEngine(cfg)
    profiles = await engine.profile_models(selected_models, manifest)

    console.print(f"  Profiled [model]{len(profiles)}[/model] models")

    if profile_only:
        console.print("\n[success]Profiling complete (--profile-only).[/success]")
        return

    # Step 4: Generate documentation
    console.print("\n[bold]Step 4:[/bold] Generating documentation...")
    docs = await engine.generate_documentation(profiles, manifest, dag)

    console.print(f"  Generated documentation for [model]{len(docs)}[/model] models")

    # Step 5: Write schema files
    console.print("\n[bold]Step 5:[/bold] Writing schema files...")
    from dbt_autodoc.dbt.schema_writer import SchemaWriter

    writer = SchemaWriter(cfg)
    written_files = writer.write(docs, cfg.dbt.project_dir)

    console.print(f"  Wrote [bold]{len(written_files)}[/bold] schema files")
    for file_path in written_files[:5]:
        console.print(f"    - {file_path}")
    if len(written_files) > 5:
        console.print(f"    ... and {len(written_files) - 5} more")

    console.print("\n[success]Documentation generation complete![/success]")
