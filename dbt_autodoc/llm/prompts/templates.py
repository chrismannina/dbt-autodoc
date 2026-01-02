"""Jinja2 prompt templates for documentation generation."""

from __future__ import annotations

from jinja2 import Environment, BaseLoader

# System prompt for documentation generation
SYSTEM_PROMPT = """\
You are a data documentation expert helping to generate high-quality dbt model documentation.

Your task is to:
1. Analyze the provided model information, including column profiles and upstream context
2. Generate clear, concise descriptions that explain the purpose and meaning of each column
3. Suggest appropriate dbt tests based on the data characteristics

Guidelines:
- Write descriptions in plain English, avoiding jargon unless necessary
- Focus on what the data represents, not how it's implemented
- Consider the business context when describing columns
- Be specific about data types, ranges, and allowed values when relevant
- For tests, only suggest tests that make sense for the data characteristics
"""

# Template for generating model documentation
MODEL_DOC_TEMPLATE = """\
Generate documentation for the following dbt model.

## Model Information
- **Model Name**: {{ model.name }}
- **Database**: {{ model.database }}
- **Schema**: {{ model.schema_name }}
- **Table**: {{ model.table_name }}
{% if model.description %}
- **Existing Description**: {{ model.description }}
{% endif %}
{% if model.tags %}
- **Tags**: {{ model.tags | join(', ') }}
{% endif %}

## SQL Definition
```sql
{{ model.raw_sql[:2000] }}{% if model.raw_sql | length > 2000 %}...{% endif %}
```

{% if upstream_context %}
## Upstream Models Context
{% for upstream in upstream_context %}
### {{ upstream.name }}
{{ upstream.description }}
{% if upstream.columns %}
Key columns: {{ upstream.columns[:5] | map(attribute='name') | join(', ') }}
{% endif %}
{% endfor %}
{% endif %}

## Column Profiles
{% for column in profile.columns %}
### {{ column.name }}
- **Data Type**: {{ column.data_type }}
- **Row Count**: {{ column.row_count | default(0) }}
- **Null Percentage**: {{ "%.1f" | format(column.null_percentage | default(0)) }}%
- **Unique Count**: {{ column.unique_count | default(0) }}
- **Unique Percentage**: {{ "%.1f" | format(column.unique_percentage | default(0)) }}%
{% if column.min_value is not none %}
- **Min Value**: {{ column.min_value }}
{% endif %}
{% if column.max_value is not none %}
- **Max Value**: {{ column.max_value }}
{% endif %}
{% if column.sample_values %}
- **Sample Values**: {{ column.sample_values[:5] | join(', ') }}
{% endif %}

{% endfor %}

## Instructions
Generate a JSON response with:
1. A clear, concise model description (1-3 sentences)
2. For each column:
   - A description explaining what the column represents
   - Suggested tests (choose from: unique, not_null, accepted_values, relationships)
   - Confidence score (0-1) for each suggestion

Consider these test suggestions:
- `unique`: For ID columns, primary keys, or columns where all values should be distinct
- `not_null`: For columns that should never be empty (< 1% nulls typically indicates required)
- `accepted_values`: For categorical columns with limited distinct values (< 20 unique values)
- `relationships`: For foreign key columns that reference other tables
"""

# Template for generating test suggestions
TEST_SUGGESTION_TEMPLATE = """\
Based on the column profile, suggest appropriate dbt tests.

## Column: {{ column.name }}
- **Data Type**: {{ column.data_type }}
- **Null Percentage**: {{ "%.1f" | format(column.null_percentage | default(0)) }}%
- **Unique Count**: {{ column.unique_count | default(0) }}
- **Unique Percentage**: {{ "%.1f" | format(column.unique_percentage | default(0)) }}%
{% if column.sample_values %}
- **Sample Values**: {{ column.sample_values | join(', ') }}
{% endif %}

## Available Tests
- unique: Value is unique across all rows
- not_null: Value is never null
- accepted_values: Value is one of a specific set
- relationships: Value exists in another table

Suggest tests with confidence scores (0-1).
"""


class PromptTemplates:
    """Manages Jinja2 templates for prompt generation."""

    def __init__(self):
        """Initialize the template environment."""
        self._env = Environment(loader=BaseLoader())

        # Register templates
        self._templates = {
            "system": self._env.from_string(SYSTEM_PROMPT),
            "model_doc": self._env.from_string(MODEL_DOC_TEMPLATE),
            "test_suggestion": self._env.from_string(TEST_SUGGESTION_TEMPLATE),
        }

    def render_system_prompt(self) -> str:
        """Render the system prompt."""
        return self._templates["system"].render()

    def render_model_doc_prompt(
        self,
        model,
        profile,
        upstream_context: list | None = None,
    ) -> str:
        """
        Render the model documentation prompt.

        Args:
            model: DbtModel instance.
            profile: TableProfile instance.
            upstream_context: Optional list of upstream model info.

        Returns:
            Rendered prompt string.
        """
        return self._templates["model_doc"].render(
            model=model,
            profile=profile,
            upstream_context=upstream_context or [],
        )

    def render_test_suggestion_prompt(self, column) -> str:
        """
        Render the test suggestion prompt for a column.

        Args:
            column: ColumnProfile instance.

        Returns:
            Rendered prompt string.
        """
        return self._templates["test_suggestion"].render(column=column)


# Global template instance
templates = PromptTemplates()
