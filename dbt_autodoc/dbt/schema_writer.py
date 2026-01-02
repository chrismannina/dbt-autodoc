"""YAML schema file writer for dbt documentation."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from dbt_autodoc.config.schema import Config
from dbt_autodoc.dbt.models import DbtModel
from dbt_autodoc.utils.logging import get_logger

logger = get_logger("dbt.schema_writer")


class SchemaWriter:
    """Writes dbt schema YAML files with merge support."""

    def __init__(self, config: Config):
        """
        Initialize the schema writer.

        Args:
            config: Application configuration.
        """
        self.config = config
        self.yaml = YAML()
        self.yaml.preserve_quotes = True
        self.yaml.default_flow_style = False
        self.yaml.indent(mapping=2, sequence=2, offset=2)

    def write(
        self,
        models: dict[str, DbtModel],
        project_dir: Path,
    ) -> list[Path]:
        """
        Write schema files for the given models.

        Args:
            models: Dictionary of model unique_id -> DbtModel.
            project_dir: dbt project root directory.

        Returns:
            List of written file paths.
        """
        output_config = self.config.output
        strategy = output_config.file_strategy
        output_dir = project_dir / output_config.directory

        written_files: list[Path] = []

        if strategy == "single":
            # All models in one file
            file_path = output_dir / "schema.yml"
            self._write_models_to_file(list(models.values()), file_path)
            written_files.append(file_path)

        elif strategy == "per_directory":
            # Group models by directory
            groups = self._group_by_directory(models)
            for dir_path, dir_models in groups.items():
                file_path = project_dir / dir_path / "schema.yml"
                self._write_models_to_file(dir_models, file_path)
                written_files.append(file_path)

        else:  # per_model
            # Each model gets its own file
            for model in models.values():
                if model.original_file_path:
                    dir_path = model.original_file_path.parent
                else:
                    dir_path = output_dir

                file_path = project_dir / dir_path / f"_{model.name}.yml"
                self._write_models_to_file([model], file_path)
                written_files.append(file_path)

        return written_files

    def _group_by_directory(
        self,
        models: dict[str, DbtModel],
    ) -> dict[Path, list[DbtModel]]:
        """Group models by their directory."""
        groups: dict[Path, list[DbtModel]] = defaultdict(list)

        for model in models.values():
            if model.original_file_path:
                dir_path = model.original_file_path.parent
            else:
                dir_path = Path(self.config.output.directory)

            groups[dir_path].append(model)

        return dict(groups)

    def _write_models_to_file(
        self,
        models: list[DbtModel],
        file_path: Path,
    ) -> None:
        """Write models to a schema file, merging with existing content."""
        # Ensure directory exists
        file_path.parent.mkdir(parents=True, exist_ok=True)

        # Load existing content if file exists
        existing: CommentedMap | None = None
        if file_path.exists():
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    existing = self.yaml.load(f)
            except Exception as e:
                logger.warning(f"Could not parse existing file {file_path}: {e}")
                existing = None

        # Build new schema
        schema = self._build_schema(models, existing)

        # Write file
        with open(file_path, "w", encoding="utf-8") as f:
            self.yaml.dump(schema, f)

        logger.debug(f"Wrote schema file: {file_path}")

    def _build_schema(
        self,
        models: list[DbtModel],
        existing: CommentedMap | None,
    ) -> CommentedMap:
        """Build a schema dictionary, merging with existing content."""
        output_config = self.config.output

        # Start with existing or new schema
        if existing:
            schema = existing
        else:
            schema = CommentedMap()
            schema["version"] = 2

        # Ensure models list exists
        if "models" not in schema:
            schema["models"] = CommentedSeq()

        # Build lookup of existing models
        existing_models: dict[str, CommentedMap] = {}
        for i, model_data in enumerate(schema.get("models", [])):
            if isinstance(model_data, dict) and "name" in model_data:
                existing_models[model_data["name"]] = model_data

        # Process each model
        for model in models:
            model_data = self._build_model_data(
                model,
                existing_models.get(model.name),
            )

            if model.name in existing_models:
                # Update existing model in place
                idx = next(
                    i
                    for i, m in enumerate(schema["models"])
                    if m.get("name") == model.name
                )
                schema["models"][idx] = model_data
            else:
                # Add new model
                schema["models"].append(model_data)

        return schema

    def _build_model_data(
        self,
        model: DbtModel,
        existing: CommentedMap | None,
    ) -> CommentedMap:
        """Build model data, optionally merging with existing."""
        output_config = self.config.output

        data = CommentedMap()
        data["name"] = model.name

        # Handle description
        if model.description:
            if existing and not output_config.overwrite_descriptions:
                # Keep existing description if present and not overwriting
                existing_desc = existing.get("description", "")
                data["description"] = existing_desc if existing_desc else model.description
            else:
                data["description"] = model.description

        # Build columns
        if model.columns:
            existing_columns: dict[str, Any] = {}
            if existing and "columns" in existing:
                for col in existing.get("columns", []):
                    if isinstance(col, dict) and "name" in col:
                        existing_columns[col["name"]] = col

            columns = CommentedSeq()
            for column in model.columns:
                col_data = self._build_column_data(
                    column,
                    existing_columns.get(column.name),
                )
                columns.append(col_data)

            data["columns"] = columns

        # Preserve custom fields from existing
        if existing and output_config.preserve_custom_fields:
            known_fields = {"name", "description", "columns", "tests", "meta", "tags", "config"}
            for key, value in existing.items():
                if key not in known_fields:
                    data[key] = value

        # Add tests at model level
        if model.tests:
            tests = CommentedSeq()
            for test in model.tests:
                tests.append(test.to_yaml())
            data["tests"] = tests

        # Add meta
        if model.meta:
            data["meta"] = model.meta

        # Add tags
        if model.tags:
            data["tags"] = model.tags

        return data

    def _build_column_data(
        self,
        column,
        existing: dict | None,
    ) -> CommentedMap:
        """Build column data, optionally merging with existing."""
        output_config = self.config.output

        data = CommentedMap()
        data["name"] = column.name

        # Handle description
        if column.description:
            if existing and not output_config.overwrite_descriptions:
                existing_desc = existing.get("description", "")
                data["description"] = existing_desc if existing_desc else column.description
            else:
                data["description"] = column.description

        # Add data_type if present
        if column.data_type:
            data["data_type"] = column.data_type

        # Add tests
        if column.tests:
            tests = CommentedSeq()
            for test in column.tests:
                tests.append(test.to_yaml())
            data["tests"] = tests

        # Preserve custom fields from existing
        if existing and output_config.preserve_custom_fields:
            known_fields = {"name", "description", "data_type", "tests", "meta", "tags"}
            for key, value in existing.items():
                if key not in known_fields:
                    data[key] = value

        # Add meta
        if column.meta:
            data["meta"] = column.meta

        # Add tags
        if column.tags:
            data["tags"] = column.tags

        return data
