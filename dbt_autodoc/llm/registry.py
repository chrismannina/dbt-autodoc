"""LLM provider registry."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from dbt_autodoc.config.schema import LLMConfig
    from dbt_autodoc.llm.base import LLMProvider


def get_provider(config: "LLMConfig") -> "LLMProvider":
    """
    Get an LLM provider instance for the given configuration.

    Args:
        config: LLM configuration.

    Returns:
        Configured provider instance.

    Raises:
        ValueError: If provider type is not supported.
    """
    provider_type = config.provider

    if provider_type == "openai":
        from dbt_autodoc.llm.providers.openai import OpenAIProvider

        return OpenAIProvider(
            api_key=config.openai.api_key,
            model=config.openai.model,
            organization=config.openai.organization,
            temperature=config.temperature,
            max_tokens=config.max_tokens,
            rate_limit_config=config.rate_limit,
        )

    elif provider_type == "azure_openai":
        from dbt_autodoc.llm.providers.azure_openai import AzureOpenAIProvider

        return AzureOpenAIProvider(
            endpoint=config.azure_openai.endpoint,
            deployment=config.azure_openai.deployment,
            api_version=config.azure_openai.api_version,
            api_key=config.azure_openai.api_key,
            authentication=config.azure_openai.authentication,
            temperature=config.temperature,
            max_tokens=config.max_tokens,
            rate_limit_config=config.rate_limit,
        )

    else:
        raise ValueError(f"Unsupported LLM provider: {provider_type}")
