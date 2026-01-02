"""Init command for creating configuration files."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Optional

import typer

from dbt_autodoc.config.loader import create_default_config
from dbt_autodoc.utils.logging import console, error_console

app = typer.Typer(
    help="Initialize a new dbt-autodoc configuration file.",
    invoke_without_command=True,
)


@app.callback(invoke_without_command=True)
def init(
    ctx: typer.Context,
    output: Annotated[
        Path,
        typer.Option(
            "--output",
            "-o",
            help="Output path for the config file.",
        ),
    ] = Path("dbt_autodoc.yml"),
    force: Annotated[
        bool,
        typer.Option(
            "--force",
            "-f",
            help="Overwrite existing config file.",
        ),
    ] = False,
    template: Annotated[
        str,
        typer.Option(
            "--template",
            "-t",
            help="Template preset: minimal, full, or ci.",
        ),
    ] = "full",
) -> None:
    """
    Create a new dbt-autodoc configuration file.

    This command generates a YAML configuration file with sensible defaults.
    Customize it for your warehouse and LLM provider.

    [bold]Examples:[/bold]
        dbt-autodoc init
        dbt-autodoc init --output my-config.yml
        dbt-autodoc init --template minimal
    """
    if ctx.invoked_subcommand is not None:
        return

    # Check if file already exists
    if output.exists() and not force:
        error_console.print(
            f"[error]Error:[/error] Config file already exists: {output}\n"
            "Use --force to overwrite."
        )
        raise typer.Exit(1)

    # Generate config content based on template
    if template == "minimal":
        content = _get_minimal_template()
    elif template == "ci":
        content = _get_ci_template()
    else:
        content = create_default_config()

    # Write config file
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(content, encoding="utf-8")

    console.print(f"[success]Created config file:[/success] {output}")
    console.print(
        "\n[dim]Next steps:[/dim]\n"
        "  1. Edit the config file with your warehouse and LLM credentials\n"
        "  2. Set environment variables for sensitive values\n"
        "  3. Run 'dbt-autodoc validate' to test your configuration\n"
        "  4. Run 'dbt-autodoc generate' to generate documentation"
    )


def _get_minimal_template() -> str:
    """Get minimal config template."""
    return """\
# dbt-autodoc minimal configuration
version: 1

dbt:
  project_dir: "."
  manifest_path: "target/manifest.json"

warehouse:
  type: "mssql"
  mssql:
    host: "${DBT_AUTODOC_MSSQL_HOST}"
    database: "${DBT_AUTODOC_MSSQL_DATABASE}"
    username: "${DBT_AUTODOC_MSSQL_USER}"
    password: "${DBT_AUTODOC_MSSQL_PASSWORD}"

llm:
  provider: "azure_openai"
  azure_openai:
    endpoint: "${AZURE_OPENAI_ENDPOINT}"
    deployment: "gpt-4o"
    api_key: "${AZURE_OPENAI_API_KEY}"
"""


def _get_ci_template() -> str:
    """Get CI-optimized config template."""
    return """\
# dbt-autodoc CI configuration
# Optimized for CI/CD pipelines with minimal interactive features
version: 1

dbt:
  project_dir: "."
  manifest_path: "target/manifest.json"

warehouse:
  type: "mssql"
  mssql:
    host: "${DBT_AUTODOC_MSSQL_HOST}"
    database: "${DBT_AUTODOC_MSSQL_DATABASE}"
    username: "${DBT_AUTODOC_MSSQL_USER}"
    password: "${DBT_AUTODOC_MSSQL_PASSWORD}"

llm:
  provider: "azure_openai"
  azure_openai:
    endpoint: "${AZURE_OPENAI_ENDPOINT}"
    deployment: "gpt-4o"
    api_key: "${AZURE_OPENAI_API_KEY}"
  temperature: 0.1  # Lower temperature for more consistent output

profiling:
  sample_size: 5000  # Smaller sample for faster CI runs

processing:
  parallel:
    max_workers: 2  # Conservative for CI runners
  incremental:
    enabled: true
    cache_dir: ".dbt_autodoc/cache"

output:
  file_strategy: "per_directory"
  overwrite_descriptions: false  # Preserve manual edits

logging:
  level: "INFO"
  format: "text"
"""
