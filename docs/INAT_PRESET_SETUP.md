# Setting Up `inat_dataset_tools` on a New Project (e.g. `inat-phenology-cv`)

This guide shows how to add `inat_dataset_tools` to a new or existing repository and replicate/customize the iNaturalist data pipeline without hardcoding `inatML` paths or table names.

---

## Step 1: Add `inat_dataset_tools` to Your Project

### Option A: Git Submodule (like `external/dinov3`) + Editable Install
```bash
cd /path/to/your-project
git submodule add <repo-url-or-/home/etienne/projects/inat_dataset_tools> external/inat_dataset_tools

# Install only the client (for training/CV projects):
pip install -e "external/inat_dataset_tools[client]"

# Or install everything (client + sql_pipeline + inat preset CLI):
pip install -e "external/inat_dataset_tools[all]"
```

### Option B: Direct Local Editable Install
```bash
pip install -e "/home/etienne/projects/inat_dataset_tools[all]"
```

---

## Step 2: Choose Your Workflow Style

### Option 1: Configurable `inat` Preset (`inat_config.yaml`)
Use this if you want the built-in iNaturalist ingestion workflows (`ingest local/s3/api/photos`, `stage`, `features`) with your own database paths, table names, photo columns, or SQL folder.

Create `configs/inat_config.yaml` in your project:

```yaml
paths:
  db_path: data/pheno.duckdb
  raw_data_dir: data/raw
  photos_dir: data/photos
  features_dir: data/features
  # Optional: point to your own SQL folder instead of the built-in preset queries
  # query_dir: queries/inat
  extensions: [httpfs]          # or [spatial, httpfs, duckpgq] if using graph/spatial SQL

ingest:
  api_place_id: 6712
  api_rate: 30
  api_ignore_not_found: true

api_observations:
  source_table: raw.obs_sample
  target_table: raw.inat_api
  source_key: uuid
  chunk_size: 200
  per_page: 200
  post_stage_scripts:
    - stage_obs_observations
    - stage_obs_identifications
    - stage_obs_photos
    - stage_obs_users

photos:
  source_table: staged.pheno_photos   # any table/view with item_id + label columns
  target_table: raw.ingested_photos
  item_id: photo_id
  label: controlled_value_id          # subfolder name for downloaded images
  extension: jpg
  size: medium
  rate: 300
  concurrency: 50

s3:
  base_url: s3://inaturalist-open-data/
  sources:
    downloads: observations.csv.gz
    taxa: taxa.csv.gz
    photos: photos.csv.gz

features:
  sets:
    pheno_v1:
      cutoff_date: "2024-01-01"
      scraped_at: "2026-03-01"
      label_window_days: 365
      score_window_days: 7
      gap_days: 30
      val_window_days: 410
      max_val_size: 30000
      max_test_size: 100000
```

Run any step from your project root:
```bash
inat-tools ingest --project-dir . --config configs/inat_config.yaml photos
inat-tools ingest --project-dir . --config configs/inat_config.yaml api
inat-tools sql stage --preset inatml
```

Or use `--preset inatml` directly to replicate the `inatML` defaults without a config file:
```bash
inat-tools ingest --project-dir . --preset inatml local
inat-tools sql stage --preset inatml
inat-tools sql features --preset inatml
```

### Option 2: Generic `sql_pipeline` (`pipeline.yaml`)
Use this if your project has its own SQL folders (like `queries/gbif/`) and external CSV/Parquet/DuckDB tables:

```yaml
db_path: data/pheno.duckdb
features_db_path: data/pheno_features.duckdb
macros_dir: queries/gbif/macros
sources:
  - name: gbif_raw
    path: data/raw/gbif.parquet
  - name: taxa_ref
    path: data/external/taxa.duckdb
    table: ref.taxa
raw: queries/gbif/raw
stage: queries/gbif/stage
features: queries/gbif/train
exports:
  - source: features.training
    path: data/train.parquet
    format: parquet
```

Run with:
```bash
inat-tools sql run --config pipeline.yaml
```

---

## Step 3: Using `inat_client` Directly in Python (e.g. `inat-phenology-cv`)

Replace local `inat_client` imports with `inat_dataset_tools.inat_client`:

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
```

Everything (`PhotoClient`, `PhotoConfig.from_params()`, `BatchEndpointClient`, `ParametrizedEndpointClient`, `RateLimiterFetcher`, `BinaryFetcher`, `LocalBinaryWriter`, `DuckDbWriter`, and `protocols`) is available with zero dependency on `sql_pipeline`.
