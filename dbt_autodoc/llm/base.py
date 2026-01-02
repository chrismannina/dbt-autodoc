"""Base protocol for LLM providers."""

from __future__ import annotations

from abc import abstractmethod
from dataclasses import dataclass, field
from typing import Any, Protocol, Type, runtime_checkable

from pydantic import BaseModel


@dataclass
class GeneratedDocumentation:
    """Generated documentation for a model."""

    model_name: str
    model_description: str = ""
    columns: dict[str, str] = field(default_factory=dict)  # column_name -> description
    suggested_tests: list[dict[str, Any]] = field(default_factory=list)
    confidence: float = 0.0
    tokens_used: int = 0


class ColumnDocumentation(BaseModel):
    """Pydantic model for structured column documentation output."""

    name: str
    description: str
    suggested_tests: list[str] = []
    confidence: float = 1.0


class ModelDocumentation(BaseModel):
    """Pydantic model for structured model documentation output."""

    description: str
    columns: list[ColumnDocumentation]
    model_tests: list[str] = []


@runtime_checkable
class LLMProvider(Protocol):
    """Protocol defining the interface for LLM providers."""

    @abstractmethod
    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 2000,
    ) -> str:
        """
        Generate a text completion.

        Args:
            prompt: User prompt.
            system_prompt: Optional system prompt.
            temperature: Generation temperature (0-2).
            max_tokens: Maximum tokens to generate.

        Returns:
            Generated text.
        """
        ...

    @abstractmethod
    async def generate_structured(
        self,
        prompt: str,
        response_model: Type[BaseModel],
        system_prompt: str | None = None,
        temperature: float = 0.3,
    ) -> BaseModel:
        """
        Generate structured output using JSON mode.

        Args:
            prompt: User prompt.
            response_model: Pydantic model for response validation.
            system_prompt: Optional system prompt.
            temperature: Generation temperature.

        Returns:
            Validated response model instance.
        """
        ...

    @abstractmethod
    def count_tokens(self, text: str) -> int:
        """
        Count tokens in text.

        Args:
            text: Text to count tokens for.

        Returns:
            Number of tokens.
        """
        ...

    @property
    @abstractmethod
    def max_context_tokens(self) -> int:
        """Maximum context window size."""
        ...

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Name of the model being used."""
        ...
