from __future__ import annotations

import logging
from pathlib import Path

from .config import SourceSpec
from .db.adapters.duckdb_adapter import DuckDBAdapter

logger = logging.getLogger(__name__)


def _format_options(options: dict) -> str:
    if not options:
        return ""
    parts = []
    for k, v in options.items():
        if isinstance(v, bool):
            parts.append(f"{k}={'true' if v else 'false'}")
        elif isinstance(v, (int, float)):
            parts.append(f"{k}={v}")
        else:
            escaped = str(v).replace("'", "''")
            parts.append(f"{k}='{escaped}'")
    return ", " + ", ".join(parts)


def register_sources(con: DuckDBAdapter, sources: list[SourceSpec]) -> None:
    """Attach external DuckDBs and create views for all configured sources."""
    for idx, src in enumerate(sources):
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {src.schema};")
        view_name = f"{src.schema}.{src.name}"

        if src.kind == "duckdb":
            alias = f"src_db_{idx}_{src.name}"
            con.attach_readonly_database(Path(src.path), alias)
            con.execute(
                f"CREATE OR REPLACE VIEW {view_name} AS SELECT * FROM {alias}.{src.table};"
            )
            logger.info("Registered DuckDB source %s -> %s.%s", view_name, alias, src.table)
            continue

        opts = _format_options(src.options)
        path_escaped = str(src.path).replace("'", "''")

        if src.kind == "parquet" or (
            src.kind == "s3" and ".parquet" in str(src.path).lower()
        ):
            fn = "read_parquet"
        elif src.kind == 'shp':
            fn= "ST_Read"
        else:
            fn = "read_csv_auto"

        con.execute(
            f"CREATE OR REPLACE VIEW {view_name} AS SELECT * FROM {fn}('{path_escaped}'{opts});"
        )
        logger.info("Registered %s source %s -> %s", src.kind, view_name, src.path)
