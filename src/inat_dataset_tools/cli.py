import argparse
import logging
import sys
from argparse import Namespace
from pathlib import Path

from .app import ApplicationService, Dependencies
from .exceptions import InatDatasetToolsError
from .utils import get_git_branch, get_git_hash, init_logger


def _run_step(fn, args: Namespace, app: ApplicationService) -> int:
    try:
        fn(args, app)
        return 0
    except InatDatasetToolsError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1


def ingest_local_cmd(args: Namespace, app: ApplicationService) -> int:
    return _run_step(lambda a, s: s.ingest_local(a), args, app)


def ingest_s3_cmd(args: Namespace, app: ApplicationService) -> int:
    return _run_step(lambda a, s: s.ingest_s3(a), args, app)


def ingest_photos_cmd(args: Namespace, app: ApplicationService) -> int:
    return _run_step(lambda a, s: s.ingest_photos(a), args, app)


def ingest_s3_test_cmd(args: Namespace, app: ApplicationService) -> int:
    return _run_step(lambda a, s: s.test_s3(a), args, app)


def ingest_api_cmd(args: Namespace, app: ApplicationService) -> int:
    return _run_step(lambda a, s: s.ingest_api(a), args, app)


def ingest_cmd(args: Namespace, app: ApplicationService) -> int:
    return _run_step(lambda a, s: s.ingest(a), args, app)


def stage_cmd(args: Namespace, app: ApplicationService) -> int:
    return _run_step(lambda a, s: s.stage(a), args, app)


def features_cmd(args: Namespace, app: ApplicationService) -> int:
    return _run_step(lambda a, s: s.features(a), args, app)


def add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--force",
        "-f",
        action="store_true",
        help="Force execution even if task was already completed",
    )


def add_ingest_api_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--rate", "-r", default=30, type=int, help="Requests per min")
    parser.add_argument(
        "--ignore_not_found",
        "-i",
        action="store_true",
        help="Ignore not found requests",
    )


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="inat-tools",
        description="iNaturalist dataset ingestion, staging, and feature tools",
    )
    parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path.cwd(),
        help="Target project directory containing data/ (defaults to current working directory)",
    )

    subparsers = parser.add_subparsers(
        title="commands", description="Available commands"
    )

    # Ingest command
    ingest_parser = subparsers.add_parser(
        "ingest",
        help="Ingests data sources [local, s3, s3_test, api, photos]",
    )
    add_common_args(ingest_parser)
    add_ingest_api_args(ingest_parser)
    ingest_parser.set_defaults(func=ingest_cmd)

    ingest_subparsers = ingest_parser.add_subparsers(
        title="module", description="Available modules"
    )

    ingest_local_parser = ingest_subparsers.add_parser(
        "local",
        help="Ingests data from prior local CSV downloads",
    )
    add_common_args(ingest_local_parser)
    ingest_local_parser.set_defaults(func=ingest_local_cmd)

    ingest_s3_parser = ingest_subparsers.add_parser(
        "s3",
        help="Ingests metadata from S3",
    )
    add_common_args(ingest_s3_parser)
    ingest_s3_parser.set_defaults(func=ingest_s3_cmd)

    ingest_s3_test_parser = ingest_subparsers.add_parser(
        "s3_test",
        help="Tests S3 connectivity and schemas",
    )
    add_common_args(ingest_s3_test_parser)
    ingest_s3_test_parser.set_defaults(func=ingest_s3_test_cmd)

    ingest_api_parser = ingest_subparsers.add_parser(
        "api",
        help="Ingest data from iNaturalist API",
    )
    add_common_args(ingest_api_parser)
    add_ingest_api_args(ingest_api_parser)
    ingest_api_parser.set_defaults(func=ingest_api_cmd)

    ingest_photos_parser = ingest_subparsers.add_parser(
        "photos",
        help="Ingests photos from inaturalist-open-data.s3.amazonaws.com",
    )
    add_common_args(ingest_photos_parser)
    ingest_photos_parser.add_argument(
        "--rate", "-r", default=300, type=int, help="Requests per min"
    )
    ingest_photos_parser.add_argument(
        "--concurrency", "-c", default=50, type=int, help="Active connections"
    )
    ingest_photos_parser.set_defaults(func=ingest_photos_cmd)

    # Stage command
    stage_parser = subparsers.add_parser("stage", help="Stage raw db")
    add_common_args(stage_parser)
    stage_parser.set_defaults(func=stage_cmd)

    # Features command
    features_parser = subparsers.add_parser("features", help="Create feature suite")
    add_common_args(features_parser)
    features_parser.set_defaults(func=features_cmd)

    return parser


def main():
    parser = create_parser()
    args = parser.parse_args()

    project_root = args.project_dir.resolve()
    log_path = project_root / "log.log"
    logger = init_logger(log_path, logging.INFO)

    try:
        deps = Dependencies(
            logger=logger,
            project_root=project_root,
            package_root=Path(__file__).resolve().parent,
            log_path=log_path,
            version=get_git_hash(short=True),
            git_branch=get_git_branch(),
        )
    except Exception as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        sys.exit(1)

    app = ApplicationService(deps)

    try:
        if hasattr(args, "func"):
            command_name = sys.argv[1] if len(sys.argv) > 1 else "unknown"
            run_id = app.start_run(command_name, args)
            logger.info("Run ID: %s", run_id)

            exit_code = args.func(args, app)
            status = "COMPLETED" if exit_code in (None, 0) else "FAILED"
            app.end_run(status=status)
            sys.exit(exit_code or 0)
        else:
            parser.print_help()
            sys.exit(0)
    except KeyboardInterrupt:
        app.end_run(status="CANCELLED")
        print("\nInterrupted by user", file=sys.stderr)
        sys.exit(130)
    except Exception as e:
        logger.exception("Unexpected error")
        app.end_run(status="FAILED", error=str(e))
        print(f"Unexpected error: {e}", file=sys.stderr)
        sys.exit(1)
