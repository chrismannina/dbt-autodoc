"""Pytest configuration and fixtures."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest


@pytest.fixture
def sample_manifest_data() -> dict[str, Any]:
    """Sample dbt manifest data for testing."""
    return {
        "metadata": {
            "dbt_version": "1.7.0",
            "project_name": "test_project",
        },
        "nodes": {
            "model.test_project.stg_customers": {
                "name": "stg_customers",
                "database": "test_db",
                "schema": "staging",
                "alias": "stg_customers",
                "description": "Staged customer data",
                "columns": {
                    "customer_id": {
                        "name": "customer_id",
                        "description": "Unique customer identifier",
                        "data_type": "int",
                    },
                    "email": {
                        "name": "email",
                        "description": "",
                        "data_type": "varchar",
                    },
                },
                "depends_on": {"nodes": []},
                "tags": ["staging"],
                "meta": {},
                "config": {},
                "raw_code": "SELECT * FROM {{ source('raw', 'customers') }}",
                "original_file_path": "models/staging/stg_customers.sql",
            },
            "model.test_project.customers": {
                "name": "customers",
                "database": "test_db",
                "schema": "marts",
                "alias": "customers",
                "description": "",
                "columns": {},
                "depends_on": {
                    "nodes": ["model.test_project.stg_customers"],
                },
                "tags": ["marts"],
                "meta": {},
                "config": {},
                "raw_code": "SELECT * FROM {{ ref('stg_customers') }}",
                "original_file_path": "models/marts/customers.sql",
            },
        },
        "sources": {},
    }


@pytest.fixture
def sample_manifest_file(tmp_path: Path, sample_manifest_data: dict) -> Path:
    """Create a sample manifest.json file."""
    manifest_path = tmp_path / "target" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(sample_manifest_data))
    return manifest_path


@pytest.fixture
def sample_config_data() -> dict[str, Any]:
    """Sample configuration data for testing."""
    return {
        "version": 1,
        "dbt": {
            "project_dir": ".",
            "manifest_path": "target/manifest.json",
        },
        "warehouse": {
            "type": "mssql",
            "mssql": {
                "host": "localhost",
                "port": 1433,
                "database": "test_db",
                "schema": "dbo",
                "authentication": "sql",
                "username": "test_user",
                "password": "test_pass",
            },
        },
        "llm": {
            "provider": "openai",
            "openai": {
                "api_key": "test-key",
                "model": "gpt-4o",
            },
            "temperature": 0.3,
        },
        "profiling": {
            "sample_size": 1000,
            "sample_values_count": 5,
        },
        "processing": {
            "parallel": {
                "max_workers": 2,
            },
        },
        "output": {
            "format": "yaml",
            "file_strategy": "per_directory",
        },
    }


@pytest.fixture
def sample_config_file(tmp_path: Path, sample_config_data: dict) -> Path:
    """Create a sample config file."""
    from ruamel.yaml import YAML

    config_path = tmp_path / "dbt_autodoc.yml"
    yaml = YAML()
    with open(config_path, "w") as f:
        yaml.dump(sample_config_data, f)
    return config_path
