"""Profile command for standalone data profiling."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Literal, Optional

import typer

from dbt_autodoc.utils.logging import console, error_console

app = typer.Typer(
    help="Profile dbt models without generating documentation.",
    invoke_without_command=True,
)


@app.callback(invoke_without_command=True)
def profile(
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
            help="Model selection patterns.",
        ),
    ] = None,
    output: Annotated[
        Optional[Path],
        typer.Option(
            "--output",
            "-o",
            help="Output file for profile results.",
        ),
    ] = None,
    format: Annotated[
        str,
        typer.Option(
            "--format",
            "-f",
            help="Output format: json, yaml, or table.",
        ),
    ] = "table",
    sample_size: Annotated[
        Optional[int],
        typer.Option(
            "--sample-size",
            help="Override sample size for profiling.",
        ),
    ] = None,
    verbose: Annotated[
        int,
        typer.Option(
            "--verbose",
            "-v",
            count=True,
            help="Increase verbosity.",
        ),
    ] = 0,
) -> None:
    """
    Profile dbt models without generating documentation.

    This command connects to your data warehouse and collects statistics
    about your dbt models including row counts, null percentages,
    unique counts, and sample values.

    [bold]Examples:[/bold]
        dbt-autodoc profile
        dbt-autodoc profile --select "staging.*" --format json
        dbt-autodoc profile --output profiles.json --sample-size 50000
    """
    if ctx.invoked_subcommand is not None:
        return

    import asyncio

    from dbt_autodoc.config import load_config
    from dbt_autodoc.config.loader import ConfigurationError
    from dbt_autodoc.utils.logging import setup_logging

    setup_logging(verbose=verbose)

    # Load configuration
    try:
        cfg = load_config(config)
    except ConfigurationError as e:
        error_console.print(f"[error]Error:[/error] {e}")
        raise typer.Exit(1)

    # Apply CLI overrides
    if sample_size:
        cfg.profiling.sample_size = sample_size
    if select:
        cfg.processing.select = list(select)

    # Run profiling
    try:
        profiles = asyncio.run(_run_profile(cfg, verbose))
    except KeyboardInterrupt:
        console.print("\n[warning]Profiling cancelled by user.[/warning]")
        raise typer.Exit(130)
    except Exception as e:
        error_console.print(f"[error]Error:[/error] {e}")
        if verbose >= 2:
            import traceback

            error_console.print(traceback.format_exc())
        raise typer.Exit(1)

    # Output results
    if format == "json":
        _output_json(profiles, output)
    elif format == "yaml":
        _output_yaml(profiles, output)
    else:
        _output_table(profiles, output)


async def _run_profile(cfg, verbose: int) -> list[dict]:
    """Run the profiling workflow."""
    from dbt_autodoc.dbt.manifest import parse_manifest
    from dbt_autodoc.dbt.dag import build_dag
    from dbt_autodoc.generator.engine import GenerationEngine
    from dbt_autodoc.utils.progress import spinner

    # Parse manifest
    with spinner("Loading manifest"):
        manifest = parse_manifest(cfg.dbt.project_dir / cfg.dbt.manifest_path)

    console.print(f"Found [model]{len(manifest.models)}[/model] models")

    # Build DAG for selection
    dag = build_dag(manifest)
    selected_models = dag.select_models(
        include_patterns=cfg.processing.select,
        exclude_patterns=cfg.processing.exclude,
    )

    console.print(f"Selected [model]{len(selected_models)}[/model] models for profiling")

    # Profile models
    engine = GenerationEngine(cfg)
    profiles = await engine.profile_models(selected_models, manifest)

    # Convert to serializable format
    return [p.to_dict() for p in profiles.values()]


def _output_json(profiles: list[dict], output: Path | None) -> None:
    """Output profiles as JSON."""
    content = json.dumps(profiles, indent=2, default=str)

    if output:
        output.write_text(content, encoding="utf-8")
        console.print(f"[success]Wrote profiles to:[/success] {output}")
    else:
        console.print(content)


def _output_yaml(profiles: list[dict], output: Path | None) -> None:
    """Output profiles as YAML."""
    from ruamel.yaml import YAML

    yaml = YAML()
    yaml.default_flow_style = False

    if output:
        with open(output, "w", encoding="utf-8") as f:
            yaml.dump(profiles, f)
        console.print(f"[success]Wrote profiles to:[/success] {output}")
    else:
        import io

        stream = io.StringIO()
        yaml.dump(profiles, stream)
        console.print(stream.getvalue())


def _output_table(profiles: list[dict], output: Path | None) -> None:
    """Output profiles as a Rich table."""
    from rich.table import Table

    if not profiles:
        console.print("[warning]No profiles to display.[/warning]")
        return

    table = Table(title="Model Profiles", expand=False)
    table.add_column("Model", style="model")
    table.add_column("Rows", justify="right")
    table.add_column("Columns", justify="right")
    table.add_column("Null %", justify="right")
    table.add_column("Sample Values")

    for profile in profiles[:20]:  # Limit display
        model_name = profile.get("model_name", "unknown")
        row_count = profile.get("row_count", 0)
        columns = profile.get("columns", [])
        col_count = len(columns)

        # Calculate average null percentage
        null_pcts = [c.get("null_percentage", 0) for c in columns if c.get("null_percentage")]
        avg_null = sum(null_pcts) / len(null_pcts) if null_pcts else 0

        # Get first column's sample values as preview
        sample_preview = ""
        if columns and columns[0].get("sample_values"):
            samples = columns[0]["sample_values"][:3]
            sample_preview = ", ".join(str(s) for s in samples)
            if len(sample_preview) > 40:
                sample_preview = sample_preview[:37] + "..."

        table.add_row(
            model_name,
            f"{row_count:,}",
            str(col_count),
            f"{avg_null:.1f}%",
            sample_preview,
        )

    console.print(table)

    if len(profiles) > 20:
        console.print(f"\n[dim]Showing 20 of {len(profiles)} profiles. Use --format json for full output.[/dim]")

    if output:
        # Write table to file is not supported, suggest JSON
        console.print(f"\n[warning]Table format cannot be written to file. Use --format json instead.[/warning]")
