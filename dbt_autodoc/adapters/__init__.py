"""Data warehouse adapter modules."""

from dbt_autodoc.adapters.base import WarehouseAdapter
from dbt_autodoc.adapters.registry import get_adapter, register_adapter

__all__ = ["WarehouseAdapter", "get_adapter", "register_adapter"]
