"""dbt manifest.json parsing."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dbt_autodoc.dbt.models import DbtColumn, DbtModel
from dbt_autodoc.utils.logging import get_logger

logger = get_logger("dbt.manifest")


@dataclass
class Manifest:
    """Parsed dbt manifest containing models and metadata."""

    models: dict[str, DbtModel] = field(default_factory=dict)
    sources: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    raw_data: dict[str, Any] = field(default_factory=dict)

    @property
    def model_count(self) -> int:
        """Get the number of models."""
        return len(self.models)

    def get_model(self, name: str) -> DbtModel | None:
        """
        Get a model by name or unique_id.

        Args:
            name: Model name or unique_id.

        Returns:
            DbtModel if found, None otherwise.
        """
        # Try direct lookup by unique_id
        if name in self.models:
            return self.models[name]

        # Try lookup by model name
        for model in self.models.values():
            if model.name == name:
                return model

        return None

    def get_upstream_models(self, model: DbtModel) -> list[DbtModel]:
        """
        Get all models that this model depends on.

        Args:
            model: The model to get dependencies for.

        Returns:
            List of upstream DbtModel objects.
        """
        upstream = []
        for dep_id in model.depends_on:
            if dep_id.startswith("model."):
                dep_model = self.models.get(dep_id)
                if dep_model:
                    upstream.append(dep_model)
        return upstream

    def get_downstream_models(self, model: DbtModel) -> list[DbtModel]:
        """
        Get all models that depend on this model.

        Args:
            model: The model to get dependents for.

        Returns:
            List of downstream DbtModel objects.
        """
        downstream = []
        for other in self.models.values():
            if model.unique_id in other.depends_on:
                downstream.append(other)
        return downstream


def parse_manifest(path: Path | str) -> Manifest:
    """
    Parse a dbt manifest.json file.

    Args:
        path: Path to manifest.json file.

    Returns:
        Parsed Manifest object.

    Raises:
        FileNotFoundError: If manifest file doesn't exist.
        json.JSONDecodeError: If manifest is not valid JSON.
    """
    path = Path(path)

    if not path.exists():
        raise FileNotFoundError(
            f"Manifest file not found: {path}\n"
            "Run 'dbt compile' or 'dbt run' to generate it."
        )

    logger.debug(f"Parsing manifest: {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    manifest = Manifest(raw_data=data)

    # Parse metadata
    manifest.metadata = data.get("metadata", {})

    # Parse nodes (models, tests, etc.)
    nodes = data.get("nodes", {})

    for node_id, node_data in nodes.items():
        if node_id.startswith("model."):
            model = _parse_model(node_id, node_data)
            manifest.models[node_id] = model

    # Parse sources
    sources = data.get("sources", {})
    manifest.sources = sources

    logger.info(f"Parsed manifest with {len(manifest.models)} models")

    return manifest


def _parse_model(node_id: str, data: dict[str, Any]) -> DbtModel:
    """Parse a model node from manifest data."""
    # Get depends_on (only model dependencies)
    depends_on_data = data.get("depends_on", {})
    depends_on_nodes = depends_on_data.get("nodes", [])
    model_deps = [n for n in depends_on_nodes if n.startswith("model.")]

    # Parse columns
    columns = []
    columns_data = data.get("columns", {})
    for col_name, col_data in columns_data.items():
        column = DbtColumn(
            name=col_name,
            description=col_data.get("description", ""),
            data_type=col_data.get("data_type"),
            meta=col_data.get("meta", {}),
            tags=col_data.get("tags", []),
        )
        columns.append(column)

    # Get file path
    original_path = data.get("original_file_path")
    if original_path:
        original_path = Path(original_path)

    model = DbtModel(
        name=data.get("name", ""),
        unique_id=node_id,
        description=data.get("description", ""),
        database=data.get("database", ""),
        schema_name=data.get("schema", ""),
        alias=data.get("alias", ""),
        columns=columns,
        tags=data.get("tags", []),
        meta=data.get("meta", {}),
        depends_on=model_deps,
        original_file_path=original_path,
        raw_sql=data.get("raw_code", data.get("raw_sql", "")),
        config=data.get("config", {}),
    )

    return model
