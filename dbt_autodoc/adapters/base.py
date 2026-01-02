"""Base protocol for warehouse adapters."""

from __future__ import annotations

from abc import abstractmethod
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Protocol, runtime_checkable


@dataclass
class ColumnMetadata:
    """Metadata about a database column."""

    name: str
    data_type: str
    is_nullable: bool = True
    max_length: int | None = None
    precision: int | None = None
    scale: int | None = None
    default_value: str | None = None
    description: str | None = None


@dataclass
class ColumnProfile:
    """Profiling statistics for a column."""

    name: str
    data_type: str
    row_count: int = 0
    null_count: int = 0
    null_percentage: float = 0.0
    unique_count: int = 0
    unique_percentage: float = 0.0
    min_value: Any = None
    max_value: Any = None
    avg_value: float | None = None
    sample_values: list[Any] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "name": self.name,
            "data_type": self.data_type,
            "row_count": self.row_count,
            "null_count": self.null_count,
            "null_percentage": self.null_percentage,
            "unique_count": self.unique_count,
            "unique_percentage": self.unique_percentage,
            "min_value": self.min_value,
            "max_value": self.max_value,
            "avg_value": self.avg_value,
            "sample_values": self.sample_values,
        }


@dataclass
class TableProfile:
    """Profiling statistics for a table/model."""

    model_name: str
    schema_name: str
    table_name: str
    row_count: int = 0
    columns: list[ColumnProfile] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "model_name": self.model_name,
            "schema_name": self.schema_name,
            "table_name": self.table_name,
            "row_count": self.row_count,
            "columns": [c.to_dict() for c in self.columns],
        }


@runtime_checkable
class WarehouseAdapter(Protocol):
    """Protocol defining the interface for data warehouse adapters."""

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[Any]:
        """
        Establish a connection to the warehouse.

        Yields:
            A connection object that can be used for queries.
        """
        ...

    async def get_column_metadata(
        self,
        schema: str,
        table: str,
    ) -> list[ColumnMetadata]:
        """
        Retrieve column metadata for a table.

        Args:
            schema: Schema/database name.
            table: Table name.

        Returns:
            List of column metadata objects.
        """
        ...

    async def profile_table(
        self,
        schema: str,
        table: str,
        sample_size: int = 10000,
        sample_values_count: int = 5,
        exclude_patterns: list[str] | None = None,
    ) -> TableProfile:
        """
        Profile a table to collect statistics.

        Args:
            schema: Schema/database name.
            table: Table name.
            sample_size: Number of rows to sample.
            sample_values_count: Number of sample values per column.
            exclude_patterns: Regex patterns for columns to exclude.

        Returns:
            Table profile with column statistics.
        """
        ...

    async def test_connection(self) -> bool:
        """
        Test the connection to the warehouse.

        Returns:
            True if connection successful, False otherwise.
        """
        ...

    def get_identifier(self, schema: str, table: str) -> str:
        """
        Get a fully qualified table identifier.

        Args:
            schema: Schema/database name.
            table: Table name.

        Returns:
            Fully qualified table name.
        """
        ...
