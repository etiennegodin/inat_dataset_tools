"""
Application service - orchestrates dataset ingestion, staging, and feature workflows.
"""

import logging
from typing import Any, Callable, Optional

from ....sql_pipeline.db.adapters.duckdb_adapter import DuckDBAdapter
from ....sql_pipeline.db.lineage import LineageTracker
from ..queries.params import TrainingSplitParams
from ..workflows import (
    features_workflow,
    ingest_api_workflow,
    ingest_local_workflow,
    ingest_photos_workflow,
    ingest_s3_workflow,
    stage_workflow,
    test_s3_workflow,
)
from .container import Dependencies

logger = logging.getLogger(__name__)


class ApplicationService:
    """Orchestrates dataset ingestion, staging, and feature workflows."""

    def __init__(self, deps: Dependencies):
        self.deps = deps
        self.tracker: Optional[LineageTracker] = None

    def start_run(self, command: str, args: Any):
        """Initialize a new run with tracking."""
        self.deps.RAW_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        with DuckDBAdapter(
            self.deps.RAW_DB_PATH,
            schema_path=self.deps.SQL_SCHEMA_RAW_PATH,
            extensions=self.deps.DUCKDB_EXTENSIONS,
        ) as con:
            self.tracker = LineageTracker(con)
            self.tracker.ensure_schema()
            config = vars(args) if hasattr(args, "__dict__") else {}
            self.tracker.start_run(
                command=command,
                config=config,
                git_hash=self.deps.version,
                git_branch=self.deps.git_branch,
            )
        return self.tracker.run_id

    def end_run(self, status: str = "COMPLETED", error: str | None = None):
        """End the current run tracking."""
        if self.tracker:
            with DuckDBAdapter(self.deps.RAW_DB_PATH) as con:
                self.tracker.con = con
                self.tracker.end_run(status, error)

    def track_task(
        self, task_name: str, task_fn: Callable, force: bool = False, *args, **kwargs
    ):
        """Run a task with lineage tracking and idempotent skipping."""
        if not self.tracker:
            return task_fn(*args, **kwargs)

        with DuckDBAdapter(self.deps.RAW_DB_PATH) as con:
            self.tracker.con = con
            if not force and self.tracker.is_task_completed(task_name):
                logger.info(
                    "Skipping task '%s' as it already completed successfully.",
                    task_name,
                )
                return

            lineage_id = self.tracker.start_task(task_name)

        try:
            result = task_fn(*args, **kwargs)
            with DuckDBAdapter(self.deps.RAW_DB_PATH) as con:
                self.tracker.con = con
                self.tracker.end_task(lineage_id, status="COMPLETED")
            return result
        except Exception as e:
            with DuckDBAdapter(self.deps.RAW_DB_PATH) as con:
                self.tracker.con = con
                self.tracker.end_task(lineage_id, status="FAILED", error=str(e))
            raise

    def ingest_local(self, args):
        logger.info("Starting local ingest workflow")
        return self.track_task(
            "ingest_local",
            ingest_local_workflow.execute,
            getattr(args, "force", False),
            self.deps,
        )

    def ingest_s3(self, args):
        logger.info("Starting S3 ingest workflow")
        return self.track_task(
            "ingest_s3",
            ingest_s3_workflow.execute,
            getattr(args, "force", False),
            self.deps,
        )

    def test_s3(self, args):
        logger.info("Starting S3 test workflow")
        return self.track_task(
            "test_s3",
            test_s3_workflow.execute,
            getattr(args, "force", False),
            self.deps,
        )

    def ingest_api(self, args):
        logger.info("Starting API ingest workflow")
        rate = getattr(args, "rate", self.deps.config.ingest.api_rate)
        ignore_not_found = getattr(
            args, "ignore_not_found", self.deps.config.ingest.api_ignore_not_found
        )
        return self.track_task(
            "ingest_api",
            ingest_api_workflow.execute,
            getattr(args, "force", False),
            self.deps,
            rate=rate,
            ignore_not_found=ignore_not_found,
        )

    def ingest_photos(self, args):
        logger.info("Starting photos ingest workflow")
        rate = getattr(args, "rate", self.deps.config.photos.rate)
        concurrency = getattr(args, "concurrency", self.deps.config.photos.concurrency)
        return self.track_task(
            "ingest_photos",
            ingest_photos_workflow.execute,
            getattr(args, "force", False),
            self.deps,
            rate=rate,
            concurrency=concurrency,
        )

    def ingest(self, args):
        logger.info("Starting full ingest workflow")
        self.ingest_local(args)
        self.ingest_s3(args)
        self.ingest_api(args)
        self.ingest_photos(args)

    def stage(self, args):
        logger.info("Starting stage workflow")
        return self.track_task(
            "stage",
            stage_workflow.execute,
            getattr(args, "force", False),
            self.deps,
        )

    def features(self, args=None):
        logger.info("Starting features workflow")
        force = getattr(args, "force", False) if args else False

        def _run_all_features():
            for name, params_dict in self.deps.config.features.sets.items():
                logger.info("Building feature set: %s", name)
                params = TrainingSplitParams(**params_dict)
                features_workflow.execute(self.deps, params, feature_set_name=name)

        return self.track_task(
            "features",
            _run_all_features,
            force,
        )
