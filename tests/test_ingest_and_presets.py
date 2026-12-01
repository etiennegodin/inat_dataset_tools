import logging
from datetime import date
from pathlib import Path

import pytest

from inat_dataset_tools.cli import _build_sql_config, create_parser
from inat_dataset_tools.ingest import Dependencies, load_inat_config
from inat_dataset_tools.presets.inatml import (
    QUERIES_DIR,
    get_inatml_ingest_config,
    get_inatml_sql_config,
)


def test_load_inat_config_and_dependencies_overrides(tmp_path: Path):
    cfg_file = tmp_path / "ingest_config.yaml"
    cfg_file.write_text(
        """
paths:
  db_path: custom_data/pheno.duckdb
  photos_dir: custom_data/images
  features_dir: custom_data/feats
  query_dir: custom_sql
  extensions: []
api_observations:
  source_table: staged.pheno_samples
  target_table: raw.pheno_api
  source_key: obs_uuid
  chunk_size: 100
photos:
  source_table: staged.pheno_photos
  target_table: raw.downloaded_photos
  item_id: photo_id
  label: phenology_label
  size: large
  rate: 120
  concurrency: 16
features:
  sets:
    pheno_v1:
      cutoff_date: "2024-06-01"
      scraped_at: "2026-01-01"
      label_window_days: 365
"""
    )

    cfg = load_inat_config(cfg_file)
    assert cfg.paths.extensions == []
    assert cfg.api_observations.source_table == "staged.pheno_samples"
    assert cfg.photos.label == "phenology_label"
    assert cfg.photos.size == "large"
    assert cfg.features.sets["pheno_v1"]["cutoff_date"] == date(2024, 6, 1)

    deps = Dependencies(
        logger=logging.getLogger("test"),
        project_root=tmp_path,
        package_root=tmp_path / "pkg",
        log_path=tmp_path / "log.log",
        version="abc",
        git_branch="main",
        config=cfg,
    )
    assert deps.RAW_DB_PATH == (tmp_path / "custom_data" / "pheno.duckdb").resolve()
    assert deps.PHOTO_PARENT_FOLDER == (tmp_path / "custom_data" / "images").resolve()
    assert deps.QUERY_FOLDER == (tmp_path / "custom_sql").resolve()
    assert deps.DUCKDB_EXTENSIONS == []


def test_inatml_preset_configs(tmp_path: Path):
    ingest_cfg = get_inatml_ingest_config()
    assert ingest_cfg.paths.db_path == "data/inat_raw.duckdb"
    assert ingest_cfg.paths.extensions == ["spatial", "httpfs", "duckpgq"]

    sql_cfg = get_inatml_sql_config(project_root=tmp_path)
    assert sql_cfg.db_path == (tmp_path / "data" / "inat_raw.duckdb").resolve()
    assert sql_cfg.stage is not None
    assert sql_cfg.stage.dir == QUERIES_DIR / "stage"
    assert sql_cfg.features is not None
    assert sql_cfg.features.dir == QUERIES_DIR / "features"


def test_cli_sql_requires_config_preset_or_dirs():
    parser = create_parser()
    args = parser.parse_args(["sql", "run"])
    with pytest.raises(ValueError, match="Provide --config"):
        _build_sql_config(args)

    preset_args = parser.parse_args(["sql", "stage", "--preset", "inatml"])
    cfg = _build_sql_config(preset_args)
    assert cfg.stage is not None
    assert cfg.stage.dir == QUERIES_DIR / "stage"
