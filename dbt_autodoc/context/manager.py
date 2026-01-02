"""Context manager for gathering and propagating documentation context."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from dbt_autodoc.context.embeddings import get_embedding_generator
from dbt_autodoc.context.vector_store import Document, VectorStore
from dbt_autodoc.utils.logging import get_logger

if TYPE_CHECKING:
    from dbt_autodoc.config.schema import Config
    from dbt_autodoc.dbt.dag import DAG
    from dbt_autodoc.dbt.manifest import Manifest
    from dbt_autodoc.dbt.models import DbtModel

logger = get_logger("context.manager")


class ContextManager:
    """
    Manages context propagation for documentation generation.

    Combines DAG-based upstream context with semantic search for
    cross-lineage context retrieval.
    """

    def __init__(self, config: "Config"):
        """
        Initialize the context manager.

        Args:
            config: Application configuration.
        """
        self.config = config
        self._vector_store: VectorStore | None = None
        self._embedding_generator = None

        if config.context.vector_store.enabled:
            self._vector_store = VectorStore(
                persist_directory=config.context.vector_store.persist_directory,
                collection_name="model_documentation",
            )
            self._embedding_generator = get_embedding_generator(config)

    async def get_context_for_model(
        self,
        model: "DbtModel",
        dag: "DAG",
        manifest: "Manifest",
        documented_models: dict[str, "DbtModel"] | None = None,
        max_tokens: int | None = None,
    ) -> list[dict]:
        """
        Get relevant context for documenting a model.

        Combines:
        1. Direct upstream models from the DAG
        2. Semantically similar models from the vector store

        Args:
            model: Model to get context for.
            dag: Model dependency DAG.
            manifest: Parsed dbt manifest.
            documented_models: Already documented models.
            max_tokens: Maximum tokens for context.

        Returns:
            List of context dictionaries.
        """
        context = []
        max_tokens = max_tokens or self.config.context.max_context_tokens
        documented_models = documented_models or {}

        # Get upstream context from DAG
        upstream_ids = dag.get_upstream(
            model.unique_id,
            depth=self.config.context.max_upstream_depth,
        )

        for upstream_id in list(upstream_ids)[:5]:  # Limit upstream context
            upstream_model = documented_models.get(upstream_id) or manifest.get_model(
                upstream_id
            )
            if upstream_model and upstream_model.description:
                context.append({
                    "name": upstream_model.name,
                    "relationship": "upstream",
                    "description": upstream_model.description,
                    "columns": [
                        {"name": c.name, "description": c.description}
                        for c in upstream_model.columns[:10]
                        if c.description
                    ],
                })

        # Get semantic context from vector store
        if self._vector_store and self._embedding_generator:
            try:
                semantic_context = await self._get_semantic_context(
                    model, exclude_ids=[model.unique_id] + list(upstream_ids)
                )
                context.extend(semantic_context)
            except Exception as e:
                logger.warning(f"Failed to get semantic context: {e}")

        return context

    async def _get_semantic_context(
        self,
        model: "DbtModel",
        exclude_ids: list[str],
        n_results: int = 3,
    ) -> list[dict]:
        """Get semantically similar models from vector store."""
        # Build a query from the model's SQL and column names
        query_parts = [model.name]
        if model.raw_sql:
            query_parts.append(model.raw_sql[:500])

        query = " ".join(query_parts)

        results = self._vector_store.search(
            query=query,
            n_results=n_results + len(exclude_ids),
        )

        context = []
        for result in results:
            if result.document.id in exclude_ids:
                continue

            if len(context) >= n_results:
                break

            try:
                metadata = result.document.metadata
                context.append({
                    "name": metadata.get("model_name", ""),
                    "relationship": "semantic",
                    "description": metadata.get("description", ""),
                    "score": result.score,
                })
            except Exception:
                continue

        return context

    async def store_model_documentation(
        self,
        model: "DbtModel",
    ) -> None:
        """
        Store a model's documentation in the vector store.

        Args:
            model: Documented model to store.
        """
        if not self._vector_store or not self._embedding_generator:
            return

        if not model.description:
            return

        try:
            # Build document content
            content_parts = [
                f"Model: {model.name}",
                f"Description: {model.description}",
            ]

            for column in model.columns[:20]:
                if column.description:
                    content_parts.append(f"Column {column.name}: {column.description}")

            content = "\n".join(content_parts)

            # Generate embedding
            embedding = await self._embedding_generator.generate(content)

            # Store in vector store
            self._vector_store.add_document(
                doc_id=model.unique_id,
                content=content,
                metadata={
                    "model_name": model.name,
                    "description": model.description,
                    "column_count": len(model.columns),
                    "tags": json.dumps(model.tags),
                },
                embedding=embedding,
            )

            logger.debug(f"Stored documentation for {model.name}")

        except Exception as e:
            logger.warning(f"Failed to store documentation for {model.name}: {e}")

    async def store_batch_documentation(
        self,
        models: list["DbtModel"],
    ) -> None:
        """
        Store multiple models' documentation in the vector store.

        Args:
            models: List of documented models to store.
        """
        if not self._vector_store or not self._embedding_generator:
            return

        # Filter to models with descriptions
        models_with_docs = [m for m in models if m.description]

        if not models_with_docs:
            return

        try:
            # Build document contents
            contents = []
            for model in models_with_docs:
                content_parts = [
                    f"Model: {model.name}",
                    f"Description: {model.description}",
                ]
                for column in model.columns[:20]:
                    if column.description:
                        content_parts.append(f"Column {column.name}: {column.description}")
                contents.append("\n".join(content_parts))

            # Generate embeddings in batch
            embeddings = await self._embedding_generator.generate_batch(contents)

            # Build documents
            documents = []
            for i, model in enumerate(models_with_docs):
                documents.append(Document(
                    id=model.unique_id,
                    content=contents[i],
                    metadata={
                        "model_name": model.name,
                        "description": model.description,
                        "column_count": len(model.columns),
                        "tags": json.dumps(model.tags),
                    },
                    embedding=embeddings[i] if i < len(embeddings) else None,
                ))

            # Store all documents
            self._vector_store.add_documents(documents)

            logger.debug(f"Stored documentation for {len(documents)} models")

        except Exception as e:
            logger.warning(f"Failed to store batch documentation: {e}")

    def get_stored_model_count(self) -> int:
        """Get the number of models stored in the vector store."""
        if not self._vector_store:
            return 0
        return self._vector_store.count()

    def clear_stored_context(self) -> None:
        """Clear all stored context from the vector store."""
        if self._vector_store:
            self._vector_store.clear()
            logger.info("Cleared vector store")
