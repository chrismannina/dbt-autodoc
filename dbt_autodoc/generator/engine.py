"""Main documentation generation engine."""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from dbt_autodoc.adapters import get_adapter
from dbt_autodoc.adapters.base import TableProfile
from dbt_autodoc.dbt.models import DbtColumn, DbtModel, DbtTest
from dbt_autodoc.generator.models import ColumnDoc, GeneratedDoc, TestSuggestion
from dbt_autodoc.generator.parallel import ParallelProcessor
from dbt_autodoc.llm import get_provider
from dbt_autodoc.llm.base import ModelDocumentation
from dbt_autodoc.llm.prompts.builder import PromptBuilder, PromptContext
from dbt_autodoc.utils.logging import get_logger
from dbt_autodoc.utils.progress import create_progress

if TYPE_CHECKING:
    from dbt_autodoc.config.schema import Config
    from dbt_autodoc.dbt.dag import DAG
    from dbt_autodoc.dbt.manifest import Manifest

logger = get_logger("generator.engine")


class GenerationEngine:
    """Main orchestrator for documentation generation."""

    def __init__(self, config: "Config"):
        """
        Initialize the generation engine.

        Args:
            config: Application configuration.
        """
        self.config = config
        self._adapter = get_adapter(config.warehouse)
        self._llm_provider = get_provider(config.llm)
        self._prompt_builder = PromptBuilder(self._llm_provider)
        self._processor = ParallelProcessor(
            max_workers=config.processing.parallel.max_workers
        )

    async def profile_models(
        self,
        model_ids: set[str],
        manifest: "Manifest",
    ) -> dict[str, TableProfile]:
        """
        Profile selected models.

        Args:
            model_ids: Set of model unique_ids to profile.
            manifest: Parsed dbt manifest.

        Returns:
            Dictionary of model_id -> TableProfile.
        """
        profiles: dict[str, TableProfile] = {}

        # Filter to models that exist
        models_to_profile = [
            manifest.models[mid]
            for mid in model_ids
            if mid in manifest.models
        ]

        if not models_to_profile:
            return profiles

        async def profile_one(model: DbtModel) -> tuple[str, TableProfile]:
            """Profile a single model."""
            logger.debug(f"Profiling {model.name}")

            profile = await self._adapter.profile_table(
                schema=model.schema_name,
                table=model.table_name,
                sample_size=self.config.profiling.sample_size,
                sample_values_count=self.config.profiling.sample_values_count,
                exclude_patterns=self.config.profiling.exclude_columns,
            )

            # Update profile with model name
            profile.model_name = model.name

            return model.unique_id, profile

        # Process in parallel
        with create_progress() as progress:
            task = progress.add_task("Profiling models", total=len(models_to_profile))

            results = await self._processor.run_parallel(
                items=models_to_profile,
                func=profile_one,
                on_complete=lambda _: progress.advance(task),
            )

        for model_id, profile in results:
            profiles[model_id] = profile

        return profiles

    async def generate_documentation(
        self,
        profiles: dict[str, TableProfile],
        manifest: "Manifest",
        dag: "DAG",
    ) -> dict[str, DbtModel]:
        """
        Generate documentation for profiled models.

        Args:
            profiles: Dictionary of model_id -> TableProfile.
            manifest: Parsed dbt manifest.
            dag: Model dependency DAG.

        Returns:
            Dictionary of model_id -> DbtModel with generated docs.
        """
        documented_models: dict[str, DbtModel] = {}

        # Process models in topological order (levels)
        levels = dag.get_processing_levels()

        with create_progress() as progress:
            task = progress.add_task("Generating documentation", total=len(profiles))

            for level_idx, level in enumerate(levels):
                # Filter to models we have profiles for
                level_models = [mid for mid in level if mid in profiles]

                if not level_models:
                    continue

                logger.debug(f"Processing level {level_idx + 1} with {len(level_models)} models")

                # Generate docs for this level in parallel
                async def generate_one(model_id: str) -> tuple[str, DbtModel]:
                    model = manifest.models[model_id]
                    profile = profiles[model_id]

                    # Get upstream context from already-documented models
                    upstream_models = [
                        documented_models[uid].copy() if uid in documented_models
                        else manifest.models[uid]
                        for uid in dag.get_upstream(model_id, depth=self.config.context.max_upstream_depth)
                        if uid in manifest.models
                    ]

                    generated = await self._generate_model_doc(
                        model=model,
                        profile=profile,
                        upstream_models=upstream_models[:5],  # Limit upstream context
                    )

                    return model_id, generated

                results = await self._processor.run_parallel(
                    items=level_models,
                    func=generate_one,
                    on_complete=lambda _: progress.advance(task),
                )

                # Store results for downstream models to use
                for model_id, model in results:
                    documented_models[model_id] = model

        return documented_models

    async def _generate_model_doc(
        self,
        model: DbtModel,
        profile: TableProfile,
        upstream_models: list[DbtModel],
    ) -> DbtModel:
        """
        Generate documentation for a single model.

        Args:
            model: DbtModel to document.
            profile: Profile data for the model.
            upstream_models: List of upstream models for context.

        Returns:
            Updated DbtModel with generated documentation.
        """
        start_time = time.time()

        # Build prompt
        context = PromptContext(
            model=model,
            profile=profile,
            upstream_models=upstream_models,
            max_tokens=self._llm_provider.max_context_tokens,
        )

        system_prompt, user_prompt = self._prompt_builder.build_documentation_prompt(context)

        try:
            # Generate structured documentation
            doc_response = await self._llm_provider.generate_structured(
                prompt=user_prompt,
                response_model=ModelDocumentation,
                system_prompt=system_prompt,
                temperature=self.config.llm.temperature,
            )

            # Update model with generated content
            updated_model = self._apply_documentation(model, profile, doc_response)

        except Exception as e:
            logger.error(f"Failed to generate documentation for {model.name}: {e}")
            # Return model with basic profiling-based documentation
            updated_model = self._apply_fallback_documentation(model, profile)

        generation_time = time.time() - start_time
        logger.debug(f"Generated docs for {model.name} in {generation_time:.2f}s")

        return updated_model

    def _apply_documentation(
        self,
        model: DbtModel,
        profile: TableProfile,
        doc: ModelDocumentation,
    ) -> DbtModel:
        """Apply generated documentation to a model."""
        # Create a copy to avoid modifying the original
        updated = DbtModel(
            name=model.name,
            unique_id=model.unique_id,
            description=doc.description or model.description,
            database=model.database,
            schema_name=model.schema_name,
            alias=model.alias,
            columns=[],
            tests=model.tests.copy(),
            tags=model.tags.copy(),
            meta=model.meta.copy(),
            depends_on=model.depends_on.copy(),
            original_file_path=model.original_file_path,
            raw_sql=model.raw_sql,
            config=model.config.copy(),
        )

        # Build column lookup from profile
        profile_columns = {c.name.lower(): c for c in profile.columns}

        # Apply column documentation
        for col_doc in doc.columns:
            profile_col = profile_columns.get(col_doc.name.lower())

            column = DbtColumn(
                name=col_doc.name,
                description=col_doc.description,
                data_type=profile_col.data_type if profile_col else None,
                tests=[],
                meta={},
                tags=[],
            )

            # Add suggested tests
            for test_name in col_doc.suggested_tests:
                if test_name in ("unique", "not_null"):
                    column.tests.append(DbtTest(
                        name=test_name,
                        test_type=test_name,
                        column=col_doc.name,
                    ))
                elif test_name == "accepted_values" and profile_col:
                    # Get sample values as accepted values if few unique values
                    if profile_col.unique_count <= 20 and profile_col.sample_values:
                        column.tests.append(DbtTest(
                            name="accepted_values",
                            test_type="accepted_values",
                            column=col_doc.name,
                            config={"values": list(profile_col.sample_values)},
                        ))

            updated.columns.append(column)

        # Add any columns from profile that weren't in the LLM response
        for profile_col in profile.columns:
            if not any(c.name.lower() == profile_col.name.lower() for c in updated.columns):
                updated.columns.append(DbtColumn(
                    name=profile_col.name,
                    description="",
                    data_type=profile_col.data_type,
                ))

        return updated

    def _apply_fallback_documentation(
        self,
        model: DbtModel,
        profile: TableProfile,
    ) -> DbtModel:
        """Apply basic fallback documentation based on profiling."""
        updated = DbtModel(
            name=model.name,
            unique_id=model.unique_id,
            description=model.description,
            database=model.database,
            schema_name=model.schema_name,
            alias=model.alias,
            columns=[],
            tests=model.tests.copy(),
            tags=model.tags.copy(),
            meta=model.meta.copy(),
            depends_on=model.depends_on.copy(),
            original_file_path=model.original_file_path,
            raw_sql=model.raw_sql,
            config=model.config.copy(),
        )

        for profile_col in profile.columns:
            column = DbtColumn(
                name=profile_col.name,
                description="",
                data_type=profile_col.data_type,
                tests=[],
            )

            # Add tests based on heuristics
            if self._should_be_unique(profile_col):
                column.tests.append(DbtTest(
                    name="unique",
                    test_type="unique",
                    column=profile_col.name,
                ))

            if self._should_be_not_null(profile_col):
                column.tests.append(DbtTest(
                    name="not_null",
                    test_type="not_null",
                    column=profile_col.name,
                ))

            updated.columns.append(column)

        return updated

    def _should_be_unique(self, column) -> bool:
        """Determine if a column should have a unique test."""
        # Check if column name suggests it's an ID
        name_lower = column.name.lower()
        if name_lower.endswith("_id") or name_lower.endswith("_key") or name_lower == "id":
            if column.unique_percentage >= 99.9:
                return True
        return False

    def _should_be_not_null(self, column) -> bool:
        """Determine if a column should have a not_null test."""
        return column.null_percentage < 0.1
