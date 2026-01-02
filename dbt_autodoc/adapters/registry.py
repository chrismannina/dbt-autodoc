"""Adapter registry for dynamic adapter loading."""

from __future__ import annotations

from typing import TYPE_CHECKING, Type

if TYPE_CHECKING:
    from dbt_autodoc.adapters.base import WarehouseAdapter
    from dbt_autodoc.config.schema import WarehouseConfig

# Registry of available adapters
_adapters: dict[str, Type["WarehouseAdapter"]] = {}


def register_adapter(name: str, adapter_class: Type["WarehouseAdapter"]) -> None:
    """
    Register a warehouse adapter.

    Args:
        name: Adapter identifier (e.g., 'mssql', 'snowflake').
        adapter_class: Adapter class to register.
    """
    _adapters[name] = adapter_class


def get_adapter(config: "WarehouseConfig") -> "WarehouseAdapter":
    """
    Get an adapter instance for the given configuration.

    Args:
        config: Warehouse configuration.

    Returns:
        Configured adapter instance.

    Raises:
        ValueError: If adapter type is not registered.
    """
    adapter_type = config.type

    # Lazy load adapters
    if adapter_type not in _adapters:
        _load_adapter(adapter_type)

    if adapter_type not in _adapters:
        raise ValueError(
            f"Unknown adapter type: {adapter_type}. "
            f"Available: {list(_adapters.keys())}"
        )

    adapter_class = _adapters[adapter_type]

    # Get the type-specific config
    if adapter_type == "mssql":
        return adapter_class(config.mssql)
    elif adapter_type == "snowflake":
        return adapter_class(config.snowflake)
    elif adapter_type == "bigquery":
        return adapter_class(config.bigquery)
    else:
        raise ValueError(f"No configuration found for adapter type: {adapter_type}")


def _load_adapter(adapter_type: str) -> None:
    """Lazy load an adapter module."""
    if adapter_type == "mssql":
        from dbt_autodoc.adapters.mssql.adapter import MSSQLAdapter

        register_adapter("mssql", MSSQLAdapter)
    # Future adapters can be loaded here
    # elif adapter_type == "snowflake":
    #     from dbt_autodoc.adapters.snowflake.adapter import SnowflakeAdapter
    #     register_adapter("snowflake", SnowflakeAdapter)


def list_adapters() -> list[str]:
    """List all registered adapter types."""
    return list(_adapters.keys())
