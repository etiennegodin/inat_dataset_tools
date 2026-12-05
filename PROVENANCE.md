# Module & Capability Provenance

This document records the origin of every module and capability in `inat_dataset_tools`, along with how diverged implementations between `inatML` and `inat-phenology-cv` were reconciled and decoupled.

## Source Repositories

- **`inatML`** (`/home/etienne/projects/inatML`, primarily branch `cv` at `3d4495a`): Original iNaturalist tabular/graph ML data pipeline (`src/inat_pipeline/`).
- **`inat-phenology-cv`** (`/home/etienne/projects/inat-phenology-cv`, `main` / working tree): Computer-vision plant phenology project (`src/plant_pheno/`) that copied and evolved `inat_client` and DuckDB utilities from `inatML`.

---

## Architecture & Module Provenance

| Target in `inat_dataset_tools` | Primary Source | Secondary / Merged Source | Notes on Reconciliation |
|---|---|---|---|
| `inat_client/config.py` | `inat-phenology-cv` (`plant_pheno/inat_client/config.py`) | `inatML` (`inat_pipeline/ingest/inat_client/config.py`) | Kept `PhotoConfig` + `PhotoConfig.from_params()` from `inat-phenology-cv`; removed stray `print("post")` debug statement. |
| `inat_client/protocols.py` | `inat-phenology-cv` (`plant_pheno/inat_client/protocols.py`) | — | Added `JsonFetcherProtocol`, `BinaryFetcherProtocol`, `JsonWriterProtocol`, `BinaryWriterProtocol`; `BinaryWriterProtocol.write` accepts optional `subfolder: str \| None = None`. |
| `inat_client/base.py` | `inat-phenology-cv` (`plant_pheno/inat_client/base.py`) | `inatML` (`inat_pipeline/ingest/inat_client/base.py`) | Kept `inat-phenology-cv` protocol typing and queue-draining consumer loop. |
| `inat_client/clients.py` | `inat-phenology-cv` (`plant_pheno/inat_client/clients.py`) | `inatML` (`inat_pipeline/ingest/inat_client/clients.py`) | Kept `BatchEndpointClient`, `ParametrizedEndpointClient`, and `PhotoClient` from `inat-phenology-cv`. |
| `inat_client/factory.py` | `inat-phenology-cv` (`plant_pheno/inat_client/factory.py`) | `inatML` (`inat_pipeline/ingest/inat_client/factory.py`) | Kept `make_client` dispatch for `PhotoConfig` / `BinaryFetcherProtocol` -> `PhotoClient`. |
| `inat_client/fetchers.py` | Merged (`inatML` + `inat-phenology-cv`) | — | Kept `RateLimiterFetcher` and `MockFetcher`; unified `BinaryFetcher` to accept `fallback_extensions`, `fallbacks` override in `fetch()`, and `ignore_not_found`. |
| `inat_client/writers.py` | Merged (`inatML` + `inat-phenology-cv`) | — | Kept `DuckDbWriter` buffered `batch_size`, `flush()`, `executemany`, and `close()` from `inatML` (with lazy `duckdb` typing); unified `LocalBinaryWriter` (`target_dir` + optional `subfolder`). |
| `inat_client/registery.py` | `inatML` (`inat_pipeline/ingest/inat_client/registery.py`) | `inat-phenology-cv` (`plant_pheno/inat_client/registery.py`) | Merged `annotations` + `photos` (`inatML`) and `observation_photos` (`inat-phenology-cv`) in `OBSERVATIONS_FIELDS`. |
| `utils/network.py` | Merged (`inatML` + `inat-phenology-cv`) | `inat-phenology-cv` (`plant_pheno/infra/network.py`) | Kept `fallback_extensions` URL iteration (`inat-phenology-cv`) + immediate break on HTTP 404 (`inatML`). |
| `sql_pipeline/db/` (`DuckDBAdapter`, `DuckDbSQL`, `SQLEngine`, `LineageTracker`) | `inatML` (`inat_pipeline/db/`, branch `cv`) | — | Generalized `DuckDBAdapter` so extensions (`spatial`, `httpfs`, `duckpgq`) are configurable instead of unconditional; added `LineageTracker.ensure_schema()`. |
| `sql_pipeline/` (`config.py`, `sources.py`, `runner.py`) | New (designed for `inat_dataset_tools`) | — | Project-agnostic YAML/CLI runner supporting declarative CSV/Parquet/S3/DuckDB sources, ordered SQL folders, split-DB proxy schemas, exports, and content-hashed lineage. |
| Project-specific ingestion workflows | `inatML` (`inat_pipeline/`, branch `cv`) | — | Reusable orchestration and parameter types are kept decoupled. SQL for local/S3/API/staging workflows is supplied by the consuming project through `paths.query_dir`; no `inatML` preset or duplicate SQL suite is bundled. |
| `cli.py` | Rewritten for `inat_dataset_tools` | `inatML` (`inat_pipeline/cli.py`) | Exposes generic `run`/`raw`/`stage`/`features` and configuration-driven ingest commands. |

---

## Intentionally Excluded (Kept in Source Repos)

- **From `inatML`**: `train/`, `workflows/train_workflow.py`, `workflows/test_workflow*.py`, Optuna/MLflow/LightGBM/SHAP dependencies.
- **From `inat-phenology-cv`**: Model training/tuning/eval (`core/`, `train/`, `tune/`, `inference/`, `cache.py`), `cleanlab.py`, `review.py`, and dataset Hub upload scripts (`scripts/_upload_dataset.py`, `scripts/_update_dataset.py`).
