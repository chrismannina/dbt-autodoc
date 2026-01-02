"""Vector store integration for semantic context retrieval."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dbt_autodoc.utils.logging import get_logger

logger = get_logger("context.vector_store")


@dataclass
class Document:
    """A document stored in the vector store."""

    id: str
    content: str
    metadata: dict[str, Any]
    embedding: list[float] | None = None


@dataclass
class SearchResult:
    """A search result from the vector store."""

    document: Document
    score: float


class VectorStore:
    """ChromaDB-based vector store for model documentation."""

    def __init__(
        self,
        persist_directory: Path | str,
        collection_name: str = "dbt_autodoc",
    ):
        """
        Initialize the vector store.

        Args:
            persist_directory: Directory for persistence.
            collection_name: Name of the collection.
        """
        self.persist_directory = Path(persist_directory)
        self.collection_name = collection_name
        self._client = None
        self._collection = None

    def _ensure_initialized(self) -> None:
        """Ensure ChromaDB is initialized."""
        if self._client is not None:
            return

        try:
            import chromadb
            from chromadb.config import Settings

            self.persist_directory.mkdir(parents=True, exist_ok=True)

            self._client = chromadb.PersistentClient(
                path=str(self.persist_directory),
                settings=Settings(anonymized_telemetry=False),
            )

            self._collection = self._client.get_or_create_collection(
                name=self.collection_name,
                metadata={"hnsw:space": "cosine"},
            )

            logger.debug(f"Initialized vector store at {self.persist_directory}")

        except ImportError:
            raise ImportError(
                "chromadb is required for vector store. "
                "Install with: pip install chromadb"
            )

    def add_document(
        self,
        doc_id: str,
        content: str,
        metadata: dict[str, Any] | None = None,
        embedding: list[float] | None = None,
    ) -> None:
        """
        Add a document to the vector store.

        Args:
            doc_id: Unique document ID.
            content: Document content.
            metadata: Optional metadata.
            embedding: Optional pre-computed embedding.
        """
        self._ensure_initialized()

        kwargs: dict[str, Any] = {
            "ids": [doc_id],
            "documents": [content],
        }

        if metadata:
            kwargs["metadatas"] = [metadata]

        if embedding:
            kwargs["embeddings"] = [embedding]

        self._collection.upsert(**kwargs)

    def add_documents(
        self,
        documents: list[Document],
    ) -> None:
        """
        Add multiple documents to the vector store.

        Args:
            documents: List of documents to add.
        """
        self._ensure_initialized()

        if not documents:
            return

        ids = [doc.id for doc in documents]
        contents = [doc.content for doc in documents]
        metadatas = [doc.metadata for doc in documents]

        kwargs: dict[str, Any] = {
            "ids": ids,
            "documents": contents,
            "metadatas": metadatas,
        }

        embeddings = [doc.embedding for doc in documents if doc.embedding]
        if len(embeddings) == len(documents):
            kwargs["embeddings"] = embeddings

        self._collection.upsert(**kwargs)

    def search(
        self,
        query: str,
        n_results: int = 5,
        where: dict[str, Any] | None = None,
    ) -> list[SearchResult]:
        """
        Search for similar documents.

        Args:
            query: Search query.
            n_results: Number of results to return.
            where: Optional filter conditions.

        Returns:
            List of search results.
        """
        self._ensure_initialized()

        kwargs: dict[str, Any] = {
            "query_texts": [query],
            "n_results": n_results,
        }

        if where:
            kwargs["where"] = where

        results = self._collection.query(**kwargs)

        search_results = []
        if results and results["ids"] and results["ids"][0]:
            for i, doc_id in enumerate(results["ids"][0]):
                doc = Document(
                    id=doc_id,
                    content=results["documents"][0][i] if results["documents"] else "",
                    metadata=results["metadatas"][0][i] if results["metadatas"] else {},
                )
                score = results["distances"][0][i] if results["distances"] else 0.0
                # Convert distance to similarity (ChromaDB returns distances)
                similarity = 1 - score
                search_results.append(SearchResult(document=doc, score=similarity))

        return search_results

    def search_by_embedding(
        self,
        embedding: list[float],
        n_results: int = 5,
        where: dict[str, Any] | None = None,
    ) -> list[SearchResult]:
        """
        Search for similar documents using an embedding.

        Args:
            embedding: Query embedding.
            n_results: Number of results to return.
            where: Optional filter conditions.

        Returns:
            List of search results.
        """
        self._ensure_initialized()

        kwargs: dict[str, Any] = {
            "query_embeddings": [embedding],
            "n_results": n_results,
        }

        if where:
            kwargs["where"] = where

        results = self._collection.query(**kwargs)

        search_results = []
        if results and results["ids"] and results["ids"][0]:
            for i, doc_id in enumerate(results["ids"][0]):
                doc = Document(
                    id=doc_id,
                    content=results["documents"][0][i] if results["documents"] else "",
                    metadata=results["metadatas"][0][i] if results["metadatas"] else {},
                )
                score = results["distances"][0][i] if results["distances"] else 0.0
                similarity = 1 - score
                search_results.append(SearchResult(document=doc, score=similarity))

        return search_results

    def get_document(self, doc_id: str) -> Document | None:
        """
        Get a document by ID.

        Args:
            doc_id: Document ID.

        Returns:
            Document if found, None otherwise.
        """
        self._ensure_initialized()

        results = self._collection.get(ids=[doc_id])

        if results and results["ids"]:
            return Document(
                id=doc_id,
                content=results["documents"][0] if results["documents"] else "",
                metadata=results["metadatas"][0] if results["metadatas"] else {},
            )

        return None

    def delete_document(self, doc_id: str) -> None:
        """
        Delete a document by ID.

        Args:
            doc_id: Document ID to delete.
        """
        self._ensure_initialized()
        self._collection.delete(ids=[doc_id])

    def clear(self) -> None:
        """Clear all documents from the collection."""
        self._ensure_initialized()
        self._client.delete_collection(self.collection_name)
        self._collection = self._client.create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def count(self) -> int:
        """Get the number of documents in the store."""
        self._ensure_initialized()
        return self._collection.count()
