"""Configuration schema definitions using Pydantic models."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class DbtConfig(BaseModel):
    """dbt project configuration."""

    project_dir: Path = Field(default=Path("."), description="Path to dbt project root")
    manifest_path: Path = Field(
        default=Path("target/manifest.json"),
        description="Path to manifest.json relative to project_dir",
    )
    profiles_dir: Path | None = Field(
        default=None, description="dbt profiles directory (optional)"
    )
    target: str | None = Field(default=None, description="dbt target name (optional)")


class MSSQLConfig(BaseModel):
    """MS SQL Server connection configuration."""

    host: str = Field(..., description="Database server hostname")
    port: int = Field(default=1433, description="Database server port")
    database: str = Field(..., description="Database name")
    schema_name: str = Field(default="dbo", alias="schema", description="Default schema")
    authentication: Literal["sql", "windows", "azure_ad"] = Field(
        default="sql", description="Authentication method"
    )
    username: str | None = Field(default=None, description="Username for SQL auth")
    password: str | None = Field(default=None, description="Password for SQL auth")
    driver: str = Field(
        default="ODBC Driver 18 for SQL Server", description="ODBC driver name"
    )
    encrypt: bool = Field(default=True, description="Enable encryption")
    trust_server_certificate: bool = Field(
        default=False, description="Trust server certificate"
    )
    connection_timeout: int = Field(default=30, description="Connection timeout in seconds")
    query_timeout: int = Field(default=300, description="Query timeout in seconds")

    @model_validator(mode="after")
    def validate_auth(self) -> MSSQLConfig:
        """Validate that credentials are provided for SQL auth."""
        if self.authentication == "sql":
            if not self.username or not self.password:
                raise ValueError("username and password required for SQL authentication")
        return self


class WarehouseConfig(BaseModel):
    """Data warehouse configuration."""

    type: Literal["mssql", "snowflake", "bigquery"] = Field(
        default="mssql", description="Warehouse type"
    )
    mssql: MSSQLConfig | None = Field(default=None, description="MS SQL Server config")

    @model_validator(mode="after")
    def validate_warehouse_config(self) -> WarehouseConfig:
        """Validate that the appropriate warehouse config is provided."""
        if self.type == "mssql" and self.mssql is None:
            raise ValueError("mssql configuration required when type is 'mssql'")
        return self


class RateLimitConfig(BaseModel):
    """Rate limiting configuration for LLM providers."""

    requests_per_minute: int = Field(default=60, ge=1, description="Max requests per minute")
    tokens_per_minute: int = Field(default=90000, ge=1, description="Max tokens per minute")
    retry_attempts: int = Field(default=5, ge=1, description="Number of retry attempts")
    retry_min_wait: float = Field(default=1.0, ge=0, description="Minimum retry wait in seconds")
    retry_max_wait: float = Field(default=60.0, ge=0, description="Maximum retry wait in seconds")


class OpenAIConfig(BaseModel):
    """OpenAI API configuration."""

    api_key: str = Field(..., description="OpenAI API key")
    model: str = Field(default="gpt-4o", description="Model name")
    organization: str | None = Field(default=None, description="Organization ID")


class AzureOpenAIConfig(BaseModel):
    """Azure OpenAI configuration."""

    endpoint: str = Field(..., description="Azure OpenAI endpoint URL")
    deployment: str = Field(..., description="Deployment name")
    api_version: str = Field(default="2024-02-01", description="API version")
    authentication: Literal["api_key", "azure_ad"] = Field(
        default="api_key", description="Authentication method"
    )
    api_key: str | None = Field(default=None, description="API key for api_key auth")

    @model_validator(mode="after")
    def validate_auth(self) -> AzureOpenAIConfig:
        """Validate that API key is provided for api_key auth."""
        if self.authentication == "api_key" and not self.api_key:
            raise ValueError("api_key required when authentication is 'api_key'")
        return self


class LLMConfig(BaseModel):
    """LLM provider configuration."""

    provider: Literal["openai", "azure_openai"] = Field(
        default="openai", description="LLM provider"
    )
    openai: OpenAIConfig | None = Field(default=None, description="OpenAI config")
    azure_openai: AzureOpenAIConfig | None = Field(
        default=None, description="Azure OpenAI config"
    )
    temperature: float = Field(default=0.3, ge=0, le=2, description="Generation temperature")
    max_tokens: int = Field(default=2000, ge=1, description="Max tokens for generation")
    rate_limit: RateLimitConfig = Field(
        default_factory=RateLimitConfig, description="Rate limiting config"
    )

    @model_validator(mode="after")
    def validate_provider_config(self) -> LLMConfig:
        """Validate that the appropriate provider config is provided."""
        if self.provider == "openai" and self.openai is None:
            raise ValueError("openai configuration required when provider is 'openai'")
        if self.provider == "azure_openai" and self.azure_openai is None:
            raise ValueError("azure_openai configuration required when provider is 'azure_openai'")
        return self


class ProfilingConfig(BaseModel):
    """Data profiling configuration."""

    enabled: bool = Field(default=True, description="Enable data profiling")
    sample_size: int = Field(default=10000, ge=1, description="Rows to sample for profiling")
    sample_values_count: int = Field(default=5, ge=1, description="Number of example values")
    exclude_columns: list[str] = Field(
        default_factory=lambda: [
            r".*_password$",
            r".*_secret$",
            r".*_token$",
            r"^ssn$",
            r"^credit_card.*",
        ],
        description="Regex patterns for columns to exclude",
    )

    @field_validator("exclude_columns", mode="after")
    @classmethod
    def validate_patterns(cls, v: list[str]) -> list[str]:
        """Validate that exclude patterns are valid regex."""
        for pattern in v:
            try:
                re.compile(pattern)
            except re.error as e:
                raise ValueError(f"Invalid regex pattern '{pattern}': {e}")
        return v


class VectorStoreConfig(BaseModel):
    """Vector store configuration for context propagation."""

    enabled: bool = Field(default=True, description="Enable vector store")
    provider: Literal["chromadb", "faiss"] = Field(
        default="chromadb", description="Vector store provider"
    )
    persist_directory: Path = Field(
        default=Path(".dbt_autodoc/vectorstore"),
        description="Directory for vector store persistence",
    )
    embedding_model: str = Field(
        default="text-embedding-3-small", description="Embedding model name"
    )


class ContextConfig(BaseModel):
    """Context propagation configuration."""

    enabled: bool = Field(default=True, description="Enable context propagation")
    max_upstream_depth: int = Field(default=2, ge=0, description="Max upstream DAG depth")
    max_context_tokens: int = Field(
        default=2000, ge=0, description="Max tokens for context in prompts"
    )
    vector_store: VectorStoreConfig = Field(
        default_factory=VectorStoreConfig, description="Vector store config"
    )


class ParallelConfig(BaseModel):
    """Parallel processing configuration."""

    enabled: bool = Field(default=True, description="Enable parallel processing")
    max_workers: int = Field(default=4, ge=1, description="Number of parallel workers")


class IncrementalConfig(BaseModel):
    """Incremental processing configuration."""

    enabled: bool = Field(default=True, description="Enable incremental processing")
    cache_dir: Path = Field(
        default=Path(".dbt_autodoc/cache"), description="Cache directory"
    )


class ProcessingConfig(BaseModel):
    """Processing configuration."""

    parallel: ParallelConfig = Field(
        default_factory=ParallelConfig, description="Parallel processing config"
    )
    incremental: IncrementalConfig = Field(
        default_factory=IncrementalConfig, description="Incremental processing config"
    )
    select: list[str] = Field(default_factory=list, description="Model patterns to include")
    exclude: list[str] = Field(default_factory=list, description="Model patterns to exclude")


class TestsConfig(BaseModel):
    """Test generation configuration."""

    enabled: bool = Field(default=True, description="Enable test generation")
    include: list[str] = Field(
        default_factory=lambda: ["unique", "not_null", "accepted_values", "relationships"],
        description="Test types to include",
    )
    confidence_threshold: float = Field(
        default=0.7, ge=0, le=1, description="Confidence threshold for test suggestions"
    )


class OutputConfig(BaseModel):
    """Output configuration."""

    format: Literal["yaml", "json"] = Field(default="yaml", description="Output format")
    directory: Path = Field(default=Path("models"), description="Output directory")
    file_strategy: Literal["per_model", "per_directory", "single"] = Field(
        default="per_directory", description="File naming strategy"
    )
    preserve_custom_fields: bool = Field(
        default=True, description="Preserve custom fields when merging"
    )
    overwrite_descriptions: bool = Field(
        default=False, description="Overwrite existing descriptions"
    )
    tests: TestsConfig = Field(default_factory=TestsConfig, description="Test generation config")


class LoggingConfig(BaseModel):
    """Logging configuration."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO", description="Log level"
    )
    format: Literal["text", "json"] = Field(default="text", description="Log format")
    file: Path | None = Field(default=None, description="Log file path")


class Config(BaseModel):
    """Root configuration model."""

    version: int = Field(default=1, description="Config schema version")
    dbt: DbtConfig = Field(default_factory=DbtConfig, description="dbt configuration")
    warehouse: WarehouseConfig = Field(
        default_factory=WarehouseConfig, description="Warehouse configuration"
    )
    llm: LLMConfig = Field(default_factory=LLMConfig, description="LLM configuration")
    profiling: ProfilingConfig = Field(
        default_factory=ProfilingConfig, description="Profiling configuration"
    )
    context: ContextConfig = Field(
        default_factory=ContextConfig, description="Context configuration"
    )
    processing: ProcessingConfig = Field(
        default_factory=ProcessingConfig, description="Processing configuration"
    )
    output: OutputConfig = Field(
        default_factory=OutputConfig, description="Output configuration"
    )
    logging: LoggingConfig = Field(
        default_factory=LoggingConfig, description="Logging configuration"
    )
