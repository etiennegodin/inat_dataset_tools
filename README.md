# inat_dataset_tools

Reusable iNaturalist data tooling for dataset ingestion, DuckDB-based SQL
pipelines, and asynchronous API/photo access.

The package has two building blocks:

- `inat_dataset_tools.inat_client`: rate-limited iNaturalist API and photo
  clients.
- `inat_dataset_tools.sql_pipeline`: CSV, Parquet, S3, and DuckDB sources plus
  ordered SQL stages, exports, and content-based lineage.

It also includes optional iNaturalist ingestion workflows. Project-specific
SQL, including staging and feature queries, is supplied by the consuming
project rather than bundled with this package.

## Installation

Use the conda environment for this repository, or activate another environment
that has Python 3.10 or newer.

From the root of a project that contains this package as a subdirectory:

```bash
pip install -e "./external/inat_dataset_tools[all]"
```

Install only the dependencies needed for a use case:

```bash
# API and photo client only
pip install -e "./external/inat_dataset_tools[client]"

# Generic DuckDB/SQL pipeline only
pip install -e "./external/inat_dataset_tools[sql]"

# Client, SQL pipeline, and ingestion workflows
pip install -e "./external/inat_dataset_tools[all]"
```

The `inat-tools` command is available after installation.

## Components

| Component | Use it for |
|---|---|
| `inat_client` | Calling iNaturalist endpoints or downloading photos asynchronously |
| `sql_pipeline` | Executing a declarative DuckDB dataset pipeline |
| `ingest` | Loading local/S3 data and enriching observations from the API |

### `inat_client`

The client package does not require DuckDB or the SQL pipeline.

```python
from inat_dataset_tools.inat_client import (
    BinaryFetcher,
    EndpointConfig,
    LocalBinaryWriter,
    PhotoClient,
    PhotoConfig,
    RateLimiterFetcher,
    make_client,
)

endpoint = EndpointConfig(
    url="https://api.inaturalist.org/v1/observations",
)
```

Public classes include:

- endpoint clients: `BatchEndpointClient`, `ParametrizedEndpointClient`
- photo client: `PhotoClient`
- fetchers: `RateLimiterFetcher`, `BinaryFetcher`, `MockFetcher`
- writers: `LocalBinaryWriter`, `DuckDbWriter`, `NullWriter`
- configuration: `EndpointConfig`, `PhotoConfig`
- dispatch helper: `make_client`

Protocols and reusable iNaturalist field registries are also exported from
`inat_dataset_tools.inat_client`.

### `sql_pipeline`

The generic SQL runner executes ordered scripts in three optional folders:
`raw`, `stage`, and `features`. Each folder is sorted by filename unless
explicit steps are declared in YAML.

Create a `pipeline.yaml` like:

```yaml
db_path: data/dataset.duckdb
features_db_path: data/features.duckdb

extensions:
  - httpfs

macros_dir: sql/macros

schema:
  dir: sql/schema
  steps:
    - 00_namespaces.sql

params:
  min_id: 1

sources:
  - name: observations
    path: data/raw/observations.csv
  - name: taxa
    path: data/reference.duckdb
    table: reference.taxa

raw: sql/raw

stage:
  dir: sql/stage
  params:
    window_days: 30
  steps:
    - 01_clean.sql
    - script: 02_graph.sql
      ignore_params: true

features: sql/features

exports:
  - source: features.training
    path: data/training.parquet
    format: parquet
```

Relative paths in the YAML file are resolved relative to the YAML file itself.
The optional `schema` section uses the same ordered script format as the SQL
stages. Its scripts run before sources and macros for each configured stage,
making them the place to declare project-owned namespaces that macros or query
scripts depend on. Schema scripts and their parameters participate in the
stage input hash, so changing one invalidates cached stage results.

`macros_dir` loads all macros before a stage begins. If a macro body references
a table created by the pipeline, list its SQL file as a step in the stage that
creates that table, after the table-creation step. This loads the macro at the
right point in the ordered SQL flow.

Run it with:

```bash
inat-tools sql run --config pipeline.yaml
inat-tools sql raw --config pipeline.yaml
inat-tools sql stage --config pipeline.yaml --force
inat-tools sql features --config pipeline.yaml
```

The default stage order is:

1. `raw`: import or normalize source data.
2. `stage`: transform data into reusable tables/views.
3. `features`: derive feature tables and export configured outputs.

When `features_db_path` is set, feature scripts run in that database and a
read-only proxy schema for the raw database is attached as `raw_db`.

Supported source forms are CSV, Parquet, S3, and DuckDB:

```yaml
sources:
  - name: local_csv
    path: data/raw.csv
  - name: local_parquet
    path: data/raw.parquet
  - name: s3_data
    path: s3://bucket/path/data.parquet
  - name: external_db
    path: data/reference.duckdb
    table: reference.taxa
```

Sources are registered in DuckDB under `sources.<name>`. A DuckDB source
requires an explicit `table`.

You can also define every piece of a pipeline on the command line:

```bash
inat-tools sql run \
  --db data/dataset.duckdb \
  --source observations=data/observations.csv \
  --source taxa=data/reference.duckdb:reference.taxa \
  --raw-dir sql/raw \
  --stage-dir sql/stage \
  --features-dir sql/features \
  --export features.training=data/training.parquet
```

Use `--no-lineage` to disable run tracking. Otherwise the runner stores run
and task metadata in `meta.runs`, `meta.tasks`, and `meta.lineage`. It hashes
SQL content, parameters, and source declarations, so an unchanged stage is
skipped automatically. Use `--force` to rerun it anyway.

> Avoid giving a DuckDB file the same stem as a schema it creates. For example,
> use `data/dataset.duckdb`, not `data/raw.duckdb`, when also creating a
> `raw` schema.

### Ingestion workflows

The ingestion commands load iNaturalist data from local files or S3 and can
enrich observations through the API.

```bash
inat-tools ingest --project-dir . local
inat-tools ingest --project-dir . s3
inat-tools ingest --project-dir . s3_test
inat-tools ingest --project-dir . api --rate 30 --ignore_not_found
inat-tools ingest --project-dir . photos --rate 300 --concurrency 50
```

Use `--force` on any ingestion module to bypass completed-task lineage checks.
The default database is `data/dataset.duckdb`; override it with `--db`.

An ingestion configuration can provide project-specific paths and table
definitions:

```yaml
paths:
  db_path: data/pheno.duckdb
  raw_data_dir: data/raw
  photos_dir: data/photos
  features_dir: data/features
  extensions:
    - httpfs

api_observations:
  source_table: raw.obs_sample
  target_table: raw.inat_api
  source_key: uuid
  chunk_size: 200
  per_page: 200

photos:
  source_table: staged.cv_photos
  target_table: raw.ingested_photos
  item_id: photo_id
  label: controlled_value_id
  extension: jpg
  size: medium
  rate: 300
  concurrency: 50

s3:
  base_url: s3://inaturalist-open-data/
  sources:
    downloads: observations.csv.gz
    taxa: taxa.csv.gz
    observers: observers.csv.gz
    photos: photos.csv.gz
```

Run it with:

```bash
inat-tools ingest --project-dir . --config configs/inat.yaml api
inat-tools ingest --project-dir . --config configs/inat.yaml photos
```

YAML and JSON files are supported. See
[`docs/INAT_PROJECT_SETUP.md`](docs/INAT_PROJECT_SETUP.md) for the full setup
guide and additional examples.

## Direct Python API

Load a project-specific ingestion configuration:

```python
from inat_dataset_tools.ingest import load_inat_config

config = load_inat_config("configs/inat.yaml")
```

Load or build a SQL pipeline in Python:

```python
from inat_dataset_tools.sql_pipeline import (
    SQLPipelineRunner,
    load_pipeline_config,
)

config = load_pipeline_config("pipeline.yaml")
SQLPipelineRunner(config).run_all()
```

Run Python tests and linting from this package directory:

```bash
pytest tests -v
ruff check src tests
ruff format --check src tests
```
