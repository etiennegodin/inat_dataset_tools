import argparse
import logging
import sys
from argparse import Namespace
from pathlib import Path

from .exceptions import InatDatasetToolsError
from .sql_pipeline import (
    ExportSpec,
    FolderStageConfig,
    SourceSpec,
    SQLPipelineConfig,
    SQLPipelineRunner,
    load_pipeline_config,
)
from .utils import get_git_branch, get_git_hash, init_logger

PRESET_CHOICES = ("inatml",)


def _parse_source_arg(raw: str) -> SourceSpec:
    """Parse --source name=path[:table] into a SourceSpec."""
    if "=" not in raw:
        raise argparse.ArgumentTypeError(
            f"Invalid --source '{raw}'. Expected: name=path or name=db.duckdb:schema.table"
        )
    name, spec = raw.split("=", 1)
    if ".duckdb:" in spec or ".ddb:" in spec:
        db_part, table_part = spec.rsplit(":", 1)
        return SourceSpec(name=name, path=db_part, kind="duckdb", table=table_part)
    return SourceSpec(name=name, path=spec)


def _parse_export_arg(raw: str) -> ExportSpec:
    """Parse --export table_or_query=path into an ExportSpec."""
    if "=" not in raw:
        raise argparse.ArgumentTypeError(
            f"Invalid --export '{raw}'. Expected: source_table=output_path"
        )
    source, out_path = raw.split("=", 1)
    fmt = "csv" if out_path.lower().endswith(".csv") else "parquet"
    return ExportSpec(source=source, path=Path(out_path), format=fmt)


def _build_sql_config(args: Namespace) -> SQLPipelineConfig:
    preset = getattr(args, "preset", None)
    config_file = getattr(args, "config", None)
    has_dirs = any(
        getattr(args, k, None)
        for k in ("raw_dir", "stage_dir", "features_dir")
    )

    if not config_file and not preset and not has_dirs:
        raise ValueError(
            "Provide --config pipeline.yaml, --preset inatml, or at least one of "
            "--raw-dir / --stage-dir / --features-dir."
        )

    if config_file:
        cfg = load_pipeline_config(config_file)
    elif preset == "inatml":
        from .presets.inatml import get_inatml_sql_config

        cfg = get_inatml_sql_config(project_root=Path.cwd())
    else:
        cfg = SQLPipelineConfig(db_path=Path("data/dataset.duckdb"))

    if getattr(args, "db", None):
        cfg.db_path = Path(args.db)
    if getattr(args, "features_db", None):
        cfg.features_db_path = Path(args.features_db)
    if getattr(args, "schema_dir", None):
        cfg.schema_dir = Path(args.schema_dir)
    if getattr(args, "macros_dir", None):
        cfg.macros_dir = Path(args.macros_dir)
    if getattr(args, "raw_dir", None):
        cfg.raw = FolderStageConfig(dir=Path(args.raw_dir))
    if getattr(args, "stage_dir", None):
        cfg.stage = FolderStageConfig(dir=Path(args.stage_dir))
    if getattr(args, "features_dir", None):
        cfg.features = FolderStageConfig(dir=Path(args.features_dir))
    if getattr(args, "source", None):
        cfg.sources.extend(_parse_source_arg(s) for s in args.source)
    if getattr(args, "export", None):
        cfg.exports.extend(_parse_export_arg(e) for e in args.export)
    if getattr(args, "ext", None):
        cfg.extensions = list(dict.fromkeys([*cfg.extensions, *args.ext]))
    if getattr(args, "no_lineage", False):
        cfg.lineage = False

    return cfg


def _add_sql_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", "-c", type=Path, help="Path to pipeline.yaml / .json")
    parser.add_argument(
        "--preset",
        choices=PRESET_CHOICES,
        default=None,
        help="Optional built-in preset defaults (e.g. inatml)",
    )
    parser.add_argument("--db", type=Path, help="Primary DuckDB database path")
    parser.add_argument(
        "--features-db", type=Path, help="Optional separate features DuckDB path"
    )
    parser.add_argument("--schema-dir", type=Path, help="Folder of schema .sql files")
    parser.add_argument("--macros-dir", type=Path, help="Folder of macro .sql files")
    parser.add_argument("--raw-dir", type=Path, help="Folder of raw import .sql files")
    parser.add_argument("--stage-dir", type=Path, help="Folder of staging .sql files")
    parser.add_argument(
        "--features-dir", type=Path, help="Folder of feature .sql files"
    )
    parser.add_argument(
        "--source",
        action="append",
        default=[],
        help="Input source: name=path.csv or name=db.duckdb:schema.table (repeatable)",
    )
    parser.add_argument(
        "--export",
        action="append",
        default=[],
        help="Export target: schema.table=out.parquet (repeatable)",
    )
    parser.add_argument(
        "--ext",
        action="append",
        default=[],
        help="DuckDB extension to load, e.g. httpfs, spatial (repeatable)",
    )
    parser.add_argument(
        "--no-lineage",
        action="store_true",
        help="Disable meta.runs / meta.lineage tracking",
    )
    parser.add_argument(
        "--force",
        "-f",
        action="store_true",
        help="Force execution even if inputs_hash already completed",
    )


def _run_sql_command(stage: str, args: Namespace) -> int:
    cfg = _build_sql_config(args)
    runner = SQLPipelineRunner(cfg)
    force = getattr(args, "force", False)
    if stage == "raw":
        runner.run_raw(force=force)
    elif stage == "stage":
        runner.run_stage(force=force)
    elif stage == "features":
        runner.run_features(force=force)
    else:
        runner.run_all(force=force)
    return 0


def _run_ingest_command(args: Namespace) -> int:
    from .ingest import ApplicationService, Dependencies, PipelineConfig, load_inat_config
    from .presets.inatml import QUERIES_DIR, get_inatml_ingest_config

    project_root = args.project_dir.resolve()
    log_path = project_root / "log.log"
    logger = init_logger(log_path, logging.INFO)

    if getattr(args, "config", None):
        cfg = load_inat_config(args.config)
    elif getattr(args, "preset", None) == "inatml":
        cfg = get_inatml_ingest_config()
    else:
        cfg = PipelineConfig()

    if getattr(args, "db", None):
        cfg.paths.db_path = str(args.db)

    # Default query_dir falls back to presets/inatml when package_root/queries is used
    deps = Dependencies(
        logger=logger,
        project_root=project_root,
        package_root=QUERIES_DIR.parent,
        log_path=log_path,
        version=get_git_hash(short=True),
        git_branch=get_git_branch(),
        config=cfg,
    )
    app = ApplicationService(deps)

    mod = getattr(args, "ingest_module", None) or "all"
    run_id = app.start_run(f"ingest:{mod}", args)
    logger.info("Run ID: %s", run_id)
    try:
        args.ingest_func(args, app)
        app.end_run(status="COMPLETED")
        return 0
    except InatDatasetToolsError as e:
        app.end_run(status="FAILED", error=str(e))
        print(f"✗ {e}", file=sys.stderr)
        return 1
    except Exception as e:
        app.end_run(status="FAILED", error=str(e))
        raise


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="inat-tools",
        description="DuckDB/SQL dataset pipeline and iNaturalist ingestion tools",
    )
    subparsers = parser.add_subparsers(title="commands", dest="command")

    # 1. SQL pipeline domain: inat-tools sql <run|raw|stage|features>
    sql_parser = subparsers.add_parser(
        "sql",
        help="Run project-agnostic DuckDB/SQL folders, sources, and exports",
    )
    sql_sub = sql_parser.add_subparsers(title="sql commands", dest="sql_command")
    for name, help_text in [
        ("run", "Run full SQL pipeline [raw -> stage -> features]"),
        ("raw", "Run raw import SQL folder"),
        ("stage", "Run staging SQL folder"),
        ("features", "Run features SQL folder and exports"),
    ]:
        p = sql_sub.add_parser(name, help=help_text)
        _add_sql_args(p)
        p.set_defaults(func=lambda a, s=name: _run_sql_command(s, a))

    sql_parser.set_defaults(func=lambda a: (sql_parser.print_help() or 0))

    # 2. Ingest domain: inat-tools ingest [local|s3|s3_test|api|photos]
    ingest_parser = subparsers.add_parser(
        "ingest",
        help="Ingest iNaturalist data [local, s3, s3_test, api, photos]",
    )
    ingest_parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path.cwd(),
        help="Target project directory containing data/ (default: .)",
    )
    ingest_parser.add_argument(
        "--config", "-c", type=Path, default=None, help="Optional ingest config YAML/JSON"
    )
    ingest_parser.add_argument(
        "--preset",
        choices=PRESET_CHOICES,
        default=None,
        help="Optional built-in preset defaults (e.g. inatml)",
    )
    ingest_parser.add_argument("--db", type=Path, default=None, help="Override DuckDB path")
    ingest_parser.add_argument("--force", "-f", action="store_true", help="Force re-run")
    ingest_parser.add_argument("--rate", "-r", default=30, type=int, help="API requests/min")
    ingest_parser.add_argument(
        "--ignore_not_found", "-i", action="store_true", help="Ignore 404/500"
    )
    ingest_parser.set_defaults(
        ingest_func=lambda a, app: app.ingest(a),
        func=_run_ingest_command,
    )

    ingest_sub = ingest_parser.add_subparsers(title="ingest modules", dest="ingest_module")

    for mod, help_text in [
        ("local", "Ingest local CSVs into DuckDB"),
        ("s3", "Stream metadata from iNaturalist S3"),
        ("s3_test", "Test S3 connectivity and schemas"),
    ]:
        sp = ingest_sub.add_parser(mod, help=help_text)
        sp.add_argument("--force", "-f", action="store_true", help="Force re-run")
        fn_name = "test_s3" if mod == "s3_test" else f"ingest_{mod}"
        sp.set_defaults(
            ingest_func=lambda a, app, m=fn_name: getattr(app, m)(a),
            func=_run_ingest_command,
        )

    api_p = ingest_sub.add_parser("api", help="Enrich missing items from iNaturalist API")
    api_p.add_argument("--force", "-f", action="store_true", help="Force re-run")
    api_p.add_argument("--rate", "-r", default=30, type=int, help="Requests/min")
    api_p.add_argument("--ignore_not_found", "-i", action="store_true", help="Ignore 404/500")
    api_p.set_defaults(
        ingest_func=lambda a, app: app.ingest_api(a),
        func=_run_ingest_command,
    )

    photos_p = ingest_sub.add_parser("photos", help="Download photos from S3")
    photos_p.add_argument("--force", "-f", action="store_true", help="Force re-run")
    photos_p.add_argument("--rate", "-r", default=None, type=int, help="Requests/min")
    photos_p.add_argument("--concurrency", "-n", default=None, type=int, help="Workers")
    photos_p.set_defaults(
        ingest_func=lambda a, app: app.ingest_photos(a),
        func=_run_ingest_command,
    )

    return parser


def main():
    parser = create_parser()
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )

    try:
        if hasattr(args, "func"):
            sys.exit(args.func(args) or 0)
        parser.print_help()
        sys.exit(0)
    except KeyboardInterrupt:
        print("\nInterrupted by user", file=sys.stderr)
        sys.exit(130)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
