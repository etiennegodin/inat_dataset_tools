import logging
from pathlib import Path
from typing import Any

import duckdb

from ....exceptions import DBConnectionError, DBError

logger = logging.getLogger(__name__)


class DuckDBAdapter:
    def __init__(
        self,
        db_path: str | Path,
        schema_path: Path | None = None,
        read_only: bool = False,
        extensions: list[str] | None = None,
        s3_region: str = "us-east-1",
    ):
        self.db_path = db_path
        self.schema_path = schema_path
        self.read_only = read_only
        self.extensions = list(extensions) if extensions else []
        self.s3_region = s3_region
        self._con: duckdb.DuckDBPyConnection | None = None
        self._attached_aliases: set[str] = set()

    def __enter__(self):
        logger.debug(
            "Connecting to database: %s (read_only=%s)",
            self.db_path,
            self.read_only,
        )
        try:
            self._con = duckdb.connect(
                str(self.db_path),
                read_only=self.read_only,
                config={"allow_unsigned_extensions": "true"},
            )
            self._setup_connection()
            self._init_resources()
        except duckdb.Error as e:
            self.close()
            logger.error("DuckDB connection failed: %s", e)
            raise DBConnectionError(str(e), file=str(self.db_path)) from e
        except Exception:
            self.close()
            raise

        return self

    @property
    def raw_connection(self) -> duckdb.DuckDBPyConnection:
        if self._con is None:
            raise DBConnectionError(
                "Database connection not established. Use within context manager."
            )
        return self._con

    def close(self) -> None:
        if self._con is not None:
            self._con.close()
            self._con = None
            logger.debug("DuckDB connection closed")

    def attach_readonly_database(self, db_path: str | Path, alias: str):
        """Lazily attach another database in read-only mode."""
        if alias in self._attached_aliases:
            return

        logger.info("Attaching database %s as %s (READ_ONLY)", db_path, alias)
        try:
            self.raw_connection.execute(f"ATTACH '{db_path}' AS {alias} (READ_ONLY)")
            self._attached_aliases.add(alias)
        except duckdb.Error as e:
            logger.error("Failed to attach database %s: %s", db_path, e)
            raise DBError(f"Failed to attach {alias}: {e}") from e

    def create_proxy_schemas(
        self, attached_alias: str, ignore_schemas: list = ["meta", "tests"]
    ):
        # Creating a view in database that points to attached db
        schemas = self.raw_connection.execute(
            f"""SELECT schema_name
                    FROM information_schema.schemata
                    WHERE catalog_name = '{attached_alias}'"""
        ).fetchall()

        for (schema,) in schemas:
            if schema in ("main", "information_schema", "pg_catalog"):
                continue
            if schema in ignore_schemas:
                continue

            self.raw_connection.execute(f"CREATE SCHEMA IF NOT EXISTS {schema};")
            tables = self.raw_connection.execute(
                f"""SELECT table_name
                FROM information_schema.tables
                WHERE table_catalog = '{attached_alias}'
                    AND table_schema = '{schema}'"""
            ).fetchall()
            for (table,) in tables:
                # Creating a view in features database that points to raw db
                self.raw_connection.execute(
                    f"""CREATE OR REPLACE VIEW {schema}.{table} AS
                    SELECT *
                    FROM {attached_alias}.{schema}.{table};"""
                )
        # Set search path to prioritize local schemas
        self.raw_connection.execute("SET search_path = 'main';")

    def _setup_connection(self):
        """Install and load configured DuckDB extensions."""
        for ext in self.extensions:
            if ext == "duckpgq":
                self.raw_connection.install_extension("duckpgq", repository="community")
                self.raw_connection.load_extension("duckpgq")
            else:
                self.raw_connection.execute(f"INSTALL {ext}; LOAD {ext};")
                if ext == "httpfs" and self.s3_region:
                    self.raw_connection.execute(f"SET s3_region='{self.s3_region}';")

    def _init_resources(self):
        """Initialize schemas and macros if paths are provided."""
        logger.debug("Initialize schemas and macros if paths are provided.")
        if self.schema_path and self.schema_path.exists():
            self._init_schema()

    def _init_schema(self):
        """Run all .sql files in the schema directory."""
        schema_path = self.schema_path
        if schema_path is None:
            return

        logger.debug(schema_path)
        for sql_file in sorted(schema_path.glob("*.sql")):
            try:
                self.raw_connection.execute(sql_file.read_text())
                logger.debug(f"Ran {sql_file} schema")
            except duckdb.Error as e:
                raise DBError(
                    f"Error initializing schema from {sql_file}: {e}",
                    script=str(sql_file),
                ) from e

    def load_macros(self, macro_path: Path):
        """Run all .sql files in the macros directory."""
        for sql_file in sorted(macro_path.glob("*.sql")):
            try:
                self.raw_connection.execute(sql_file.read_text())
            except duckdb.Error as e:
                raise DBError(
                    f"Error loading macro from {sql_file}: {e}",
                    script=str(sql_file),
                ) from e

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

    def execute(self, query: str, params: Any | None = None, script: str | None = None):
        try:
            return self.raw_connection.execute(query, params)
        except duckdb.Error as e:
            raise DBError(str(e), script=script, details={"params": params}) from e

    def executemany(self, query: str, params: list[tuple]):
        return self.raw_connection.executemany(query, params)

    def commit(self):
        return self.raw_connection.commit()
