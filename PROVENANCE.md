# Module & Capability Provenance

This document records the origin of every module and capability in `inat_dataset_tools`, along with how diverged implementations between `inatML` and `inat-phenology-cv` were reconciled.

## Source Repositories

- **`inatML`** (`/home/etienne/projects/inatML`, primarily branch `cv` at `3d4495a`): Original iNaturalist tabular/graph ML data pipeline (`src/inat_pipeline/`).
- **`inat-phenology-cv`** (`/home/etienne/projects/inat-phenology-cv`, `main` / working tree): Computer-vision plant phenology project (`src/plant_pheno/`) that copied and evolved `inat_client` and DuckDB utilities from `inatML`.

---

## Module-by-Module Provenance

| Target in `inat_dataset_tools` | Primary Source | Secondary / Merged Source | Notes on Reconciliation |
|---|---|---|---|
| `inat_client/config.py` | `inat-phenology-cv` (`plant_pheno/inat_client/config.py`) | `inatML` (`inat_pipeline/ingest/inat_client/config.py`) | Kept `PhotoConfig` + `PhotoConfig.from_params()` from `inat-phenology-cv`; removed stray `print("post")` debug statement. |
| `inat_client/protocols.py` | `inat-phenology-cv` (`plant_pheno/inat_client/protocols.py`) | — | Added `JsonFetcherProtocol`, `BinaryFetcherProtocol`, `JsonWriterProtocol`, `BinaryWriterProtocol`; updated `BinaryWriterProtocol.write` to accept optional `subfolder: str \| None = None`. |
| `inat_client/base.py` | `inat-phenology-cv` (`plant_pheno/inat_client/base.py`) | `inatML` (`inat_pipeline/ingest/inat_client/base.py`) | Kept `inat-phenology-cv` protocol typing and queue-draining consumer loop. |
| `inat_client/clients.py` | `inat-phenology-cv` (`plant_pheno/inat_client/clients.py`) | `inatML` (`inat_pipeline/ingest/inat_client/clients.py`) | Kept `BatchEndpointClient`, `ParametrizedEndpointClient`, and `PhotoClient` from `inat-phenology-cv`. |
| `inat_client/factory.py` | `inat-phenology-cv` (`plant_pheno/inat_client/factory.py`) | `inatML` (`inat_pipeline/ingest/inat_client/factory.py`) | Kept `make_client` dispatch for `PhotoConfig` / `BinaryFetcherProtocol` -> `PhotoClient`. |
| `inat_client/fetchers.py` | Merged (`inatML` + `inat-phenology-cv`) | — | Kept `RateLimiterFetcher` and `MockFetcher` (fixture return from `inatML`); unified `BinaryFetcher` to accept `fallback_extensions` (from `inat-phenology-cv`), `fallbacks` override in `fetch()`, and `ignore_not_found` (from `inatML`). |
| `inat_client/writers.py` | Merged (`inatML` + `inat-phenology-cv`) | — | Kept `DuckDbWriter` buffered `batch_size`, `flush()`, `executemany`, and `close()` from `inatML`; unified `LocalBinaryWriter` (`target_dir` from `inat-phenology-cv` + optional `subfolder` from `inatML`). |
| `inat_client/registery.py` | `inatML` (`inat_pipeline/ingest/inat_client/registery.py`) | `inat-phenology-cv` (`plant_pheno/inat_client/registery.py`) | Kept `inatML`'s `annotations` and `photos` fields in `OBSERVATIONS_FIELDS` and included `observation_photos` from `inat-phenology-cv`. |
| `utils/network.py` | Merged (`inatML` + `inat-phenology-cv`) | `inat-phenology-cv` (`plant_pheno/infra/network.py`) | Kept `fallback_extensions` URL iteration from `inat-phenology-cv` + immediate break on HTTP 404 (no wasted retries) from `inatML`. |
| `utils/logger.py`, `utils/git.py`, `utils/splits.py` | `inatML` (`inat_pipeline/utils/`) | — | Copied directly; excluded training-only utilities. |
| `db/` (`DuckDBAdapter`, `DuckDbSQL`, `SQLEngine`, `LineageTracker`, `protocols.py`) | `inatML` (`inat_pipeline/db/`, branch `cv`) | — | `cv` branch had the latest `attach_readonly_database`, `create_proxy_schemas`, `load_macros`, and `LineageTracker` implementation. |
| `workflows/` (`ingest_*`, `stage_workflow.py`, `features_workflow.py`, `test_s3_workflow.py`) | `inatML` (`inat_pipeline/workflows/`, branch `cv`) | — | Extracted all non-training workflows; updated imports to `inat_dataset_tools.inat_client` and `LocalBinaryWriter.write(..., subfolder=...)`. Excluded `train_workflow.py` and `test_workflow*.py`. |
| `queries/` (`schema/`, `stage/`, `features/`, `macros/`, `split/`, `graph/`, `api/`, `eda/`, `tests/`, `params.py`) | `inatML` (`inat_pipeline/queries/`, branch `cv`) | — | Copied full SQL suite and dataclass parameter definitions (`IngestCSVParams`, `IngestS3Params`, `IngestPhotosParams`, `TrainingSplitParams`). |
| `app/` (`config.py`, `container.py`, `service.py`) & `cli.py` | `inatML` (`inat_pipeline/app/`, `cli.py`) | — | Stripped `train`, `test`, `run`, `optuna`, and `mlflow` references; added `--project-dir` CLI flag so `inat-tools` can target any project workspace. |
| `exceptions.py` | `inatML` (`inat_pipeline/exceptions.py`) | — | Renamed base exception to `InatDatasetToolsError` (with `InatPipelineError` alias); removed `TrainModelError` subclasses. |

---

## Intentionally Excluded (Kept in Source Repos)

- **From `inatML`**: `train/`, `workflows/train_workflow.py`, `workflows/test_workflow*.py`, Optuna/MLflow/LightGBM/SHAP dependencies.
- **From `inat-phenology-cv`**: Model training/tuning/eval (`core/`, `train/`, `tune/`, `inference/`, `cache.py`), `cleanlab.py`, `review.py`, and dataset Hub upload scripts (`scripts/_upload_dataset.py`, `scripts/_update_dataset.py`).
