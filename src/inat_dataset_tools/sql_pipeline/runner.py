from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from .config import ExportSpec, FolderStageConfig, SQLPipelineConfig, StepSpec
from .db.adapters.duckdb_adapter import DuckDBAdapter
from .db.lineage import LineageTracker
from .db.sql import DuckDbSQL
from .sources import register_sources

logger = logging.getLogger(__name__)


class SQLPipelineRunner:
    """Executes declarative sources, ordered SQL folders, and exports."""

    def __init__(self, config: SQLPipelineConfig):
        self.config = config

    def _resolve_steps(self, stage_cfg: FolderStageConfig) -> list[StepSpec]:
        if stage_cfg.steps is not None:
            return stage_cfg.steps
        if not stage_cfg.dir.exists():
            raise FileNotFoundError(f"SQL folder not found: {stage_cfg.dir}")
        return [StepSpec(script=p.stem) for p in sorted(stage_cfg.dir.glob("*.sql"))]

    def _compute_inputs_hash(
        self, stage_name: str, stage_cfg: FolderStageConfig, steps: list[StepSpec]
    ) -> str:
        hasher = hashlib.sha256()
        hasher.update(stage_name.encode())

        for step in steps:
            script_name = (
                step.script[:-4] if step.script.endswith(".sql") else step.script
            )
            sql_path = stage_cfg.dir / f"{script_name}.sql"
            if sql_path.exists():
                hasher.update(sql_path.name.encode())
                hasher.update(sql_path.read_bytes())

        schema_steps = []
        if self.config.schema is not None:
            schema_steps = self._resolve_steps(self.config.schema)
            for step in schema_steps:
                script_name = (
                    step.script[:-4] if step.script.endswith(".sql") else step.script
                )
                sql_path = self.config.schema.dir / f"{script_name}.sql"
                if not sql_path.exists():
                    raise FileNotFoundError(f"SQL script not found: {sql_path}")
                hasher.update(b"schema:")
                hasher.update(sql_path.name.encode())
                hasher.update(sql_path.read_bytes())

        payload = {
            "global_params": self.config.params,
            "stage_params": stage_cfg.params,
            "stage_identifiers": stage_cfg.identifiers,
            "schema": (
                {
                    "params": self.config.schema.params,
                    "identifiers": self.config.schema.identifiers,
                    "ignore_params": self.config.schema.ignore_params,
                    "steps": [
                        {
                            "script": step.script,
                            "params": step.params,
                            "identifiers": step.identifiers,
                            "ignore_params": step.ignore_params,
                        }
                        for step in schema_steps
                    ],
                }
                if self.config.schema is not None
                else None
            ),
            "steps": [
                {
                    "script": s.script,
                    "params": s.params,
                    "identifiers": s.identifiers,
                    "ignore_params": s.ignore_params,
                }
                for s in steps
            ],
            "sources": [
                {"name": s.name, "path": str(s.path), "kind": s.kind, "table": s.table}
                for s in self.config.sources
            ],
        }
        hasher.update(json.dumps(payload, sort_keys=True, default=str).encode())
        return hasher.hexdigest()[:16]

    def _run_folder(
        self,
        con: DuckDBAdapter,
        stage_cfg: FolderStageConfig,
        steps: list[StepSpec],
    ) -> None:
        for step in steps:
            script_name = (
                step.script[:-4] if step.script.endswith(".sql") else step.script
            )
            ignore_params = stage_cfg.ignore_params or step.ignore_params
            sql_engine = DuckDbSQL(con, stage_cfg.dir, ignore_params=ignore_params)
            merged_params: dict[str, Any] = {
                **self.config.params,
                **stage_cfg.params,
                **step.params,
            }
            merged_identifiers = {
                **stage_cfg.identifiers,
                **step.identifiers,
            }
            sql_engine.execute(
                script_name,
                params=merged_params or None,
                **merged_identifiers,
            )

    def _execute_stage(
        self,
        stage_name: str,
        stage_cfg: FolderStageConfig | None,
        db_path: Path,
        force: bool = False,
        attach_raw_db: Path | None = None,
        run_exports: bool = False,
    ) -> None:
        if stage_cfg is None:
            logger.info("Skipping '%s' (not configured).", stage_name)
            return

        db_path.parent.mkdir(parents=True, exist_ok=True)
        steps = self._resolve_steps(stage_cfg)
        inputs_hash = self._compute_inputs_hash(stage_name, stage_cfg, steps)

        with DuckDBAdapter(
            db_path,
            schema_path=self.config.schema_dir,
            extensions=self.config.extensions,
            s3_region=self.config.s3_region,
        ) as con:
            tracker: LineageTracker | None = None
            lineage_id = None

            if self.config.lineage:
                tracker = LineageTracker(con)
                tracker.ensure_schema()
                if not force and tracker.is_task_completed(stage_name, inputs_hash):
                    logger.info(
                        "Skipping '%s' (inputs_hash=%s already completed).",
                        stage_name,
                        inputs_hash,
                    )
                    return
                tracker.start_run(stage_name, self.config.params, "na", "na")
                lineage_id = tracker.start_task(stage_name, inputs_hash=inputs_hash)

            try:
                if self.config.schema is not None:
                    self._run_folder(
                        con,
                        self.config.schema,
                        self._resolve_steps(self.config.schema),
                    )

                if self.config.sources:
                    register_sources(con, self.config.sources)

                if attach_raw_db is not None and attach_raw_db != db_path:
                    con.attach_readonly_database(attach_raw_db, "raw_db")
                    con.create_proxy_schemas(
                        "raw_db", ignore_schemas=["meta", "tests", "sources"]
                    )

                if self.config.macros_dir and self.config.macros_dir.exists():
                    con.load_macros(self.config.macros_dir)

                self._run_folder(con, stage_cfg, steps)

                if run_exports and self.config.exports:
                    self._run_exports(con, self.config.exports)

                if tracker and lineage_id:
                    tracker.end_task(lineage_id, status="COMPLETED")
                    tracker.end_run("COMPLETED")
            except Exception as e:
                if tracker and lineage_id:
                    tracker.end_task(lineage_id, status="FAILED", error=str(e))
                    tracker.end_run("FAILED", error=str(e))
                raise

    def _run_exports(self, con: DuckDBAdapter, exports: list[ExportSpec]) -> None:
        for exp in exports:
            exp.path.parent.mkdir(parents=True, exist_ok=True)
            fmt = "PARQUET" if exp.format == "parquet" else "CSV, HEADER"
            source_expr = (
                f"({exp.source})" if "select " in exp.source.lower() else exp.source
            )
            con.execute(f"COPY {source_expr} TO '{exp.path}' (FORMAT {fmt});")
            logger.info("Exported %s -> %s (%s)", exp.source, exp.path, exp.format)

    def run_raw(self, force: bool = False) -> None:
        self._execute_stage("raw", self.config.raw, self.config.db_path, force=force)

    def run_stage(self, force: bool = False) -> None:
        self._execute_stage(
            "stage", self.config.stage, self.config.db_path, force=force
        )

    def run_features(self, force: bool = False) -> None:
        target_db = self.config.features_db_path or self.config.db_path
        attach_raw = self.config.db_path if self.config.features_db_path else None
        self._execute_stage(
            "features",
            self.config.features,
            target_db,
            force=force,
            attach_raw_db=attach_raw,
            run_exports=True,
        )

    def run_all(self, force: bool = False) -> None:
        self.run_raw(force=force)
        self.run_stage(force=force)
        self.run_features(force=force)
