"""Data models for documentation generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class TestSuggestion:
    """A suggested dbt test for a column."""

    test_type: str  # unique, not_null, accepted_values, relationships
    column: str
    confidence: float = 0.0
    config: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "test_type": self.test_type,
            "column": self.column,
            "confidence": self.confidence,
            "config": self.config,
        }


@dataclass
class ColumnDoc:
    """Generated documentation for a column."""

    name: str
    description: str = ""
    data_type: str | None = None
    tests: list[TestSuggestion] = field(default_factory=list)
    confidence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "name": self.name,
            "description": self.description,
            "data_type": self.data_type,
            "tests": [t.to_dict() for t in self.tests],
            "confidence": self.confidence,
        }


@dataclass
class GeneratedDoc:
    """Generated documentation for a model."""

    model_name: str
    model_unique_id: str
    description: str = ""
    columns: list[ColumnDoc] = field(default_factory=list)
    model_tests: list[TestSuggestion] = field(default_factory=list)
    tokens_used: int = 0
    generation_time: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "model_name": self.model_name,
            "model_unique_id": self.model_unique_id,
            "description": self.description,
            "columns": [c.to_dict() for c in self.columns],
            "model_tests": [t.to_dict() for t in self.model_tests],
            "tokens_used": self.tokens_used,
            "generation_time": self.generation_time,
        }

    def get_column(self, name: str) -> ColumnDoc | None:
        """Get a column by name."""
        for col in self.columns:
            if col.name.lower() == name.lower():
                return col
        return None
