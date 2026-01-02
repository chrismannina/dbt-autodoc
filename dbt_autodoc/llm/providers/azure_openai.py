"""Azure OpenAI provider implementation."""

from __future__ import annotations

import json
from typing import Type

import tiktoken
from openai import AsyncAzureOpenAI
from pydantic import BaseModel
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from dbt_autodoc.config.schema import RateLimitConfig
from dbt_autodoc.utils.logging import get_logger

logger = get_logger("llm.azure_openai")


class AzureOpenAIProvider:
    """Azure OpenAI provider implementation."""

    def __init__(
        self,
        endpoint: str,
        deployment: str,
        api_version: str = "2024-02-01",
        api_key: str | None = None,
        authentication: str = "api_key",
        temperature: float = 0.3,
        max_tokens: int = 2000,
        rate_limit_config: RateLimitConfig | None = None,
    ):
        """
        Initialize the Azure OpenAI provider.

        Args:
            endpoint: Azure OpenAI endpoint URL.
            deployment: Deployment name.
            api_version: API version.
            api_key: API key for api_key authentication.
            authentication: Authentication method (api_key or azure_ad).
            temperature: Default generation temperature.
            max_tokens: Default max tokens.
            rate_limit_config: Rate limiting configuration.
        """
        self._endpoint = endpoint
        self._deployment = deployment
        self._api_version = api_version
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._rate_limit = rate_limit_config or RateLimitConfig()

        if authentication == "api_key":
            self._client = AsyncAzureOpenAI(
                api_key=api_key,
                api_version=api_version,
                azure_endpoint=endpoint,
            )
        else:
            # Azure AD authentication
            self._client = self._create_azure_ad_client()

        # Initialize tokenizer
        try:
            self._tokenizer = tiktoken.encoding_for_model("gpt-4o")
        except KeyError:
            self._tokenizer = tiktoken.get_encoding("cl100k_base")

    def _create_azure_ad_client(self) -> AsyncAzureOpenAI:
        """Create client with Azure AD authentication."""
        try:
            from azure.identity import DefaultAzureCredential, get_bearer_token_provider

            credential = DefaultAzureCredential()
            token_provider = get_bearer_token_provider(
                credential, "https://cognitiveservices.azure.com/.default"
            )

            return AsyncAzureOpenAI(
                azure_ad_token_provider=token_provider,
                api_version=self._api_version,
                azure_endpoint=self._endpoint,
            )
        except ImportError:
            raise ImportError(
                "azure-identity package required for Azure AD authentication. "
                "Install with: pip install azure-identity"
            )

    @property
    def model_name(self) -> str:
        """Name of the deployment being used."""
        return self._deployment

    @property
    def max_context_tokens(self) -> int:
        """Maximum context window size."""
        # Azure OpenAI deployments typically use GPT-4 class models
        return 128000

    def count_tokens(self, text: str) -> int:
        """Count tokens in text."""
        return len(self._tokenizer.encode(text))

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """Generate a text completion."""
        messages = []

        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})

        messages.append({"role": "user", "content": prompt})

        response = await self._call_api(
            messages=messages,
            temperature=temperature or self._temperature,
            max_tokens=max_tokens or self._max_tokens,
        )

        return response.choices[0].message.content or ""

    async def generate_structured(
        self,
        prompt: str,
        response_model: Type[BaseModel],
        system_prompt: str | None = None,
        temperature: float | None = None,
    ) -> BaseModel:
        """Generate structured output using JSON mode."""
        # Build JSON schema instruction
        schema = response_model.model_json_schema()
        schema_str = json.dumps(schema, indent=2)

        enhanced_system = (
            (system_prompt + "\n\n" if system_prompt else "")
            + f"You must respond with valid JSON matching this schema:\n{schema_str}\n"
            + "Respond ONLY with the JSON object, no additional text."
        )

        messages = [
            {"role": "system", "content": enhanced_system},
            {"role": "user", "content": prompt},
        ]

        response = await self._call_api(
            messages=messages,
            temperature=temperature or self._temperature,
            max_tokens=self._max_tokens,
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content or "{}"

        # Parse and validate response
        data = json.loads(content)
        return response_model.model_validate(data)

    @retry(
        retry=retry_if_exception_type((Exception,)),
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=1, min=1, max=60),
        before_sleep=lambda retry_state: logger.warning(
            f"Retrying API call (attempt {retry_state.attempt_number})"
        ),
    )
    async def _call_api(
        self,
        messages: list[dict],
        temperature: float,
        max_tokens: int,
        response_format: dict | None = None,
    ):
        """Make an API call with retry logic."""
        kwargs = {
            "model": self._deployment,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        if response_format:
            kwargs["response_format"] = response_format

        return await self._client.chat.completions.create(**kwargs)
