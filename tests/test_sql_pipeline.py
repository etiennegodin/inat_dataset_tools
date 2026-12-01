from pathlib import Path

import duckdb

from inat_dataset_tools.sql_pipeline import SQLPipelineRunner, load_pipeline_config


def test_sql_pipeline_yaml_sources_split_db_export_and_lineage(tmp_path: Path):
    # 1. Create an external CSV source and an external DuckDB source
    csv_path = tmp_path / "obs.csv"
    csv_path.write_text("id,taxon_id,label\n1,10,flower\n2,20,leaf\n3,10,flower\n")

    ext_db = tmp_path / "taxa_ext.duckdb"
    ext_con = duckdb.connect(str(ext_db))
    ext_con.execute("CREATE SCHEMA ref;")
    ext_con.execute(
        "CREATE TABLE ref.taxa AS SELECT 10 AS taxon_id, 'Rosa' AS genus "
        "UNION ALL SELECT 20, 'Acer';"
    )
    ext_con.close()

    # 2. Create raw, stage, features, and macros SQL folders
    macros_dir = tmp_path / "sql" / "macros"
    raw_dir = tmp_path / "sql" / "raw"
    stage_dir = tmp_path / "sql" / "stage"
    features_dir = tmp_path / "sql" / "features"
    for d in (macros_dir, raw_dir, stage_dir, features_dir):
        d.mkdir(parents=True)

    (macros_dir / "double_id.sql").write_text(
        "CREATE OR REPLACE MACRO double_id(x) AS x * 2;"
    )
    (raw_dir / "01_load_obs.sql").write_text(
        "CREATE SCHEMA IF NOT EXISTS raw;\n"
        "CREATE OR REPLACE TABLE raw.obs AS SELECT * FROM sources.obs_csv;"
    )
    (stage_dir / "01_enrich.sql").write_text(
        "CREATE SCHEMA IF NOT EXISTS staged;\n"
        "CREATE OR REPLACE TABLE staged.obs_enriched AS\n"
        "SELECT o.id, o.taxon_id, t.genus, o.label\n"
        "FROM raw.obs o JOIN sources.taxa_ref t USING (taxon_id)\n"
        "WHERE o.id >= :min_id;"
    )
    (features_dir / "01_build_features.sql").write_text(
        "CREATE SCHEMA IF NOT EXISTS features;\n"
        "CREATE OR REPLACE TABLE features.training AS\n"
        "SELECT id, double_id(id) AS doubled_id, genus, label\n"
        "FROM staged.obs_enriched;"
    )

    # 3. Write pipeline.yaml (with split features_db + parquet export)
    cfg_path = tmp_path / "pipeline.yaml"
    cfg_path.write_text(
        f"""
db_path: data/dataset.duckdb
features_db_path: data/features_store.duckdb
macros_dir: sql/macros
params:
  min_id: 1
sources:
  - name: obs_csv
    path: {csv_path.name}
  - name: taxa_ref
    path: {ext_db.name}
    table: ref.taxa
raw: sql/raw
stage: sql/stage
features: sql/features
exports:
  - source: features.training
    path: data/out/training.parquet
    format: parquet
"""
    )

    cfg = load_pipeline_config(cfg_path)
    runner = SQLPipelineRunner(cfg)
    runner.run_all()

    out_parquet = tmp_path / "data" / "out" / "training.parquet"
    assert out_parquet.exists()

    df = duckdb.sql(f"SELECT * FROM '{out_parquet}' ORDER BY id").df()
    assert df["id"].tolist() == [1, 2, 3]
    assert df["doubled_id"].tolist() == [2, 4, 6]
    assert df["genus"].tolist() == ["Rosa", "Acer", "Rosa"]

    # 4. Second run with no changes should skip (even if we check lineage table)
    runner.run_all()
    con = duckdb.connect(str(tmp_path / "data" / "dataset.duckdb"), read_only=True)
    raw_runs = con.execute(
        "SELECT COUNT(*) FROM meta.lineage WHERE task_name = 'raw' AND status = 'COMPLETED'"
    ).fetchone()[0]
    con.close()
    assert raw_runs == 1

    # 5. Changing params triggers automatic re-run without --force
    cfg.params["min_id"] = 2
    runner.run_stage()
    runner.run_features()
    df2 = duckdb.sql(f"SELECT * FROM '{out_parquet}' ORDER BY id").df()
    assert df2["id"].tolist() == [2, 3]
