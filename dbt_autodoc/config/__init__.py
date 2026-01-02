"""Configuration management for dbt-autodoc."""

from dbt_autodoc.config.loader import load_config
from dbt_autodoc.config.schema import Config

__all__ = ["Config", "load_config"]
