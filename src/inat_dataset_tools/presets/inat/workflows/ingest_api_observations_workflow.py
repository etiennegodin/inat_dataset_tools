import asyncio
import logging

from ..app.container import Dependencies
from ....sql_pipeline.db import DuckDBAdapter, DuckDbSQL
from ....inat_client import (
    DuckDbWriter,
    EndpointConfig,
    RateLimiterFetcher,
    make_client,
)
from ....inat_client.registery import OBSERVATIONS_FIELDS

logger = logging.getLogger(__name__)


def execute(deps: Dependencies, rate: int, ignore_not_found: bool) -> None:
    cfg = deps.config.api_observations
    with DuckDBAdapter(deps.RAW_DB_PATH, extensions=deps.DUCKDB_EXTENSIONS) as con:
        sql_api = DuckDbSQL(con, deps.SQL_API_PATH)
        sql_api.execute("create_api_raw_table", table_name=cfg.target_table)

        df = sql_api.fetch_df(
            "fetch_missing_items",
            source_key=cfg.source_key,
            source_table_name=cfg.source_table,
            target_table_name=cfg.target_table,
        )
        items = df[cfg.source_key].to_list()

        if items:
            config = EndpointConfig(
                "observations",
                write_empty_rows=ignore_not_found,
                fields=OBSERVATIONS_FIELDS,
                chunk_size=cfg.chunk_size,
                per_page=cfg.per_page,
            )

            fetcher = RateLimiterFetcher(rate=rate, ignore_not_found=ignore_not_found)

            with DuckDbWriter(con, cfg.target_table, version=deps.version) as writer:
                client = make_client(config, fetcher, writer)
                asyncio.run(client.execute(items))
        else:
            logger.info("All items already requested")

        if cfg.post_stage_scripts:
            sql_stage = DuckDbSQL(con, deps.SQL_STAGE_PATH)
            sql_stage.execute_many(*cfg.post_stage_scripts)
