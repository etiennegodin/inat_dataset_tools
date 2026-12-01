from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml


@dataclass
class PathsConfig:
    """Configurable paths and DuckDB extensions for the iNat preset."""

    db_path: str = "data/inat_raw.duckdb"
    raw_data_dir: str = "data/raw"
    processed_data_dir: str = "data/processed"
    photos_dir: str = "data/photos"
    features_dir: str = "data/features"
    query_dir: str | None = None
    extensions: list[str] = field(default_factory=lambda: ["spatial", "httpfs", "duckpgq"])


@dataclass
class IngestConfig:
    """Configuration for iNaturalist API ingestion."""

    api_place_id: int = 6712
    api_rate: int = 30
    api_ignore_not_found: bool = True


@dataclass
class ApiObservationsConfig:
    """Configuration for API observations enrichment."""

    source_table: str = "raw.obs_sample"
    target_table: str = "raw.inat_api"
    source_key: str = "uuid"
    chunk_size: int = 200
    per_page: int = 200
    post_stage_scripts: list[str] = field(
        default_factory=lambda: [
            "stage_obs_observations",
            "stage_obs_identifications",
            "stage_obs_photos",
            "stage_obs_users",
        ]
    )


@dataclass
class PhotosConfig:
    """Configuration for photo downloading."""

    source_table: str = "tests.cv_photos"
    target_table: str = "raw.ingested_photos"
    item_id: str = "photo_id"
    label: str = "controlled_value_id"
    extension: str = "jpg"
    size: str = "medium"
    rate: int = 300
    concurrency: int = 50
    base_url: str = "https://inaturalist-open-data.s3.amazonaws.com/photos"


@dataclass
class S3Config:
    """Configuration for iNaturalist S3 metadata ingestion."""

    base_url: str = "s3://inaturalist-open-data/"
    sources: dict[str, str] = field(
        default_factory=lambda: {
            "downloads": "observations.csv.gz",
            "taxa": "taxa.csv.gz",
            "observers": "observers.csv.gz",
            "photos": "photos.csv.gz",
        }
    )


@dataclass
class FeaturesConfig:
    """Configuration for feature engineering sets."""

    sets: dict[str, dict[str, Any]] = field(
        default_factory=lambda: {
            "train_val": {
                "cutoff_date": date(2023, 1, 1),
                "label_window_days": 365,
                "scraped_at": date(2026, 3, 1),
                "score_window_days": 7,
                "max_val_size": 30000,
                "val_window_days": 410,
                "max_test_size": 100000,
                "gap_days": 30,
            },
            "full": {
                "cutoff_date": date(2024, 1, 1),
                "label_window_days": 365,
                "scraped_at": date(2026, 3, 1),
                "score_window_days": 7,
                "max_val_size": 30000,
                "val_window_days": 410,
                "max_test_size": 100000,
                "gap_days": 30,
            },
        }
    )


@dataclass
class PipelineConfig:
    """Master configuration for the configurable iNat preset."""

    paths: PathsConfig = field(default_factory=PathsConfig)
    ingest: IngestConfig = field(default_factory=IngestConfig)
    api_observations: ApiObservationsConfig = field(
        default_factory=ApiObservationsConfig
    )
    photos: PhotosConfig = field(default_factory=PhotosConfig)
    s3: S3Config = field(default_factory=S3Config)
    features: FeaturesConfig = field(default_factory=FeaturesConfig)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _coerce_dates(d: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        if isinstance(v, str) and k in ("cutoff_date", "scraped_at"):
            out[k] = datetime.strptime(v, "%Y-%m-%d").date()
        else:
            out[k] = v
    return out


def load_inat_config(config_path: str | Path) -> PipelineConfig:
    """Load an iNat preset PipelineConfig from a YAML or JSON file."""
    path = Path(config_path).resolve()
    text = path.read_text()
    data = (
        json.loads(text)
        if path.suffix.lower() == ".json"
        else yaml.safe_load(text) or {}
    )

    cfg = PipelineConfig()
    if "paths" in data:
        cfg.paths = PathsConfig(**data["paths"])
    if "ingest" in data:
        cfg.ingest = IngestConfig(**data["ingest"])
    if "api_observations" in data:
        cfg.api_observations = ApiObservationsConfig(**data["api_observations"])
    if "photos" in data:
        cfg.photos = PhotosConfig(**data["photos"])
    if "s3" in data:
        cfg.s3 = S3Config(**data["s3"])
    if "features" in data and "sets" in data["features"]:
        cfg.features = FeaturesConfig(
            sets={
                name: _coerce_dates(params)
                for name, params in data["features"]["sets"].items()
            }
        )
    return cfg
