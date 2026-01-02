"""Token-aware prompt builder."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from dbt_autodoc.llm.prompts.templates import templates
from dbt_autodoc.utils.logging import get_logger

if TYPE_CHECKING:
    from dbt_autodoc.adapters.base import TableProfile
    from dbt_autodoc.dbt.models import DbtModel
    from dbt_autodoc.llm.base import LLMProvider

logger = get_logger("llm.prompts.builder")


@dataclass
class PromptContext:
    """Context for building prompts."""

    model: "DbtModel"
    profile: "TableProfile"
    upstream_models: list["DbtModel"] = field(default_factory=list)
    max_tokens: int = 4000


class PromptBuilder:
    """Builds prompts with token budget management."""

    def __init__(self, provider: "LLMProvider"):
        """
        Initialize the prompt builder.

        Args:
            provider: LLM provider for token counting.
        """
        self.provider = provider

    def build_documentation_prompt(
        self,
        context: PromptContext,
    ) -> tuple[str, str]:
        """
        Build a documentation generation prompt.

        Manages token budget to ensure prompt fits within context window.

        Args:
            context: Prompt context with model, profile, and upstream info.

        Returns:
            Tuple of (system_prompt, user_prompt).
        """
        system_prompt = templates.render_system_prompt()

        # Start with no upstream context
        user_prompt = templates.render_model_doc_prompt(
            model=context.model,
            profile=context.profile,
            upstream_context=None,
        )

        total_tokens = (
            self.provider.count_tokens(system_prompt)
            + self.provider.count_tokens(user_prompt)
        )

        # Reserve tokens for response
        response_reserve = 2000
        available_tokens = context.max_tokens - total_tokens - response_reserve

        # Try to add upstream context if we have room
        if available_tokens > 500 and context.upstream_models:
            upstream_context = self._build_upstream_context(
                context.upstream_models,
                available_tokens,
            )

            if upstream_context:
                user_prompt = templates.render_model_doc_prompt(
                    model=context.model,
                    profile=context.profile,
                    upstream_context=upstream_context,
                )

        # Log token usage
        final_tokens = (
            self.provider.count_tokens(system_prompt)
            + self.provider.count_tokens(user_prompt)
        )
        logger.debug(f"Prompt tokens: {final_tokens} (max: {context.max_tokens})")

        return system_prompt, user_prompt

    def _build_upstream_context(
        self,
        upstream_models: list["DbtModel"],
        max_tokens: int,
    ) -> list[dict]:
        """
        Build upstream context within token budget.

        Args:
            upstream_models: List of upstream models.
            max_tokens: Maximum tokens for context.

        Returns:
            List of context dictionaries.
        """
        context = []
        current_tokens = 0

        for model in upstream_models:
            model_context = {
                "name": model.name,
                "description": model.description or "No description available.",
                "columns": [
                    {"name": c.name, "description": c.description}
                    for c in model.columns[:10]  # Limit columns
                ],
            }

            # Estimate tokens
            context_str = str(model_context)
            tokens = self.provider.count_tokens(context_str)

            if current_tokens + tokens > max_tokens:
                break

            context.append(model_context)
            current_tokens += tokens

        return context

    def estimate_prompt_tokens(
        self,
        context: PromptContext,
    ) -> int:
        """
        Estimate tokens for a prompt without building it.

        Args:
            context: Prompt context.

        Returns:
            Estimated token count.
        """
        system_prompt = templates.render_system_prompt()
        user_prompt = templates.render_model_doc_prompt(
            model=context.model,
            profile=context.profile,
            upstream_context=None,
        )

        return (
            self.provider.count_tokens(system_prompt)
            + self.provider.count_tokens(user_prompt)
        )
