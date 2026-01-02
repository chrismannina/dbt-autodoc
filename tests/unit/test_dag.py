"""Tests for DAG construction and operations."""

from __future__ import annotations

from pathlib import Path

import pytest

from dbt_autodoc.dbt.dag import DAG, build_dag
from dbt_autodoc.dbt.manifest import parse_manifest
from dbt_autodoc.dbt.models import DbtModel


class TestDAG:
    """Tests for DAG operations."""

    @pytest.fixture
    def dag(self, sample_manifest_file: Path) -> DAG:
        """Create a DAG from sample manifest."""
        manifest = parse_manifest(sample_manifest_file)
        return build_dag(manifest)

    def test_build_dag(self, dag: DAG):
        """Test DAG construction."""
        assert len(dag) == 2

    def test_topological_sort(self, dag: DAG):
        """Test topological sorting."""
        sorted_ids = dag.topological_sort()

        # stg_customers should come before customers
        stg_idx = next(
            i for i, id in enumerate(sorted_ids)
            if "stg_customers" in id
        )
        cust_idx = next(
            i for i, id in enumerate(sorted_ids)
            if id.endswith(".customers")
        )

        assert stg_idx < cust_idx

    def test_get_processing_levels(self, dag: DAG):
        """Test getting processing levels."""
        levels = dag.get_processing_levels()

        assert len(levels) == 2  # Two levels: stg_customers, then customers
        assert len(levels[0]) == 1  # stg_customers
        assert len(levels[1]) == 1  # customers

    def test_get_upstream(self, dag: DAG):
        """Test getting upstream models."""
        customers_id = "model.test_project.customers"
        upstream = dag.get_upstream(customers_id)

        assert len(upstream) == 1
        assert "stg_customers" in list(upstream)[0]

    def test_get_downstream(self, dag: DAG):
        """Test getting downstream models."""
        stg_id = "model.test_project.stg_customers"
        downstream = dag.get_downstream(stg_id)

        assert len(downstream) == 1
        assert "customers" in list(downstream)[0]

    def test_select_models_all(self, dag: DAG):
        """Test selecting all models."""
        selected = dag.select_models()
        assert len(selected) == 2

    def test_select_models_by_pattern(self, dag: DAG):
        """Test selecting models by pattern."""
        selected = dag.select_models(include_patterns=["stg_*"])
        assert len(selected) == 1
        assert "stg_customers" in list(selected)[0]

    def test_select_models_exclude(self, dag: DAG):
        """Test excluding models."""
        selected = dag.select_models(exclude_patterns=["stg_*"])
        assert len(selected) == 1
        assert "customers" in list(selected)[0]

    def test_iteration(self, dag: DAG):
        """Test iterating over DAG."""
        models = list(dag)
        assert len(models) == 2
        assert all(isinstance(m, DbtModel) for m in models)
