"""OpenAI provider implementation."""

from __future__ import annotations

import json
from typing import Type

import tiktoken
from openai import AsyncOpenAI
from pydantic import BaseModel
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from dbt_autodoc.config.schema import RateLimitConfig
from dbt_autodoc.utils.logging import get_logger

logger = get_logger("llm.openai")

# Model context window sizes
MODEL_CONTEXT_SIZES = {
    "gpt-4o": 128000,
    "gpt-4o-mini": 128000,
    "gpt-4-turbo": 128000,
    "gpt-4": 8192,
    "gpt-3.5-turbo": 16385,
}


class OpenAIProvider:
    """OpenAI API provider implementation."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o",
        organization: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 2000,
        rate_limit_config: RateLimitConfig | None = None,
    ):
        """
        Initialize the OpenAI provider.

        Args:
            api_key: OpenAI API key.
            model: Model name (e.g., gpt-4o).
            organization: Optional organization ID.
            temperature: Default generation temperature.
            max_tokens: Default max tokens.
            rate_limit_config: Rate limiting configuration.
        """
        self._api_key = api_key
        self._model = model
        self._organization = organization
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._rate_limit = rate_limit_config or RateLimitConfig()

        self._client = AsyncOpenAI(
            api_key=api_key,
            organization=organization,
        )

        # Initialize tokenizer
        try:
            self._tokenizer = tiktoken.encoding_for_model(model)
        except KeyError:
            self._tokenizer = tiktoken.get_encoding("cl100k_base")

    @property
    def model_name(self) -> str:
        """Name of the model being used."""
        return self._model

    @property
    def max_context_tokens(self) -> int:
        """Maximum context window size."""
        return MODEL_CONTEXT_SIZES.get(self._model, 8192)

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
            "model": self._model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        if response_format:
            kwargs["response_format"] = response_format

        return await self._client.chat.completions.create(**kwargs)
