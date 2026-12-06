from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml


@dataclass
class SourceSpec:
    """Declarative input source exposed as a DuckDB view."""

    name: str
    path: Path | str
    kind: Literal["csv", "parquet", "duckdb", "s3"] | None = None
    table: str | None = None
    schema: str = "sources"
    options: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind is None:
            self.kind = infer_source_kind(str(self.path), self.table)
        if self.kind == "duckdb" and not self.table:
            raise ValueError(f"DuckDB source '{self.name}' requires 'table'.")


@dataclass
class StepSpec:
    """Optional per-script override inside a SQL folder."""

    script: str
    params: dict[str, Any] = field(default_factory=dict)
    identifiers: dict[str, str] = field(default_factory=dict)
    ignore_params: bool = False


@dataclass
class FolderStageConfig:
    """Configuration for a folder of SQL scripts (raw, stage, or features)."""

    dir: Path
    steps: list[StepSpec] | None = None
    params: dict[str, Any] = field(default_factory=dict)
    identifiers: dict[str, str] = field(default_factory=dict)
    ignore_params: bool = False


@dataclass
class ExportSpec:
    """Output export specification (Parquet or CSV)."""

    source: str
    path: Path
    format: Literal["parquet", "csv"] = "parquet"


@dataclass
class SQLPipelineConfig:
    """Project-agnostic configuration for the DuckDB/SQL pipeline."""

    db_path: Path
    features_db_path: Path | None = None
    extensions: list[str] = field(default_factory=list)
    s3_region: str = "us-east-1"
    schema_dir: Path | None = None
    macros_dir: Path | None = None
    sources: list[SourceSpec] = field(default_factory=list)
    raw: FolderStageConfig | None = None
    stage: FolderStageConfig | None = None
    features: FolderStageConfig | None = None
    params: dict[str, Any] = field(default_factory=dict)
    exports: list[ExportSpec] = field(default_factory=list)
    lineage: bool = True
    schema: FolderStageConfig | None = None


def infer_source_kind(
    path_str: str, table: str | None = None
) -> Literal["csv", "parquet", "duckdb", "s3"]:
    lower = path_str.lower()
    if table is not None or lower.endswith((".duckdb", ".ddb")):
        return "duckdb"
    if lower.startswith("s3://"):
        return "s3"
    if ".parquet" in lower:
        return "parquet"
    return "csv"


def _resolve_path(base_dir: Path, raw_path: str | Path | None) -> Path | None:
    if raw_path is None:
        return None
    p = Path(raw_path)
    return p if p.is_absolute() else (base_dir / p).resolve()


def _parse_folder_stage(
    raw_val: dict[str, Any] | str | None, base_dir: Path
) -> FolderStageConfig | None:
    if raw_val is None:
        return None
    if isinstance(raw_val, (str, Path)):
        return FolderStageConfig(dir=_resolve_path(base_dir, raw_val))

    folder_dir = _resolve_path(base_dir, raw_val["dir"])
    raw_steps = raw_val.get("steps")
    steps: list[StepSpec] | None = None
    if raw_steps is not None:
        steps = []
        for item in raw_steps:
            if isinstance(item, str):
                steps.append(StepSpec(script=item))
            else:
                steps.append(
                    StepSpec(
                        script=item["script"],
                        params=item.get("params", {}),
                        identifiers=item.get("identifiers", {}),
                        ignore_params=item.get("ignore_params", False),
                    )
                )

    return FolderStageConfig(
        dir=folder_dir,
        steps=steps,
        params=raw_val.get("params", {}),
        identifiers=raw_val.get("identifiers", {}),
        ignore_params=raw_val.get("ignore_params", False),
    )


def load_pipeline_config(config_path: str | Path) -> SQLPipelineConfig:
    """Load a SQLPipelineConfig from a YAML or JSON file."""
    path = Path(config_path).resolve()
    base_dir = path.parent
    text = path.read_text()
    data = (
        json.loads(text)
        if path.suffix.lower() == ".json"
        else yaml.safe_load(text) or {}
    )

    sources = []
    for src in data.get("sources", []):
        src_path = src["path"]
        resolved_src_path = (
            src_path
            if str(src_path).startswith("s3://")
            else str(_resolve_path(base_dir, src_path))
        )
        sources.append(
            SourceSpec(
                name=src["name"],
                path=resolved_src_path,
                kind=src.get("kind"),
                table=src.get("table"),
                schema=src.get("schema", "sources"),
                options=src.get("options", {}),
            )
        )

    exports = [
        ExportSpec(
            source=exp["source"],
            path=_resolve_path(base_dir, exp["path"]),
            format=exp.get("format", "parquet"),
        )
        for exp in data.get("exports", [])
    ]

    return SQLPipelineConfig(
        db_path=_resolve_path(base_dir, data.get("db_path", "data/dataset.duckdb")),
        schema=_parse_folder_stage(data.get("schema"), base_dir),
        features_db_path=_resolve_path(base_dir, data.get("features_db_path")),
        extensions=data.get("extensions", []),
        s3_region=data.get("s3_region", "us-east-1"),
        schema_dir=_resolve_path(base_dir, data.get("schema_dir")),
        macros_dir=_resolve_path(base_dir, data.get("macros_dir")),
        sources=sources,
        raw=_parse_folder_stage(data.get("raw"), base_dir),
        stage=_parse_folder_stage(data.get("stage"), base_dir),
        features=_parse_folder_stage(data.get("features"), base_dir),
        params=data.get("params", {}),
        exports=exports,
        lineage=data.get("lineage", True),
    )
