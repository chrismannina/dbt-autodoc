"""MS SQL Server adapter implementation."""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import anyio

from dbt_autodoc.adapters.base import (
    ColumnMetadata,
    ColumnProfile,
    TableProfile,
    WarehouseAdapter,
)
from dbt_autodoc.config.schema import MSSQLConfig
from dbt_autodoc.utils.logging import get_logger

logger = get_logger("adapters.mssql")


class MSSQLAdapter:
    """MS SQL Server warehouse adapter."""

    def __init__(self, config: MSSQLConfig):
        """
        Initialize the MS SQL Server adapter.

        Args:
            config: MS SQL Server configuration.
        """
        self.config = config
        self._connection_string = self._build_connection_string()

    def _build_connection_string(self) -> str:
        """Build the ODBC connection string."""
        cfg = self.config

        conn_str = (
            f"DRIVER={{{cfg.driver}}};"
            f"SERVER={cfg.host},{cfg.port};"
            f"DATABASE={cfg.database};"
        )

        if cfg.authentication == "sql":
            conn_str += f"UID={cfg.username};PWD={cfg.password};"
        elif cfg.authentication == "windows":
            conn_str += "Trusted_Connection=yes;"
        elif cfg.authentication == "azure_ad":
            conn_str += "Authentication=ActiveDirectoryInteractive;"

        if cfg.encrypt:
            conn_str += "Encrypt=yes;"
        if cfg.trust_server_certificate:
            conn_str += "TrustServerCertificate=yes;"

        conn_str += f"Connection Timeout={cfg.connection_timeout};"

        return conn_str

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[Any]:
        """Establish a connection to SQL Server."""
        import pyodbc

        def _connect():
            return pyodbc.connect(
                self._connection_string,
                timeout=self.config.connection_timeout,
            )

        conn = await anyio.to_thread.run_sync(_connect)
        try:
            yield conn
        finally:
            await anyio.to_thread.run_sync(conn.close)

    async def test_connection(self) -> bool:
        """Test the connection to SQL Server."""
        try:
            async with self.connect() as conn:

                def _test():
                    cursor = conn.cursor()
                    cursor.execute("SELECT 1")
                    return cursor.fetchone() is not None

                return await anyio.to_thread.run_sync(_test)
        except Exception as e:
            logger.error(f"Connection test failed: {e}")
            return False

    async def get_column_metadata(
        self,
        schema: str,
        table: str,
    ) -> list[ColumnMetadata]:
        """Retrieve column metadata for a table."""
        query = """
        SELECT
            c.COLUMN_NAME,
            c.DATA_TYPE,
            c.IS_NULLABLE,
            c.CHARACTER_MAXIMUM_LENGTH,
            c.NUMERIC_PRECISION,
            c.NUMERIC_SCALE,
            c.COLUMN_DEFAULT
        FROM INFORMATION_SCHEMA.COLUMNS c
        WHERE c.TABLE_SCHEMA = ?
          AND c.TABLE_NAME = ?
        ORDER BY c.ORDINAL_POSITION
        """

        async with self.connect() as conn:

            def _execute():
                cursor = conn.cursor()
                cursor.execute(query, (schema, table))
                return cursor.fetchall()

            rows = await anyio.to_thread.run_sync(_execute)

        columns = []
        for row in rows:
            columns.append(
                ColumnMetadata(
                    name=row[0],
                    data_type=row[1],
                    is_nullable=row[2] == "YES",
                    max_length=row[3],
                    precision=row[4],
                    scale=row[5],
                    default_value=row[6],
                )
            )

        return columns

    async def profile_table(
        self,
        schema: str,
        table: str,
        sample_size: int = 10000,
        sample_values_count: int = 5,
        exclude_patterns: list[str] | None = None,
    ) -> TableProfile:
        """Profile a table to collect statistics."""
        logger.debug(f"Profiling {schema}.{table}")

        # Get column metadata first
        columns = await self.get_column_metadata(schema, table)

        # Filter out excluded columns
        if exclude_patterns:
            compiled_patterns = [re.compile(p, re.IGNORECASE) for p in exclude_patterns]
            columns = [
                c
                for c in columns
                if not any(p.match(c.name) for p in compiled_patterns)
            ]

        if not columns:
            logger.warning(f"No columns to profile for {schema}.{table}")
            return TableProfile(
                model_name=table,
                schema_name=schema,
                table_name=table,
                row_count=0,
                columns=[],
            )

        # Build profiling query
        identifier = self.get_identifier(schema, table)

        # Get row count
        row_count = await self._get_row_count(schema, table)

        # Profile each column
        column_profiles = []
        for col in columns:
            try:
                profile = await self._profile_column(
                    schema=schema,
                    table=table,
                    column=col,
                    row_count=row_count,
                    sample_size=sample_size,
                    sample_values_count=sample_values_count,
                )
                column_profiles.append(profile)
            except Exception as e:
                logger.warning(f"Failed to profile column {col.name}: {e}")
                # Add minimal profile on error
                column_profiles.append(
                    ColumnProfile(
                        name=col.name,
                        data_type=col.data_type,
                        row_count=row_count,
                    )
                )

        return TableProfile(
            model_name=table,
            schema_name=schema,
            table_name=table,
            row_count=row_count,
            columns=column_profiles,
        )

    async def _get_row_count(self, schema: str, table: str) -> int:
        """Get the row count for a table."""
        identifier = self.get_identifier(schema, table)
        query = f"SELECT COUNT(*) FROM {identifier}"

        async with self.connect() as conn:

            def _execute():
                cursor = conn.cursor()
                cursor.execute(query)
                return cursor.fetchone()[0]

            return await anyio.to_thread.run_sync(_execute)

    async def _profile_column(
        self,
        schema: str,
        table: str,
        column: ColumnMetadata,
        row_count: int,
        sample_size: int,
        sample_values_count: int,
    ) -> ColumnProfile:
        """Profile a single column."""
        identifier = self.get_identifier(schema, table)
        col_name = f"[{column.name}]"

        # Build statistics query
        stats_query = f"""
        SELECT
            COUNT(*) as total_count,
            SUM(CASE WHEN {col_name} IS NULL THEN 1 ELSE 0 END) as null_count,
            COUNT(DISTINCT {col_name}) as unique_count
        FROM (
            SELECT TOP ({sample_size}) {col_name}
            FROM {identifier}
            ORDER BY (SELECT NULL)
        ) sample
        """

        async with self.connect() as conn:

            def _execute_stats():
                cursor = conn.cursor()
                cursor.execute(stats_query)
                return cursor.fetchone()

            stats_row = await anyio.to_thread.run_sync(_execute_stats)

        total_count = stats_row[0] or 0
        null_count = stats_row[1] or 0
        unique_count = stats_row[2] or 0

        null_percentage = (null_count / total_count * 100) if total_count > 0 else 0
        unique_percentage = (unique_count / total_count * 100) if total_count > 0 else 0

        # Get sample values
        sample_values = await self._get_sample_values(
            schema, table, column.name, sample_values_count
        )

        # Get min/max/avg for numeric types
        min_val = None
        max_val = None
        avg_val = None

        if self._is_numeric_type(column.data_type):
            try:
                min_val, max_val, avg_val = await self._get_numeric_stats(
                    schema, table, column.name, sample_size
                )
            except Exception as e:
                logger.debug(f"Could not get numeric stats for {column.name}: {e}")

        return ColumnProfile(
            name=column.name,
            data_type=column.data_type,
            row_count=row_count,
            null_count=null_count,
            null_percentage=null_percentage,
            unique_count=unique_count,
            unique_percentage=unique_percentage,
            min_value=min_val,
            max_value=max_val,
            avg_value=avg_val,
            sample_values=sample_values,
        )

    async def _get_sample_values(
        self,
        schema: str,
        table: str,
        column: str,
        count: int,
    ) -> list[Any]:
        """Get sample values for a column."""
        identifier = self.get_identifier(schema, table)
        col_name = f"[{column}]"

        query = f"""
        SELECT DISTINCT TOP ({count}) {col_name}
        FROM {identifier}
        WHERE {col_name} IS NOT NULL
        """

        async with self.connect() as conn:

            def _execute():
                cursor = conn.cursor()
                cursor.execute(query)
                return [row[0] for row in cursor.fetchall()]

            return await anyio.to_thread.run_sync(_execute)

    async def _get_numeric_stats(
        self,
        schema: str,
        table: str,
        column: str,
        sample_size: int,
    ) -> tuple[Any, Any, float | None]:
        """Get min, max, and average for a numeric column."""
        identifier = self.get_identifier(schema, table)
        col_name = f"[{column}]"

        query = f"""
        SELECT
            MIN({col_name}) as min_val,
            MAX({col_name}) as max_val,
            AVG(CAST({col_name} AS FLOAT)) as avg_val
        FROM (
            SELECT TOP ({sample_size}) {col_name}
            FROM {identifier}
            WHERE {col_name} IS NOT NULL
        ) sample
        """

        async with self.connect() as conn:

            def _execute():
                cursor = conn.cursor()
                cursor.execute(query)
                return cursor.fetchone()

            row = await anyio.to_thread.run_sync(_execute)

        return row[0], row[1], row[2]

    def _is_numeric_type(self, data_type: str) -> bool:
        """Check if a data type is numeric."""
        numeric_types = {
            "int",
            "bigint",
            "smallint",
            "tinyint",
            "decimal",
            "numeric",
            "float",
            "real",
            "money",
            "smallmoney",
        }
        return data_type.lower() in numeric_types

    def get_identifier(self, schema: str, table: str) -> str:
        """Get a fully qualified table identifier."""
        return f"[{schema}].[{table}]"
