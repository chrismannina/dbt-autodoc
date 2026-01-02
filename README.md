# dbt-autodoc

Auto-generate dbt documentation using LLMs and data profiling.

**dbt-autodoc** profiles your dbt models by sampling data from the warehouse, then uses an LLM (Azure OpenAI/OpenAI) to generate rich documentation with column descriptions and test suggestions.

## Features

- **Data Profiling**: Samples data from your warehouse to collect statistics (row counts, null percentages, unique values, sample data)
- **LLM-Powered Documentation**: Uses GPT-4 to generate meaningful column descriptions based on profiling data
- **Smart Test Suggestions**: Automatically suggests appropriate dbt tests (unique, not_null, accepted_values, relationships)
- **DAG-Aware Processing**: Processes models in topological order, using upstream documentation as context
- **Parallel Processing**: Efficiently handles large dbt projects with hundreds of models
- **Incremental Updates**: Only regenerates documentation for changed models
- **Context Propagation**: Uses vector embeddings for semantic context retrieval (future RAG support)

## Installation

```bash
pip install dbt-autodoc

# With Azure AD support
pip install dbt-autodoc[azure]

# With development dependencies
pip install dbt-autodoc[dev]
```

## Quick Start

1. **Initialize configuration**:

```bash
dbt-autodoc init
```

This creates a `dbt_autodoc.yml` configuration file.

2. **Configure your settings**:

Edit `dbt_autodoc.yml` with your warehouse and LLM credentials:

```yaml
warehouse:
  type: "mssql"
  mssql:
    host: "${DBT_AUTODOC_MSSQL_HOST}"
    database: "my_database"
    username: "${DBT_AUTODOC_MSSQL_USER}"
    password: "${DBT_AUTODOC_MSSQL_PASSWORD}"

llm:
  provider: "azure_openai"
  azure_openai:
    endpoint: "${AZURE_OPENAI_ENDPOINT}"
    deployment: "gpt-4o"
    api_key: "${AZURE_OPENAI_API_KEY}"
```

3. **Validate your configuration**:

```bash
dbt-autodoc validate --all
```

4. **Generate documentation**:

```bash
# Generate for all models
dbt-autodoc generate

# Generate for specific models
dbt-autodoc generate --select "staging.*"

# Dry run to preview
dbt-autodoc generate --dry-run
```

## CLI Commands

### `dbt-autodoc generate`

Generate documentation for dbt models.

```bash
dbt-autodoc generate [OPTIONS]

Options:
  -c, --config PATH       Config file path
  -s, --select TEXT       Model selection patterns (repeatable)
  -e, --exclude TEXT      Models to exclude (repeatable)
  --full-refresh          Regenerate all, ignore cache
  --profile-only          Only profile, skip LLM generation
  --dry-run               Preview without writing files
  -w, --workers INTEGER   Parallel workers (default: 4)
  -o, --output-dir PATH   Override output directory
  -v, --verbose           Increase verbosity (-v, -vv, -vvv)
```

### `dbt-autodoc profile`

Profile models without generating documentation.

```bash
dbt-autodoc profile [OPTIONS]

Options:
  -c, --config PATH       Config file path
  -s, --select TEXT       Model selection patterns
  -o, --output PATH       Output file for results
  -f, --format TEXT       Output format (json, yaml, table)
  --sample-size INTEGER   Override sample size
```

### `dbt-autodoc init`

Create a new configuration file.

```bash
dbt-autodoc init [OPTIONS]

Options:
  -o, --output PATH       Output path (default: dbt_autodoc.yml)
  -f, --force             Overwrite existing file
  -t, --template TEXT     Template: minimal, full, ci
```

### `dbt-autodoc validate`

Validate configuration and test connections.

```bash
dbt-autodoc validate [OPTIONS]

Options:
  -c, --config PATH       Config file path
  --check-warehouse       Test warehouse connection
  --check-llm             Test LLM provider
  --check-dbt             Validate dbt project
  -a, --all               Run all checks
```

### `dbt-autodoc cache`

Manage the cache.

```bash
dbt-autodoc cache clear [--all | --profiles | --embeddings]
dbt-autodoc cache show [--verbose]
```

## Configuration

### Environment Variables

Sensitive values support `${VAR_NAME}` substitution:

```bash
export DBT_AUTODOC_MSSQL_HOST=myserver.database.windows.net
export DBT_AUTODOC_MSSQL_USER=myuser
export DBT_AUTODOC_MSSQL_PASSWORD=mypassword
export AZURE_OPENAI_ENDPOINT=https://myinstance.openai.azure.com/
export AZURE_OPENAI_API_KEY=your-api-key
```

### Full Configuration Reference

```yaml
version: 1

dbt:
  project_dir: "."
  manifest_path: "target/manifest.json"

warehouse:
  type: "mssql"  # mssql, snowflake, bigquery (coming soon)
  mssql:
    host: "${DBT_AUTODOC_MSSQL_HOST}"
    port: 1433
    database: "my_database"
    schema: "dbo"
    authentication: "sql"  # sql, windows, azure_ad
    username: "${DBT_AUTODOC_MSSQL_USER}"
    password: "${DBT_AUTODOC_MSSQL_PASSWORD}"

llm:
  provider: "azure_openai"  # openai, azure_openai
  azure_openai:
    endpoint: "${AZURE_OPENAI_ENDPOINT}"
    deployment: "gpt-4o"
    api_key: "${AZURE_OPENAI_API_KEY}"
  temperature: 0.3
  rate_limit:
    requests_per_minute: 60

profiling:
  sample_size: 10000
  sample_values_count: 5
  exclude_columns:
    - ".*_password$"
    - ".*_secret$"

context:
  max_upstream_depth: 2
  vector_store:
    enabled: true
    provider: "chromadb"

processing:
  parallel:
    max_workers: 4
  incremental:
    enabled: true

output:
  format: "yaml"
  file_strategy: "per_directory"  # per_model, per_directory, single
  tests:
    enabled: true
    confidence_threshold: 0.7
```

## Model Selection

Use familiar dbt-style selection syntax:

```bash
# All models in staging
dbt-autodoc generate --select "staging.*"

# Models with a specific tag
dbt-autodoc generate --select "tag:important"

# Include upstream dependencies
dbt-autodoc generate --select "+customers"

# Include downstream dependents
dbt-autodoc generate --select "customers+"

# Exclude specific models
dbt-autodoc generate --exclude "stg_*_deprecated"
```

## Output

Generated schema files follow dbt best practices:

```yaml
version: 2

models:
  - name: stg_customers
    description: >
      Staged customer data from the source system,
      cleaned and standardized for downstream use.
    columns:
      - name: customer_id
        description: Unique identifier for each customer
        tests:
          - unique
          - not_null

      - name: email
        description: Customer's primary email address
        tests:
          - not_null

      - name: status
        description: Current customer status
        tests:
          - accepted_values:
              values: ['active', 'inactive', 'pending']
```

## Supported Warehouses

| Warehouse | Status |
|-----------|--------|
| MS SQL Server | Supported |
| Snowflake | Coming soon |
| BigQuery | Coming soon |
| Databricks | Coming soon |
| PostgreSQL | Coming soon |

## Architecture

```
dbt-autodoc/
├── adapters/          # Warehouse adapters (extensible)
├── llm/               # LLM providers and prompts
├── dbt/               # dbt manifest parsing and schema writing
├── context/           # Vector store and context propagation
├── generator/         # Main orchestration engine
└── cli/               # Typer CLI commands
```

## Contributing

Contributions are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

## License

MIT License - see [LICENSE](LICENSE) for details.
