import asyncio
import logging
from typing import Dict, List

import aiohttp
import duckdb
from tqdm.asyncio import tqdm

from .container import Dependencies
from ..sql_pipeline.db import DuckDBAdapter, DuckDbSQL
from ..inat_client import BinaryFetcher, DuckDbWriter, LocalBinaryWriter
from ..presets.inatml.queries.params import IngestPhotosParams

logger = logging.getLogger(__name__)


async def _download_photo(
    session: aiohttp.ClientSession,
    fetcher: BinaryFetcher,
    writer: LocalBinaryWriter,
    db_writer: DuckDbWriter,
    item_id: str,
    subfolder: str | None,
    extension: str,
    size: str,
    base_url: str = "https://inaturalist-open-data.s3.amazonaws.com/photos",
):
    """Orchestrate the download and write of a single photo."""
    url = f"{base_url}/{item_id}/{size}.{extension}"
    filename = f"{item_id}.{extension}"

    # Determine fallbacks
    fallbacks = []
    if extension == "jpg":
        fallbacks = ["jpeg", "png", "JPG", "PNG"]
    elif extension == "jpeg":
        fallbacks = ["jpg", "png", "JPG", "PNG"]

    try:
        data = await fetcher.fetch(session, url, fallbacks=fallbacks)
        if data is None:
            logger.warning("Photo %s not found after trying all fallbacks", item_id)
            return

        await writer.write(data, filename, subfolder=subfolder)
        # Buffering write to DB (optimized for batching)
        await db_writer.write([{"_source_id": item_id, "size": size}])
    except Exception as e:
        logger.error("Failed to download photo %s: %s", item_id, e)


async def worker(
    queue: asyncio.Queue,
    session: aiohttp.ClientSession,
    fetcher: BinaryFetcher,
    writer: LocalBinaryWriter,
    db_writer: DuckDbWriter,
    params: IngestPhotosParams,
    pbar: tqdm,
):
    """Worker task to process items from the queue."""
    while True:
        item = await queue.get()
        if item is None:
            queue.task_done()
            break

        try:
            subfolder = (
                str(item[params.label]) if params.label is not None else None
            )
            await _download_photo(
                session,
                fetcher,
                writer,
                db_writer,
                str(item[params.item_id]),
                subfolder,
                params.extension,
                params.size,
            )
        finally:
            queue.task_done()
            pbar.update(1)


async def execute_async(
    items: List[Dict],
    parent_folder: str,
    target_table:str,
    rate: int,
    params: IngestPhotosParams,
    db_con: duckdb.DuckDBPyConnection,
    version: str,
    concurrency: int,
):
    """Async execution of the photo download batch using a worker pool."""
    fetcher = BinaryFetcher(rate=rate)
    writer = LocalBinaryWriter(parent_folder)
    queue = asyncio.Queue()

    for item in items:
        queue.put_nowait(item)

    # Initialize DB writer once for the session
    async with aiohttp.ClientSession() as session:
        with DuckDbWriter(
            db_con, target_table, version=version, batch_size=100
        ) as db_writer:
            with tqdm(total=len(items), desc="Downloading photos") as pbar:
                workers = [
                    asyncio.create_task(
                        worker(
                            queue,
                            session,
                            fetcher,
                            writer,
                            db_writer,
                            params,
                            pbar,
                        )
                    )
                    for _ in range(concurrency)
                ]

                # Wait for all items to be processed
                await queue.join()

                # Stop workers
                for _ in range(concurrency):
                    queue.put_nowait(None)
                await asyncio.gather(*workers)

    writer.close()


def execute(deps: Dependencies, rate: int | None = None, concurrency: int | None = None) -> None:
    """Workflow entry point to download a list of photos driven by deps.config.photos."""
    pcfg = deps.config.photos
    effective_rate = rate if rate is not None else pcfg.rate
    effective_concurrency = concurrency if concurrency is not None else pcfg.concurrency
    params = IngestPhotosParams(
        extension=pcfg.extension,
        size=pcfg.size,
        item_id=pcfg.item_id,
        label= None if pcfg.label == "None" else pcfg.label ,
    )
    with DuckDBAdapter(
        deps.RAW_DB_PATH,
        schema_path=deps.SQL_SCHEMA_RAW_PATH,
        extensions=deps.DUCKDB_EXTENSIONS,
    ) as con:

        sql_api = DuckDbSQL(con, deps.SQL_API_PATH)

        # Create table if first request
        sql_api.execute("create_api_raw_table",  table_name=pcfg.target_table )

        query = f"""
            SELECT s.*
            FROM {pcfg.source_table} s
            LEFT JOIN {pcfg.target_table} p
                ON CAST(s.{params.item_id} AS VARCHAR) = p.raw_id
            WHERE p.raw_id IS NULL
        """
        df = sql_api.fetch_df_query(query)
        items = df.to_dict(orient="records")

        if not items:
            logger.info("No new photos to download.")
            return

        logger.info("Starting photo download for %d items", len(items))
        asyncio.run(
            execute_async(
                items,
                deps.PHOTO_PARENT_FOLDER,
                pcfg.target_table,
                effective_rate,
                params,
                con._con,
                deps.version,
                effective_concurrency,
            )
        )

    logger.info("Photo download complete.")
