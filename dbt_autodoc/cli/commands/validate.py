"""Validate command for checking configuration and connections."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.panel import Panel
from rich.table import Table

from dbt_autodoc.utils.logging import console, error_console

app = typer.Typer(
    help="Validate configuration and test connections.",
    invoke_without_command=True,
)


@app.callback(invoke_without_command=True)
def validate(
    ctx: typer.Context,
    config: Annotated[
        Optional[Path],
        typer.Option(
            "--config",
            "-c",
            help="Path to config file.",
        ),
    ] = None,
    check_warehouse: Annotated[
        bool,
        typer.Option(
            "--check-warehouse",
            help="Test warehouse connection.",
        ),
    ] = False,
    check_llm: Annotated[
        bool,
        typer.Option(
            "--check-llm",
            help="Test LLM provider connection.",
        ),
    ] = False,
    check_dbt: Annotated[
        bool,
        typer.Option(
            "--check-dbt",
            help="Validate dbt project structure.",
        ),
    ] = False,
    all_checks: Annotated[
        bool,
        typer.Option(
            "--all",
            "-a",
            help="Run all validation checks.",
        ),
    ] = False,
    verbose: Annotated[
        int,
        typer.Option(
            "--verbose",
            "-v",
            count=True,
            help="Increase verbosity (can repeat: -vv).",
        ),
    ] = 0,
) -> None:
    """
    Validate configuration and test connections.

    Checks that the configuration file is valid and optionally tests
    connections to the data warehouse and LLM provider.

    [bold]Examples:[/bold]
        dbt-autodoc validate
        dbt-autodoc validate --all
        dbt-autodoc validate --check-warehouse --check-llm
    """
    if ctx.invoked_subcommand is not None:
        return

    from dbt_autodoc.config import load_config
    from dbt_autodoc.config.loader import ConfigurationError
    from dbt_autodoc.utils.logging import setup_logging

    setup_logging(verbose=verbose)

    # Track validation results
    results: list[tuple[str, bool, str]] = []

    # Load and validate config
    console.print(Panel("[bold]Validating Configuration[/bold]", expand=False))

    try:
        cfg = load_config(config)
        results.append(("Configuration file", True, "Valid"))
        if verbose:
            console.print(f"  [dim]Loaded from: {config or 'auto-detected'}[/dim]")
    except ConfigurationError as e:
        results.append(("Configuration file", False, str(e)))
        _print_results(results)
        raise typer.Exit(1)

    # Check dbt project
    if all_checks or check_dbt:
        console.print("\n[bold]Checking dbt project...[/bold]")
        dbt_result = _validate_dbt(cfg, verbose)
        results.extend(dbt_result)

    # Check warehouse connection
    if all_checks or check_warehouse:
        console.print("\n[bold]Checking warehouse connection...[/bold]")
        warehouse_result = _validate_warehouse(cfg, verbose)
        results.extend(warehouse_result)

    # Check LLM provider
    if all_checks or check_llm:
        console.print("\n[bold]Checking LLM provider...[/bold]")
        llm_result = _validate_llm(cfg, verbose)
        results.extend(llm_result)

    # Print summary
    _print_results(results)

    # Exit with error if any checks failed
    if any(not passed for _, passed, _ in results):
        raise typer.Exit(1)


def _validate_dbt(cfg, verbose: int) -> list[tuple[str, bool, str]]:
    """Validate dbt project structure."""
    results = []

    # Check project directory
    project_dir = cfg.dbt.project_dir
    if project_dir.exists():
        results.append(("Project directory", True, str(project_dir)))
    else:
        results.append(("Project directory", False, f"Not found: {project_dir}"))
        return results

    # Check dbt_project.yml
    dbt_project_file = project_dir / "dbt_project.yml"
    if dbt_project_file.exists():
        results.append(("dbt_project.yml", True, "Found"))
    else:
        results.append(("dbt_project.yml", False, "Not found"))

    # Check manifest.json
    manifest_path = project_dir / cfg.dbt.manifest_path
    if manifest_path.exists():
        results.append(("manifest.json", True, str(manifest_path)))

        # Validate manifest structure
        try:
            import json

            with open(manifest_path) as f:
                manifest = json.load(f)

            model_count = len(
                [k for k in manifest.get("nodes", {}) if k.startswith("model.")]
            )
            results.append(("Manifest models", True, f"{model_count} models found"))
        except Exception as e:
            results.append(("Manifest parsing", False, str(e)))
    else:
        results.append(
            ("manifest.json", False, f"Not found: {manifest_path}\nRun 'dbt compile' first.")
        )

    return results


def _validate_warehouse(cfg, verbose: int) -> list[tuple[str, bool, str]]:
    """Validate warehouse connection."""
    results = []

    if cfg.warehouse.type == "mssql":
        try:
            import pyodbc

            mssql_cfg = cfg.warehouse.mssql

            # Build connection string
            conn_str = (
                f"DRIVER={{{mssql_cfg.driver}}};"
                f"SERVER={mssql_cfg.host},{mssql_cfg.port};"
                f"DATABASE={mssql_cfg.database};"
            )

            if mssql_cfg.authentication == "sql":
                conn_str += f"UID={mssql_cfg.username};PWD={mssql_cfg.password};"
            elif mssql_cfg.authentication == "windows":
                conn_str += "Trusted_Connection=yes;"

            if mssql_cfg.encrypt:
                conn_str += "Encrypt=yes;"
            if mssql_cfg.trust_server_certificate:
                conn_str += "TrustServerCertificate=yes;"

            # Test connection
            with pyodbc.connect(conn_str, timeout=mssql_cfg.connection_timeout) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT @@VERSION")
                version = cursor.fetchone()[0].split("\n")[0]

            results.append(("MS SQL Server", True, f"Connected to {mssql_cfg.host}"))
            if verbose:
                console.print(f"  [dim]Version: {version}[/dim]")

        except ImportError:
            results.append(("MS SQL Server", False, "pyodbc not installed"))
        except Exception as e:
            results.append(("MS SQL Server", False, str(e)))
    else:
        results.append(
            ("Warehouse", False, f"Unsupported warehouse type: {cfg.warehouse.type}")
        )

    return results


def _validate_llm(cfg, verbose: int) -> list[tuple[str, bool, str]]:
    """Validate LLM provider connection."""
    results = []

    if cfg.llm.provider == "openai":
        try:
            from openai import OpenAI

            client = OpenAI(
                api_key=cfg.llm.openai.api_key,
                organization=cfg.llm.openai.organization,
            )

            # Test with a minimal request
            response = client.chat.completions.create(
                model=cfg.llm.openai.model,
                messages=[{"role": "user", "content": "Hello"}],
                max_tokens=5,
            )

            results.append(("OpenAI", True, f"Connected using {cfg.llm.openai.model}"))

        except ImportError:
            results.append(("OpenAI", False, "openai package not installed"))
        except Exception as e:
            results.append(("OpenAI", False, str(e)))

    elif cfg.llm.provider == "azure_openai":
        try:
            from openai import AzureOpenAI

            azure_cfg = cfg.llm.azure_openai

            if azure_cfg.authentication == "api_key":
                client = AzureOpenAI(
                    api_key=azure_cfg.api_key,
                    api_version=azure_cfg.api_version,
                    azure_endpoint=azure_cfg.endpoint,
                )
            else:
                # Azure AD authentication
                try:
                    from azure.identity import DefaultAzureCredential

                    credential = DefaultAzureCredential()
                    token = credential.get_token(
                        "https://cognitiveservices.azure.com/.default"
                    )
                    client = AzureOpenAI(
                        api_key=token.token,
                        api_version=azure_cfg.api_version,
                        azure_endpoint=azure_cfg.endpoint,
                    )
                except ImportError:
                    results.append(
                        ("Azure OpenAI", False, "azure-identity not installed for Azure AD auth")
                    )
                    return results

            # Test with a minimal request
            response = client.chat.completions.create(
                model=azure_cfg.deployment,
                messages=[{"role": "user", "content": "Hello"}],
                max_tokens=5,
            )

            results.append(
                ("Azure OpenAI", True, f"Connected to {azure_cfg.endpoint}")
            )

        except ImportError:
            results.append(("Azure OpenAI", False, "openai package not installed"))
        except Exception as e:
            results.append(("Azure OpenAI", False, str(e)))

    return results


def _print_results(results: list[tuple[str, bool, str]]) -> None:
    """Print validation results as a table."""
    console.print()

    table = Table(title="Validation Results", expand=False)
    table.add_column("Check", style="bold")
    table.add_column("Status")
    table.add_column("Details")

    passed = 0
    failed = 0

    for name, success, details in results:
        if success:
            status = "[green]PASS[/green]"
            passed += 1
        else:
            status = "[red]FAIL[/red]"
            failed += 1

        table.add_row(name, status, details)

    console.print(table)

    # Summary
    if failed == 0:
        console.print(f"\n[success]All {passed} checks passed![/success]")
    else:
        console.print(f"\n[error]{failed} check(s) failed[/error], {passed} passed")
