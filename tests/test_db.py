from pathlib import Path

import pytest

from inat_dataset_tools.exceptions import DBConnectionError
from inat_dataset_tools.sql_pipeline.db import DuckDBAdapter, DuckDbSQL, LineageTracker


def test_duckdb_sql_and_lineage(tmp_path: Path):
    sql_dir = tmp_path / "sql"
    sql_dir.mkdir()
    (sql_dir / "create_items.sql").write_text("CREATE TABLE items AS SELECT :val AS x;")

    db_path = tmp_path / "test.duckdb"
    with DuckDBAdapter(db_path) as adapter:
        sql = DuckDbSQL(adapter, sql_dir)
        sql.execute("create_items", params={"val": 42})
        rows = sql.fetch_df_query("SELECT x FROM items")
        assert rows["x"].tolist() == [42]

        tracker = LineageTracker(adapter)
        tracker.ensure_schema()
        tracker.start_run("stage", {"force": False}, "abc123", "main")
        lid = tracker.start_task("stage", inputs_hash="h1")
        assert not tracker.is_task_completed("stage", inputs_hash="h1")
        tracker.end_task(lid, status="COMPLETED")
        assert tracker.is_task_completed("stage", inputs_hash="h1")
        assert not tracker.is_task_completed("stage", inputs_hash="h2")
        tracker.end_run("COMPLETED")


def test_adapter_exposes_raw_connection_only_while_open(tmp_path: Path):
    adapter = DuckDBAdapter(tmp_path / "test.duckdb")

    with pytest.raises(DBConnectionError):
        _ = adapter.raw_connection

    with adapter:
        assert adapter.raw_connection.execute("SELECT 1").fetchone() == (1,)

    with pytest.raises(DBConnectionError):
        _ = adapter.raw_connection
