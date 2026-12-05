import re

TABLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")


def _validate_table_name(table_name: str) -> None:
    if not TABLE_NAME.fullmatch(table_name):
        raise ValueError(f"Invalid DuckDB table name: {table_name}")


def ensure_api_raw_table(con, table_name: str) -> None:
    """Create the basic raw API response/request log table."""
    _validate_table_name(table_name)
    schema_name, _, _ = table_name.rpartition(".")
    if schema_name:
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema_name}")
    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            raw_id VARCHAR PRIMARY KEY,
            raw_json JSON,
            scraped_at VARCHAR,
            scraper_version VARCHAR
        )
        """
    )


def fetch_missing_items(
    con,
    *,
    source_key: str,
    source_table: str,
    target_table: str,
    cast_source_key: bool = False,
    select_all: bool = False,
):
    _validate_table_name(source_table)
    _validate_table_name(target_table)
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", source_key):
        raise ValueError(f"Invalid source key: {source_key}")

    source_expr = (
        f"CAST(s.{source_key} AS VARCHAR)" if cast_source_key else f"s.{source_key}"
    )
    target_join_key = "t.raw_id"
    select_expr = "s.*" if select_all else f"DISTINCT {source_expr} AS {source_key}"
    query = f"""
        SELECT {select_expr}
        FROM {source_table} s
        LEFT JOIN {target_table} t ON {source_expr} = {target_join_key}
        WHERE t.raw_id IS NULL
        ORDER BY {source_expr}
    """
    return con.execute(query).fetchdf()
