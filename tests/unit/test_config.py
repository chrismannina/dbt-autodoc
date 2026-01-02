"""Tests for configuration loading and validation."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from dbt_autodoc.config.loader import (
    ConfigurationError,
    load_config,
    substitute_env_vars,
)
from dbt_autodoc.config.schema import Config, MSSQLConfig, WarehouseConfig


class TestEnvVarSubstitution:
    """Tests for environment variable substitution."""

    def test_substitute_string(self):
        """Test substitution in a simple string."""
        os.environ["TEST_VAR"] = "test_value"
        result = substitute_env_vars("prefix_${TEST_VAR}_suffix")
        assert result == "prefix_test_value_suffix"

    def test_substitute_missing_var(self):
        """Test that missing vars are replaced with empty string."""
        result = substitute_env_vars("${MISSING_VAR}")
        assert result == ""

    def test_substitute_dict(self):
        """Test substitution in nested dict."""
        os.environ["TEST_HOST"] = "localhost"
        data = {"database": {"host": "${TEST_HOST}"}}
        result = substitute_env_vars(data)
        assert result["database"]["host"] == "localhost"

    def test_substitute_list(self):
        """Test substitution in list."""
        os.environ["TEST_ITEM"] = "item1"
        data = ["${TEST_ITEM}", "item2"]
        result = substitute_env_vars(data)
        assert result == ["item1", "item2"]


class TestConfigLoading:
    """Tests for configuration loading."""

    def test_load_valid_config(self, sample_config_file: Path):
        """Test loading a valid config file."""
        config = load_config(sample_config_file)

        assert isinstance(config, Config)
        assert config.warehouse.type == "mssql"
        assert config.llm.provider == "openai"

    def test_load_missing_file(self, tmp_path: Path):
        """Test error when config file doesn't exist."""
        with pytest.raises(ConfigurationError, match="not found"):
            load_config(tmp_path / "nonexistent.yml")

    def test_config_version(self, sample_config_file: Path):
        """Test config version is parsed."""
        config = load_config(sample_config_file)
        assert config.version == 1


class TestMSSQLConfig:
    """Tests for MS SQL Server configuration."""

    def test_valid_sql_auth(self):
        """Test valid SQL authentication config."""
        config = MSSQLConfig(
            host="localhost",
            database="test_db",
            authentication="sql",
            username="user",
            password="pass",
        )
        assert config.host == "localhost"
        assert config.authentication == "sql"

    def test_sql_auth_requires_credentials(self):
        """Test that SQL auth requires username and password."""
        with pytest.raises(ValueError, match="username and password required"):
            MSSQLConfig(
                host="localhost",
                database="test_db",
                authentication="sql",
                username=None,
                password=None,
            )

    def test_windows_auth_no_credentials(self):
        """Test Windows auth doesn't require credentials."""
        config = MSSQLConfig(
            host="localhost",
            database="test_db",
            authentication="windows",
        )
        assert config.authentication == "windows"


class TestWarehouseConfig:
    """Tests for warehouse configuration."""

    def test_mssql_requires_config(self):
        """Test that mssql type requires mssql config."""
        with pytest.raises(ValueError, match="mssql configuration required"):
            WarehouseConfig(type="mssql", mssql=None)
