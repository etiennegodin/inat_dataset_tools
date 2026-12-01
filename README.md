# inat_dataset_tools

Shared iNaturalist dataset ingestion, staging, DuckDB SQL execution, lineage tracking, and feature engineering tools — extracted and unified from `inatML` and `inat-phenology-cv`.

---

## Installation & Referencing

### 1. Editable install (recommended for local development)
```bash
pip install -e /home/etienne/projects/inat_dataset_tools
```

### 2. As a Git Submodule (same pattern as `external/dinov3` in `inat-phenology-cv`)
```bash
git submodule add <repo-url-or-local-path> external/inat_dataset_tools
pip install -e external/inat_dataset_tools
```

Or without `pip install`, add `external/inat_dataset_tools/src` to `sys.path`:
```python
from pathlib import Path
import sys

tools_src = (
    Path(__file__).resolve().parents[3]
    / "external"
    / "inat_dataset_tools"
    / "src"
)
if str(tools_src) not in sys.path:
    sys.path.insert(0, str(tools_src))

from inat_dataset_tools.inat_client import EndpointConfig, PhotoConfig, make_client
```

---

## Expected Project Layout (for CLI & Workflows)

When running `inat-tools`, `--project-dir` (defaults to the current working directory) is expected to use:

```text
<project-dir>/
├── data/
│   ├── inat_raw.duckdb          # Raw + staged + meta.runs / meta.lineage DB
│   ├── raw/
│   │   ├── downloads/*.csv      # Local iNaturalist observation CSVs
│   │   ├── taxa/*.csv           # Local taxa CSVs
│   │   └── places/*.csv         # Local places CSVs
│   ├── photos/                  # Downloaded photos (organized by subfolder/label)
│   └── features/                # Feature DuckDBs & exported .parquet matrices
└── log.log
```

---

## CLI Reference

Entrypoint: `inat-tools` (or `python -m inat_dataset_tools.cli`).

Global options:
- `--project-dir PATH`: Target project directory containing `data/` (default: `.`).
- `--force`, `-f`: Re-run a task even if `meta.lineage` already records it as `COMPLETED`.

### `ingest` — Data Ingestion

- `inat-tools ingest`
  Runs the full ingestion sequence: `local` -> `s3` -> `api` -> `photos`.
- `inat-tools ingest local`
  Loads local CSVs from `data/raw/downloads/`, `data/raw/taxa/`, and `data/raw/places/` into `raw.*` tables and runs initial staging (`stage_obs_*`, `stage_taxa`, `stage_histo_local`).
- `inat-tools ingest s3`
  Streams `observations.csv.gz`, `taxa.csv.gz`, `observers.csv.gz`, and `photos.csv.gz` from `s3://inaturalist-open-data/` via DuckDB `httpfs` into `raw.s3_*` tables and stages `stage_s3_photos`.
- `inat-tools ingest s3_test`
  Tests S3 connectivity and schema inspection (`test_s3_workflow`).
- `inat-tools ingest api [-r RATE] [-i]`
  Enriches missing items from the iNaturalist v2 API (`observations`, `similar_species`, `observed_on` histogram, `created_at` histogram).
  - `--rate`, `-r`: Requests per minute (default: `30`).
  - `--ignore_not_found`, `-i`: Treat HTTP 404/500 as empty results instead of failing.
- `inat-tools ingest photos [-r RATE] [-c CONCURRENCY]`
  Concurrently downloads observation photos from `https://inaturalist-open-data.s3.amazonaws.com/photos`, tracking downloaded IDs in `raw.ingested_photos` for idempotent resumes and cascading through `.jpg` / `.jpeg` / `.png` on 404s.
  - `--rate`, `-r`: Requests per minute (default: `300`).
  - `--concurrency`, `-c`: Active worker coroutines (default: `50`).

### `stage` — Staging & Graph Construction

- `inat-tools stage`
  Runs `stage_workflow`: stages `similar_species`, `taxon_conf_tempo`, `network_events_raw`, `network_events`, `user_role_timeline`, and builds static confusion graph tables (`confusion_graph`, `confusion_topology`, `double_hop`, `double_hop_derived`).

### `features` — Feature Engineering & Splits

- `inat-tools features`
  Runs `features_workflow` for each configured feature set (`train_val`, `full` in `PipelineConfig.features.sets`): attaches `inat_raw.duckdb` read-only via proxy schemas, loads SQL macros, computes temporal/taxon/observation/identification/community features, creates train/val/test splits, and exports `data/features/<feature_set_name>.parquet`.

---

## Python API Guide

### `inat_dataset_tools.inat_client`
Async rate-limited client framework for iNaturalist JSON APIs and S3 photo binaries:
- **Configs (`config.py`)**:
  - `EndpointConfig(endpoint, fields, params, per_page=200, chunk_size=200, id_param=None, api_version=2, id_fields=["uuid", "id"], write_empty_rows=False)`
  - `PhotoConfig(size="medium", extensions=[".jpg", ".jpeg", ".png"], base_url=..., item_id_key="photo_id")`
- **Clients (`clients.py`, `base.py`, `factory.py`)**:
  - `make_client(config, fetcher, writer)` dispatches to:
    - `BatchEndpointClient` (`EndpointConfig` without `id_param`)
    - `ParametrizedEndpointClient` (`EndpointConfig` with `id_param`)
    - `PhotoClient` (`PhotoConfig` or `BinaryFetcherProtocol`)
- **Fetchers (`fetchers.py`, `utils/network.py`)**:
  - `BaseRateLimiterFetcher`: `aiolimiter.AsyncLimiter` + exponential backoff with jitter on HTTP 429/503, skips retrying 404s, and supports `fallback_extensions`.
  - `RateLimiterFetcher`: iNaturalist JSON fetcher with `ignore_not_found` empty-response handling.
  - `BinaryFetcher`: Binary/photo fetcher with extension fallback (`fallback_extensions` / `fallbacks`) and optional `ignore_not_found`.
  - `MockFetcher`: Fixture-backed fetcher for tests.
- **Writers (`writers.py`)**:
  - `DuckDbWriter(con, table_name, version="na", batch_size=100)`: Buffered async writer using a single-thread executor and `INSERT OR IGNORE ... executemany`.
  - `LocalBinaryWriter(target_dir)`: Thread-pooled binary writer supporting `write(data, filename, subfolder=None)`.
  - `NullWriter`: No-op writer for dry runs/tests.
- **Protocols & Field Registries (`protocols.py`, `registery.py`)**:
  - `JsonFetcherProtocol`, `BinaryFetcherProtocol`, `JsonWriterProtocol`, `BinaryWriterProtocol`
  - `OBSERVATIONS_FIELDS`, `PHENOLOGY_FIELDS`

### `inat_dataset_tools.db`
- `DuckDBAdapter(db_path, schema_path=None, read_only=False)`: Context manager that opens DuckDB, loads `spatial`, `httpfs`, and `duckpgq`, runs schema `.sql` files, and supports `attach_readonly_database()`, `create_proxy_schemas()`, and `load_macros()`.
- `DuckDbSQL(adapter, sql_dir, ignore_params=False)`: Loads `.sql` files, strips comments for DuckPGQ compatibility, binds named `:param` placeholders via `sqlparams`, formats `{identifier}` placeholders, and exposes `execute()`, `execute_many()`, `fetch()`, and `fetch_df()`.
- `LineageTracker(con, run_id=None)`: Tracks pipeline runs (`meta.runs`) and task execution (`meta.lineage`) for idempotent skipping.

### `inat_dataset_tools.workflows` & `inat_dataset_tools.queries`
- Workflows: `ingest_local_workflow`, `ingest_s3_workflow`, `ingest_api_workflow` (+ `ingest_api_observations_workflow`, `ingest_api_similar_species_workflow`, `ingest_api_observed_on_histogram`, `ingest_api_created_at_histogram`), `ingest_photos_workflow`, `test_s3_workflow`, `stage_workflow`, `features_workflow`.
- Queries: Bundled under `src/inat_dataset_tools/queries/` (`schema/`, `stage/`, `features/`, `macros/`, `split/`, `graph/`, `api/`, `eda/`, `tests/`).

---

## Development

```bash
pytest tests -v
ruff check src tests
```
