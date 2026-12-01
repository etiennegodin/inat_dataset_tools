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


def _parse_source_arg(raw: str) -> SourceSpec:
    """Parse --source name=path[:table] into a SourceSpec."""
    if "=" not in raw:
        raise argparse.ArgumentTypeError(
            f"Invalid --source '{raw}'. Expected format: name=path or name=db.duckdb:schema.table"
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
            f"Invalid --export '{raw}'. Expected format: source_table=output_path"
        )
    source, out_path = raw.split("=", 1)
    fmt = "csv" if out_path.lower().endswith(".csv") else "parquet"
    return ExportSpec(source=source, path=Path(out_path), format=fmt)


def _build_pipeline_config(args: Namespace) -> SQLPipelineConfig:
    if getattr(args, "config", None):
        cfg = load_pipeline_config(args.config)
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


def _add_sql_pipeline_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", "-c", type=Path, help="Path to pipeline.yaml / .json")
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


def _run_generic(stage: str, args: Namespace) -> int:
    cfg = _build_pipeline_config(args)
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


def _run_inat_preset(args: Namespace) -> int:
    from .presets.inat import ApplicationService, Dependencies, PipelineConfig, load_inat_config

    project_root = args.project_dir.resolve()
    log_path = project_root / "log.log"
    logger = init_logger(log_path, logging.INFO)
    preset_root = Path(__file__).resolve().parent / "presets" / "inat"

    inat_cfg = (
        load_inat_config(args.config)
        if getattr(args, "config", None)
        else PipelineConfig()
    )

    deps = Dependencies(
        logger=logger,
        project_root=project_root,
        package_root=preset_root,
        log_path=log_path,
        version=get_git_hash(short=True),
        git_branch=get_git_branch(),
        config=inat_cfg,
    )
    app = ApplicationService(deps)

    command_name = f"inat:{args.inat_command}"
    run_id = app.start_run(command_name, args)
    logger.info("Run ID: %s", run_id)
    try:
        args.inat_func(args, app)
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
        description="Project-agnostic DuckDB/SQL dataset pipeline & iNaturalist preset tools",
    )
    subparsers = parser.add_subparsers(title="commands", dest="command")

    for name, help_text in [
        ("run", "Run full SQL pipeline [raw -> stage -> features]"),
        ("raw", "Run raw import SQL folder"),
        ("stage", "Run staging SQL folder"),
        ("features", "Run features SQL folder and exports"),
    ]:
        p = subparsers.add_parser(name, help=help_text)
        _add_sql_pipeline_args(p)
        p.set_defaults(func=lambda a, s=name: _run_generic(s, a))

    # iNaturalist preset subcommand
    inat_parser = subparsers.add_parser(
        "inat",
        help="Run iNaturalist-specific preset workflows (from inatML)",
    )
    inat_parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path.cwd(),
        help="Target project directory containing data/ (default: .)",
    )
    inat_parser.add_argument(
        "--config",
        "-c",
        type=Path,
        default=None,
        help="Optional inat_config.yaml / .json overriding tables, paths, and params",
    )
    inat_sub = inat_parser.add_subparsers(title="inat commands", dest="inat_command")

    def _add_common_inat(p: argparse.ArgumentParser):
        p.add_argument("--force", "-f", action="store_true", help="Force re-run")

    def _add_api_args(p: argparse.ArgumentParser):
        p.add_argument("--rate", "-r", default=30, type=int, help="Requests per min")
        p.add_argument(
            "--ignore_not_found", "-i", action="store_true", help="Ignore 404/500"
        )

    ingest_p = inat_sub.add_parser("ingest", help="Ingest iNat data [local, s3, api, photos]")
    _add_common_inat(ingest_p)
    _add_api_args(ingest_p)
    ingest_p.set_defaults(inat_func=lambda a, app: app.ingest(a))
    ingest_sub = ingest_p.add_subparsers(title="ingest module", dest="ingest_module")

    for mod, h in [("local", "Local CSVs"), ("s3", "S3 metadata"), ("s3_test", "Test S3")]:
        sp = ingest_sub.add_parser(mod, help=h)
        _add_common_inat(sp)
        fn_name = "test_s3" if mod == "s3_test" else f"ingest_{mod}"
        sp.set_defaults(inat_func=lambda a, app, m=fn_name: getattr(app, m)(a))

    api_p = ingest_sub.add_parser("api", help="iNaturalist API enrichment")
    _add_common_inat(api_p)
    _add_api_args(api_p)
    api_p.set_defaults(inat_func=lambda a, app: app.ingest_api(a))

    photos_p = ingest_sub.add_parser("photos", help="Download photos from S3")
    _add_common_inat(photos_p)
    photos_p.add_argument("--rate", "-r", default=300, type=int, help="Requests per min")
    photos_p.add_argument("--concurrency", "-c", default=50, type=int, help="Workers")
    photos_p.set_defaults(inat_func=lambda a, app: app.ingest_photos(a))

    inat_stage = inat_sub.add_parser("stage", help="Run iNat staging + graph SQL")
    _add_common_inat(inat_stage)
    inat_stage.set_defaults(inat_func=lambda a, app: app.stage(a))

    inat_feat = inat_sub.add_parser("features", help="Run iNat features + splits")
    _add_common_inat(inat_feat)
    inat_feat.set_defaults(inat_func=lambda a, app: app.features(a))

    inat_parser.set_defaults(
        func=lambda a: _run_inat_preset(a)
        if hasattr(a, "inat_func")
        else (inat_parser.print_help() or 0)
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
