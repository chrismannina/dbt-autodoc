"""Embedding generation utilities."""

from __future__ import annotations

from typing import TYPE_CHECKING

import anyio
from openai import AsyncOpenAI

from dbt_autodoc.utils.logging import get_logger

if TYPE_CHECKING:
    from dbt_autodoc.config.schema import Config

logger = get_logger("context.embeddings")


class EmbeddingGenerator:
    """Generates embeddings using OpenAI's embedding API."""

    def __init__(
        self,
        api_key: str,
        model: str = "text-embedding-3-small",
        organization: str | None = None,
    ):
        """
        Initialize the embedding generator.

        Args:
            api_key: OpenAI API key.
            model: Embedding model name.
            organization: Optional organization ID.
        """
        self.model = model
        self._client = AsyncOpenAI(
            api_key=api_key,
            organization=organization,
        )

    async def generate(self, text: str) -> list[float]:
        """
        Generate an embedding for a single text.

        Args:
            text: Text to embed.

        Returns:
            Embedding vector.
        """
        response = await self._client.embeddings.create(
            input=text,
            model=self.model,
        )
        return response.data[0].embedding

    async def generate_batch(self, texts: list[str]) -> list[list[float]]:
        """
        Generate embeddings for multiple texts.

        Args:
            texts: List of texts to embed.

        Returns:
            List of embedding vectors.
        """
        if not texts:
            return []

        # OpenAI allows up to 2048 inputs per request
        batch_size = 2048
        all_embeddings = []

        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            response = await self._client.embeddings.create(
                input=batch,
                model=self.model,
            )
            all_embeddings.extend([item.embedding for item in response.data])

        return all_embeddings


class AzureEmbeddingGenerator:
    """Generates embeddings using Azure OpenAI's embedding API."""

    def __init__(
        self,
        endpoint: str,
        deployment: str,
        api_key: str | None = None,
        api_version: str = "2024-02-01",
        authentication: str = "api_key",
    ):
        """
        Initialize the Azure embedding generator.

        Args:
            endpoint: Azure OpenAI endpoint URL.
            deployment: Embedding deployment name.
            api_key: API key for api_key authentication.
            api_version: API version.
            authentication: Authentication method (api_key or azure_ad).
        """
        self.deployment = deployment

        if authentication == "api_key":
            from openai import AsyncAzureOpenAI

            self._client = AsyncAzureOpenAI(
                api_key=api_key,
                api_version=api_version,
                azure_endpoint=endpoint,
            )
        else:
            self._client = self._create_azure_ad_client(endpoint, api_version)

    def _create_azure_ad_client(self, endpoint: str, api_version: str):
        """Create client with Azure AD authentication."""
        try:
            from azure.identity import DefaultAzureCredential, get_bearer_token_provider
            from openai import AsyncAzureOpenAI

            credential = DefaultAzureCredential()
            token_provider = get_bearer_token_provider(
                credential, "https://cognitiveservices.azure.com/.default"
            )

            return AsyncAzureOpenAI(
                azure_ad_token_provider=token_provider,
                api_version=api_version,
                azure_endpoint=endpoint,
            )
        except ImportError:
            raise ImportError(
                "azure-identity package required for Azure AD authentication. "
                "Install with: pip install azure-identity"
            )

    async def generate(self, text: str) -> list[float]:
        """
        Generate an embedding for a single text.

        Args:
            text: Text to embed.

        Returns:
            Embedding vector.
        """
        response = await self._client.embeddings.create(
            input=text,
            model=self.deployment,
        )
        return response.data[0].embedding

    async def generate_batch(self, texts: list[str]) -> list[list[float]]:
        """
        Generate embeddings for multiple texts.

        Args:
            texts: List of texts to embed.

        Returns:
            List of embedding vectors.
        """
        if not texts:
            return []

        batch_size = 2048
        all_embeddings = []

        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            response = await self._client.embeddings.create(
                input=batch,
                model=self.deployment,
            )
            all_embeddings.extend([item.embedding for item in response.data])

        return all_embeddings


def get_embedding_generator(config: "Config"):
    """
    Get an embedding generator based on configuration.

    Args:
        config: Application configuration.

    Returns:
        EmbeddingGenerator or AzureEmbeddingGenerator instance.
    """
    if config.llm.provider == "openai":
        return EmbeddingGenerator(
            api_key=config.llm.openai.api_key,
            model=config.context.vector_store.embedding_model,
            organization=config.llm.openai.organization,
        )
    elif config.llm.provider == "azure_openai":
        # Use the same endpoint but with an embedding deployment
        return AzureEmbeddingGenerator(
            endpoint=config.llm.azure_openai.endpoint,
            deployment=config.context.vector_store.embedding_model,
            api_key=config.llm.azure_openai.api_key,
            api_version=config.llm.azure_openai.api_version,
            authentication=config.llm.azure_openai.authentication,
        )
    else:
        raise ValueError(f"Unsupported LLM provider: {config.llm.provider}")
