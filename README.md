# inat_dataset_tools

Decoupled iNaturalist API/photo client (`inat_client`) and project-agnostic DuckDB/SQL dataset pipeline (`sql_pipeline`), plus the original `inatML` workflows as an optional preset (`presets.inat`).

---

## Installation & Extras

Install only what your project needs:

```bash
# Client only (aiohttp, aiolimiter, aiofiles, tqdm — no duckdb/pandas/sqlparams)
pip install -e "/home/etienne/projects/inat_dataset_tools[client]"

# SQL pipeline only (duckdb, pandas, pyyaml, sqlparams — no aiohttp/aiolimiter)
pip install -e "/home/etienne/projects/inat_dataset_tools[sql]"

# Everything (client + sql_pipeline + inat preset)
pip install -e "/home/etienne/projects/inat_dataset_tools[all]"
```

### As a Git Submodule
```bash
git submodule add <repo-url-or-local-path> external/inat_dataset_tools
pip install -e "external/inat_dataset_tools[client]"
```

---

## 1. `inat_client` (Standalone Async API & Photo Client)

Zero dependency on `sql_pipeline` or `workflows`. Import directly via `inat_dataset_tools.inat_client`:

```python
from inat_dataset_tools.inat_client import (
    EndpointConfig,
    PhotoConfig,
    RateLimiterFetcher,
    BinaryFetcher,
    LocalBinaryWriter,
    DuckDbWriter,
    make_client,
)
```

- **Configs**: `EndpointConfig`, `PhotoConfig`
- **Clients**: `BatchEndpointClient`, `ParametrizedEndpointClient`, `PhotoClient` (dispatched via `make_client`)
- **Fetchers**: `RateLimiterFetcher`, `BinaryFetcher` (with `fallback_extensions` & `ignore_not_found`), `MockFetcher`
- **Writers**: `LocalBinaryWriter(target_dir)` (supports `write(data, filename, subfolder=None)`), `DuckDbWriter(con, table_name, batch_size=100)` (lazy `duckdb` dependency), `NullWriter`
- **Protocols & Fields**: `JsonFetcherProtocol`, `BinaryFetcherProtocol`, `JsonWriterProtocol`, `BinaryWriterProtocol`, `registery.OBSERVATIONS_FIELDS`, `registery.PHENOLOGY_FIELDS`

---

## 2. `sql_pipeline` (Project-Agnostic DuckDB / SQL Pipeline)

Run ordered SQL folders (`raw`, `stage`, `features`) against any CSV, Parquet, S3, or external DuckDB source using `pipeline.yaml` and/or CLI flags.

### Example `pipeline.yaml`

```yaml
db_path: data/dataset.duckdb
features_db_path: data/features_store.duckdb   # optional: split DB with read-only proxy schemas
extensions: []                                  # optional: e.g. [httpfs, spatial, duckpgq]
macros_dir: sql/macros
schema_dir: sql/schema

params:
  min_id: 1

sources:
  - name: obs_csv
    path: data/raw/obs.csv                      # auto-detected CSV -> view sources.obs_csv
  - name: taxa_ref
    path: data/external/taxa.duckdb             # attached read-only -> view sources.taxa_ref
    table: ref.taxa

raw: sql/raw                                    # runs *.sql in sorted filename order
stage:
  dir: sql/stage
  params:
    window_days: 30
  steps:                                        # optional explicit order & per-step overrides
    - 01_clean.sql
    - script: 02_graph.sql
      ignore_params: true
features: sql/features

exports:
  - source: features.training
    path: data/out/training.parquet
    format: parquet
```

> **Note:** Avoid naming a DuckDB file the same as a schema you create inside it (e.g. `raw.duckdb` + `CREATE SCHEMA raw`), as DuckDB treats the filename stem as the catalog name. Use names like `dataset.duckdb` or `inat_raw.duckdb`.

### CLI Usage (`inat-tools sql`)

```bash
# Run with pipeline.yaml
inat-tools sql run --config pipeline.yaml
inat-tools sql stage --config pipeline.yaml --force
inat-tools sql features --config pipeline.yaml

# Or pass paths & sources directly via CLI flags
inat-tools sql run \
  --db data/dataset.duckdb \
  --source obs=data/obs.csv \
  --source taxa=data/taxa.duckdb:ref.taxa \
  --raw-dir sql/raw \
  --stage-dir sql/stage \
  --features-dir sql/features \
  --export features.training=data/out/training.parquet
```

### Smart Lineage
When `lineage: true` (default), `LineageTracker` hashes the SQL files in each folder, resolved `params`, and `sources` into `inputs_hash` in `meta.lineage`. Unchanged stages are skipped automatically; editing a SQL file, param, or source triggers a re-run without needing `--force`.

---

## 3. `ingest` & `presets.inatml`

`inat-tools ingest` provides first-class iNaturalist ingestion (`local`, `s3`, `s3_test`, `api`, `photos`) driven by generic defaults, a custom `--config ingest_config.yaml`, or `--preset inatml` (which supplies the original `inatML` config values and SQL bundle):

```bash
# Generic or config-driven ingestion
inat-tools ingest --project-dir /path/to/project --config ingest_config.yaml photos -r 300 -n 50
inat-tools ingest --project-dir /path/to/project --config ingest_config.yaml api -r 30 -i

# Replicate the original inatML pipeline using --preset inatml
inat-tools ingest --project-dir /path/to/project --preset inatml local
inat-tools ingest --project-dir /path/to/project --preset inatml s3
inat-tools ingest --project-dir /path/to/project --preset inatml api -r 30 -i
inat-tools ingest --project-dir /path/to/project --preset inatml photos -r 300 -n 50
inat-tools sql stage --preset inatml
inat-tools sql features --preset inatml
```

See [docs/INAT_PRESET_SETUP.md](docs/INAT_PRESET_SETUP.md) for a step-by-step setup guide and full `ingest_config.yaml` template for new projects like `inat-phenology-cv`.

---

## Development

```bash
pytest tests -v
ruff check src tests
```
