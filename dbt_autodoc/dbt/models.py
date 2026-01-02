"""Data models for dbt objects."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class DbtTest:
    """Represents a dbt test."""

    name: str
    test_type: str  # unique, not_null, accepted_values, relationships, etc.
    column: str | None = None
    config: dict[str, Any] = field(default_factory=dict)
    severity: str = "error"

    def to_yaml(self) -> dict[str, Any] | str:
        """Convert to YAML-compatible format for schema.yml."""
        if self.test_type in ("unique", "not_null"):
            return self.test_type

        if self.test_type == "accepted_values":
            return {
                "accepted_values": {
                    "values": self.config.get("values", []),
                }
            }

        if self.test_type == "relationships":
            return {
                "relationships": {
                    "to": self.config.get("to", ""),
                    "field": self.config.get("field", ""),
                }
            }

        # Generic test format
        return {self.test_type: self.config} if self.config else self.test_type


@dataclass
class DbtColumn:
    """Represents a column in a dbt model."""

    name: str
    description: str = ""
    data_type: str | None = None
    tests: list[DbtTest] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)

    def to_yaml(self) -> dict[str, Any]:
        """Convert to YAML-compatible format for schema.yml."""
        result: dict[str, Any] = {"name": self.name}

        if self.description:
            result["description"] = self.description

        if self.data_type:
            result["data_type"] = self.data_type

        if self.tests:
            result["tests"] = [t.to_yaml() for t in self.tests]

        if self.meta:
            result["meta"] = self.meta

        if self.tags:
            result["tags"] = self.tags

        return result


@dataclass
class DbtModel:
    """Represents a dbt model."""

    name: str
    unique_id: str
    description: str = ""
    database: str = ""
    schema_name: str = ""
    alias: str = ""
    columns: list[DbtColumn] = field(default_factory=list)
    tests: list[DbtTest] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    original_file_path: Path | None = None
    raw_sql: str = ""
    config: dict[str, Any] = field(default_factory=dict)

    @property
    def relation_name(self) -> str:
        """Get the full relation name (database.schema.table)."""
        parts = []
        if self.database:
            parts.append(self.database)
        if self.schema_name:
            parts.append(self.schema_name)
        parts.append(self.alias or self.name)
        return ".".join(parts)

    @property
    def table_name(self) -> str:
        """Get the table name (alias or model name)."""
        return self.alias or self.name

    def to_yaml(self) -> dict[str, Any]:
        """Convert to YAML-compatible format for schema.yml."""
        result: dict[str, Any] = {"name": self.name}

        if self.description:
            result["description"] = self.description

        if self.columns:
            result["columns"] = [c.to_yaml() for c in self.columns]

        if self.tests:
            result["tests"] = [t.to_yaml() for t in self.tests]

        if self.meta:
            result["meta"] = self.meta

        if self.tags:
            result["tags"] = self.tags

        if self.config:
            result["config"] = self.config

        return result

    def get_column(self, name: str) -> DbtColumn | None:
        """Get a column by name."""
        for col in self.columns:
            if col.name.lower() == name.lower():
                return col
        return None

    def set_column(self, column: DbtColumn) -> None:
        """Set or update a column."""
        for i, col in enumerate(self.columns):
            if col.name.lower() == column.name.lower():
                self.columns[i] = column
                return
        self.columns.append(column)
