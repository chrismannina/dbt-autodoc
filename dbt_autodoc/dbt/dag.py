"""DAG construction and topological sorting for dbt models."""

from __future__ import annotations

import fnmatch
import re
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Iterator

from dbt_autodoc.dbt.manifest import Manifest
from dbt_autodoc.dbt.models import DbtModel
from dbt_autodoc.utils.logging import get_logger

logger = get_logger("dbt.dag")


@dataclass
class DAG:
    """Directed Acyclic Graph for dbt model dependencies."""

    models: dict[str, DbtModel] = field(default_factory=dict)
    edges: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    reverse_edges: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))

    def add_model(self, model: DbtModel) -> None:
        """Add a model to the DAG."""
        self.models[model.unique_id] = model

        # Add edges for dependencies
        for dep_id in model.depends_on:
            if dep_id.startswith("model."):
                # Edge from dependency to this model (upstream -> downstream)
                self.edges[dep_id].add(model.unique_id)
                # Reverse edge for traversal
                self.reverse_edges[model.unique_id].add(dep_id)

    def get_upstream(self, model_id: str, depth: int = -1) -> set[str]:
        """
        Get all upstream models (dependencies).

        Args:
            model_id: Model unique_id to get upstream for.
            depth: Maximum depth to traverse (-1 for unlimited).

        Returns:
            Set of upstream model unique_ids.
        """
        upstream = set()
        queue: deque[tuple[str, int]] = deque([(model_id, 0)])
        visited = {model_id}

        while queue:
            current_id, current_depth = queue.popleft()

            if depth >= 0 and current_depth >= depth:
                continue

            for dep_id in self.reverse_edges.get(current_id, set()):
                if dep_id not in visited:
                    visited.add(dep_id)
                    upstream.add(dep_id)
                    queue.append((dep_id, current_depth + 1))

        return upstream

    def get_downstream(self, model_id: str, depth: int = -1) -> set[str]:
        """
        Get all downstream models (dependents).

        Args:
            model_id: Model unique_id to get downstream for.
            depth: Maximum depth to traverse (-1 for unlimited).

        Returns:
            Set of downstream model unique_ids.
        """
        downstream = set()
        queue: deque[tuple[str, int]] = deque([(model_id, 0)])
        visited = {model_id}

        while queue:
            current_id, current_depth = queue.popleft()

            if depth >= 0 and current_depth >= depth:
                continue

            for dep_id in self.edges.get(current_id, set()):
                if dep_id not in visited:
                    visited.add(dep_id)
                    downstream.add(dep_id)
                    queue.append((dep_id, current_depth + 1))

        return downstream

    def get_processing_levels(self) -> list[list[str]]:
        """
        Get models organized by processing level (topological layers).

        Models at the same level have no dependencies on each other
        and can be processed in parallel.

        Returns:
            List of levels, each containing model unique_ids.
        """
        # Calculate in-degree for each node
        in_degree: dict[str, int] = {m: 0 for m in self.models}

        for model_id in self.models:
            for dep_id in self.reverse_edges.get(model_id, set()):
                if dep_id in self.models:
                    in_degree[model_id] += 1

        # Start with nodes that have no dependencies
        levels: list[list[str]] = []
        remaining = set(self.models.keys())

        while remaining:
            # Find all nodes with in-degree 0 among remaining
            level = [
                m
                for m in remaining
                if in_degree[m] == 0
            ]

            if not level:
                # Cycle detected - just add remaining nodes
                logger.warning("Cycle detected in DAG, adding remaining nodes")
                levels.append(list(remaining))
                break

            levels.append(level)

            # Remove processed nodes and update in-degrees
            for model_id in level:
                remaining.remove(model_id)
                for downstream_id in self.edges.get(model_id, set()):
                    if downstream_id in in_degree:
                        in_degree[downstream_id] -= 1

        return levels

    def topological_sort(self) -> list[str]:
        """
        Get models in topological order.

        Returns:
            List of model unique_ids in processing order.
        """
        levels = self.get_processing_levels()
        return [model_id for level in levels for model_id in level]

    def select_models(
        self,
        include_patterns: list[str] | None = None,
        exclude_patterns: list[str] | None = None,
        tags: list[str] | None = None,
    ) -> set[str]:
        """
        Select models based on patterns and tags.

        Args:
            include_patterns: Patterns to include (supports wildcards).
            exclude_patterns: Patterns to exclude.
            tags: Include models with these tags.

        Returns:
            Set of selected model unique_ids.
        """
        selected = set(self.models.keys())

        # Apply include patterns
        if include_patterns:
            filtered = set()
            for pattern in include_patterns:
                filtered.update(self._match_pattern(pattern))
            selected &= filtered

        # Apply exclude patterns
        if exclude_patterns:
            for pattern in exclude_patterns:
                selected -= self._match_pattern(pattern)

        # Apply tag filter
        if tags:
            tag_set = set(tags)
            selected = {
                m
                for m in selected
                if tag_set & set(self.models[m].tags)
            }

        return selected

    def _match_pattern(self, pattern: str) -> set[str]:
        """Match models against a pattern."""
        matched = set()

        # Handle special patterns
        if pattern.startswith("tag:"):
            tag = pattern[4:]
            for model_id, model in self.models.items():
                if tag in model.tags:
                    matched.add(model_id)
            return matched

        # Handle +/- modifiers for upstream/downstream
        include_upstream = pattern.startswith("+")
        include_downstream = pattern.endswith("+")
        clean_pattern = pattern.strip("+")

        # Match by model name using glob pattern
        for model_id, model in self.models.items():
            if fnmatch.fnmatch(model.name, clean_pattern):
                matched.add(model_id)
            # Also try matching against the path
            if model.original_file_path:
                path_str = str(model.original_file_path)
                if fnmatch.fnmatch(path_str, f"*{clean_pattern}*"):
                    matched.add(model_id)

        # Include upstream models
        if include_upstream:
            for model_id in list(matched):
                matched.update(self.get_upstream(model_id))

        # Include downstream models
        if include_downstream:
            for model_id in list(matched):
                matched.update(self.get_downstream(model_id))

        return matched

    def __iter__(self) -> Iterator[DbtModel]:
        """Iterate over models in topological order."""
        for model_id in self.topological_sort():
            yield self.models[model_id]

    def __len__(self) -> int:
        """Get the number of models."""
        return len(self.models)


def build_dag(manifest: Manifest) -> DAG:
    """
    Build a DAG from a parsed manifest.

    Args:
        manifest: Parsed dbt manifest.

    Returns:
        DAG object with all model dependencies.
    """
    dag = DAG()

    for model in manifest.models.values():
        dag.add_model(model)

    logger.debug(f"Built DAG with {len(dag)} models")

    return dag
