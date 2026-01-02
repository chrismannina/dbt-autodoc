"""Tests for dbt manifest parsing."""

from __future__ import annotations

from pathlib import Path

import pytest

from dbt_autodoc.dbt.manifest import Manifest, parse_manifest


class TestManifestParsing:
    """Tests for manifest.json parsing."""

    def test_parse_manifest(self, sample_manifest_file: Path):
        """Test parsing a valid manifest file."""
        manifest = parse_manifest(sample_manifest_file)

        assert isinstance(manifest, Manifest)
        assert len(manifest.models) == 2

    def test_manifest_model_count(self, sample_manifest_file: Path):
        """Test model count property."""
        manifest = parse_manifest(sample_manifest_file)
        assert manifest.model_count == 2

    def test_get_model_by_name(self, sample_manifest_file: Path):
        """Test retrieving a model by name."""
        manifest = parse_manifest(sample_manifest_file)

        model = manifest.get_model("stg_customers")
        assert model is not None
        assert model.name == "stg_customers"

    def test_get_model_by_unique_id(self, sample_manifest_file: Path):
        """Test retrieving a model by unique_id."""
        manifest = parse_manifest(sample_manifest_file)

        model = manifest.get_model("model.test_project.stg_customers")
        assert model is not None
        assert model.name == "stg_customers"

    def test_get_nonexistent_model(self, sample_manifest_file: Path):
        """Test getting a model that doesn't exist."""
        manifest = parse_manifest(sample_manifest_file)
        assert manifest.get_model("nonexistent") is None

    def test_model_properties(self, sample_manifest_file: Path):
        """Test that model properties are parsed correctly."""
        manifest = parse_manifest(sample_manifest_file)
        model = manifest.get_model("stg_customers")

        assert model.database == "test_db"
        assert model.schema_name == "staging"
        assert model.description == "Staged customer data"
        assert len(model.columns) == 2

    def test_model_dependencies(self, sample_manifest_file: Path):
        """Test that dependencies are parsed."""
        manifest = parse_manifest(sample_manifest_file)
        model = manifest.get_model("customers")

        assert "model.test_project.stg_customers" in model.depends_on

    def test_get_upstream_models(self, sample_manifest_file: Path):
        """Test getting upstream models."""
        manifest = parse_manifest(sample_manifest_file)
        model = manifest.get_model("customers")

        upstream = manifest.get_upstream_models(model)
        assert len(upstream) == 1
        assert upstream[0].name == "stg_customers"

    def test_get_downstream_models(self, sample_manifest_file: Path):
        """Test getting downstream models."""
        manifest = parse_manifest(sample_manifest_file)
        model = manifest.get_model("stg_customers")

        downstream = manifest.get_downstream_models(model)
        assert len(downstream) == 1
        assert downstream[0].name == "customers"

    def test_parse_missing_file(self, tmp_path: Path):
        """Test error when manifest doesn't exist."""
        with pytest.raises(FileNotFoundError, match="Manifest file not found"):
            parse_manifest(tmp_path / "nonexistent.json")
