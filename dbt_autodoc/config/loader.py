"""Configuration file loading with environment variable substitution."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from dbt_autodoc.config.schema import Config


# Pattern to match environment variable references like ${VAR_NAME}
ENV_VAR_PATTERN = re.compile(r"\$\{([^}]+)\}")

# Default config file names to search for
CONFIG_FILE_NAMES = [
    "dbt_autodoc.yml",
    "dbt_autodoc.yaml",
    ".dbt_autodoc.yml",
    ".dbt_autodoc.yaml",
]


class ConfigurationError(Exception):
    """Error loading or parsing configuration."""


def substitute_env_vars(value: Any) -> Any:
    """
    Recursively substitute environment variables in configuration values.

    Supports ${VAR_NAME} syntax. Missing variables are replaced with empty string.
    """
    if isinstance(value, str):
        def replacer(match: re.Match[str]) -> str:
            var_name = match.group(1)
            return os.environ.get(var_name, "")

        return ENV_VAR_PATTERN.sub(replacer, value)
    elif isinstance(value, dict):
        return {k: substitute_env_vars(v) for k, v in value.items()}
    elif isinstance(value, list):
        return [substitute_env_vars(item) for item in value]
    else:
        return value


def find_config_file(start_dir: Path | None = None) -> Path | None:
    """
    Search for a configuration file starting from the given directory.

    Searches upward through parent directories until a config file is found
    or the root is reached.
    """
    if start_dir is None:
        start_dir = Path.cwd()

    current = start_dir.resolve()

    while True:
        for name in CONFIG_FILE_NAMES:
            config_path = current / name
            if config_path.is_file():
                return config_path

        parent = current.parent
        if parent == current:
            # Reached root directory
            break
        current = parent

    return None


def load_yaml_file(path: Path) -> dict[str, Any]:
    """Load a YAML file and return its contents as a dictionary."""
    yaml = YAML()
    yaml.preserve_quotes = True

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.load(f)
            return data if data is not None else {}
    except Exception as e:
        raise ConfigurationError(f"Failed to load config file '{path}': {e}")


def load_config(
    config_path: Path | str | None = None,
    *,
    substitute_env: bool = True,
) -> Config:
    """
    Load configuration from a YAML file.

    Args:
        config_path: Path to config file. If None, searches for config file
            in current directory and parent directories.
        substitute_env: Whether to substitute environment variables.

    Returns:
        Validated Config object.

    Raises:
        ConfigurationError: If config file cannot be found or parsed.
    """
    if config_path is not None:
        path = Path(config_path)
        if not path.is_file():
            raise ConfigurationError(f"Config file not found: {path}")
    else:
        path = find_config_file()
        if path is None:
            raise ConfigurationError(
                f"No config file found. Create one of: {', '.join(CONFIG_FILE_NAMES)}"
            )

    # Load raw YAML data
    data = load_yaml_file(path)

    # Substitute environment variables
    if substitute_env:
        data = substitute_env_vars(data)

    # Validate and create Config object
    try:
        return Config.model_validate(data)
    except Exception as e:
        raise ConfigurationError(f"Invalid configuration: {e}")


def create_default_config() -> str:
    """Generate a default configuration file content."""
    return """\
# dbt-autodoc configuration file
version: 1

# dbt project settings
dbt:
  project_dir: "."
  manifest_path: "target/manifest.json"

# Data warehouse connection
warehouse:
  type: "mssql"
  mssql:
    host: "${DBT_AUTODOC_MSSQL_HOST}"
    port: 1433
    database: "${DBT_AUTODOC_MSSQL_DATABASE}"
    schema: "dbo"
    authentication: "sql"
    username: "${DBT_AUTODOC_MSSQL_USER}"
    password: "${DBT_AUTODOC_MSSQL_PASSWORD}"
    driver: "ODBC Driver 18 for SQL Server"
    encrypt: true
    trust_server_certificate: false

# LLM provider configuration
llm:
  provider: "azure_openai"  # openai | azure_openai

  # OpenAI settings (uncomment if using openai provider)
  # openai:
  #   api_key: "${OPENAI_API_KEY}"
  #   model: "gpt-4o"

  # Azure OpenAI settings
  azure_openai:
    endpoint: "${AZURE_OPENAI_ENDPOINT}"
    deployment: "gpt-4o"
    api_version: "2024-02-01"
    authentication: "api_key"
    api_key: "${AZURE_OPENAI_API_KEY}"

  temperature: 0.3
  max_tokens: 2000

  rate_limit:
    requests_per_minute: 60
    tokens_per_minute: 90000
    retry_attempts: 5

# Data profiling settings
profiling:
  enabled: true
  sample_size: 10000
  sample_values_count: 5
  exclude_columns:
    - ".*_password$"
    - ".*_secret$"
    - ".*_token$"

# Context propagation settings
context:
  enabled: true
  max_upstream_depth: 2
  max_context_tokens: 2000
  vector_store:
    enabled: true
    provider: "chromadb"
    persist_directory: ".dbt_autodoc/vectorstore"

# Processing settings
processing:
  parallel:
    enabled: true
    max_workers: 4
  incremental:
    enabled: true
    cache_dir: ".dbt_autodoc/cache"

# Output settings
output:
  format: "yaml"
  directory: "models"
  file_strategy: "per_directory"
  preserve_custom_fields: true
  overwrite_descriptions: false
  tests:
    enabled: true
    confidence_threshold: 0.7

# Logging
logging:
  level: "INFO"
  format: "text"
"""
