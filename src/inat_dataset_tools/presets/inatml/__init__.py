"""inatML preset: pre-filled config values and SQL query suite."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from ...ingest.config import PathsConfig, PipelineConfig
from ...sql_pipeline.config import (
    ExportSpec,
    FolderStageConfig,
    SQLPipelineConfig,
    StepSpec,
)

QUERIES_DIR = Path(__file__).resolve().parent / "queries"


def get_inatml_ingest_config() -> PipelineConfig:
    """Return the default ingest PipelineConfig matching the original inatML project."""
    cfg = PipelineConfig()
    cfg.paths = PathsConfig(
        db_path="data/inat_raw.duckdb",
        extensions=["spatial", "httpfs", "duckpgq"],
    )
    return cfg


def get_inatml_sql_config(
    project_root: Path | None = None,
    feature_set_name: str = "train_val",
) -> SQLPipelineConfig:
    """Return a SQLPipelineConfig wired to the inatML SQL suite and defaults."""
    root = (project_root or Path.cwd()).resolve()
    data_dir = root / "data"
    raw_db = data_dir / "inat_raw.duckdb"
    features_db = data_dir / "features" / f"features_{feature_set_name}.duckdb"

    return SQLPipelineConfig(
        db_path=raw_db,
        features_db_path=features_db,
        extensions=["spatial", "httpfs", "duckpgq"],
        schema_dir=QUERIES_DIR / "schema" / "main",
        macros_dir=QUERIES_DIR / "macros",
        stage=FolderStageConfig(
            dir=QUERIES_DIR / "stage",
            steps=[
                StepSpec("stage_similar_species"),
                StepSpec("taxon_conf_tempo"),
                StepSpec("network_events_raw"),
                StepSpec("network_events"),
                StepSpec("user_role_timeline"),
            ],
        ),
        features=FolderStageConfig(
            dir=QUERIES_DIR / "features",
            params={
                "cutoff_date": date(2023, 1, 1),
                "label_window_days": 365,
                "scraped_at": date(2026, 3, 1),
                "score_window_days": 7,
                "max_val_size": 30000,
                "val_window_days": 410,
                "max_test_size": 100000,
                "gap_days": 30,
            },
            steps=[
                StepSpec("temporal", ignore_params=True),
                StepSpec("base"),
                StepSpec("identifications_at_window"),
                StepSpec("model_population"),
                StepSpec("taxon"),
                StepSpec("label"),
                StepSpec("taxon_specialist"),
                StepSpec("taxon_confusion"),
                StepSpec("observations"),
                StepSpec("identifications"),
                StepSpec("observers_entropy"),
                StepSpec("community"),
                StepSpec("training", ignore_params=True),
            ],
        ),
        exports=[
            ExportSpec(
                source="features.training",
                path=data_dir / "features" / f"{feature_set_name}.parquet",
                format="parquet",
            )
        ],
    )


__all__ = ["QUERIES_DIR", "get_inatml_ingest_config", "get_inatml_sql_config"]
