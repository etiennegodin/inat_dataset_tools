from pathlib import Path

from inat_dataset_tools.db import DuckDBAdapter, DuckDbSQL, LineageTracker


def test_duckdb_sql_and_lineage(tmp_path: Path):
    sql_dir = tmp_path / "sql"
    sql_dir.mkdir()
    (sql_dir / "create_items.sql").write_text(
        "CREATE TABLE items AS SELECT :val AS x;"
    )

    schema_dir = tmp_path / "schema"
    schema_dir.mkdir()
    (schema_dir / "meta.sql").write_text(
        """
        CREATE SCHEMA IF NOT EXISTS meta;
        CREATE TABLE IF NOT EXISTS meta.runs (
            run_id UUID PRIMARY KEY,
            command VARCHAR,
            status VARCHAR,
            config JSON,
            git_hash VARCHAR,
            git_branch VARCHAR,
            started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            ended_at TIMESTAMP,
            error_message VARCHAR
        );
        CREATE TABLE IF NOT EXISTS meta.lineage (
            lineage_id UUID PRIMARY KEY,
            run_id UUID,
            task_name VARCHAR,
            status VARCHAR,
            inputs_hash VARCHAR,
            metadata JSON,
            started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            ended_at TIMESTAMP,
            error_message VARCHAR,
            outputs_path VARCHAR
        );
        """
    )

    db_path = tmp_path / "test.duckdb"
    # Test DuckDBAdapter without remote extension install by directly testing SQL + Lineage
    import duckdb

    con = duckdb.connect(str(db_path))
    for f in sorted(schema_dir.glob("*.sql")):
        con.execute(f.read_text())

    adapter = DuckDBAdapter.__new__(DuckDBAdapter)
    adapter.db_path = db_path
    adapter.schema_path = None
    adapter.read_only = False
    adapter._con = con
    adapter._attached_aliases = set()

    sql = DuckDbSQL(adapter, sql_dir)
    sql.execute("create_items", params={"val": 42})
    rows = sql.fetch_df_query("SELECT x FROM items")
    assert rows["x"].tolist() == [42]

    tracker = LineageTracker(adapter)
    tracker.start_run("stage", {"force": False}, "abc123", "main")
    lid = tracker.start_task("stage")
    assert not tracker.is_task_completed("stage")
    tracker.end_task(lid, status="COMPLETED")
    assert tracker.is_task_completed("stage")
    tracker.end_run("COMPLETED")

    con.close()
