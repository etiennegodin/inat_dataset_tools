import asyncio
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Union

if TYPE_CHECKING:
    import duckdb

logger = logging.getLogger(__name__)


class NullWriter:
    """No-op writer for dry runs / testing."""

    async def write(self, results: list[dict]):
        pass


class DuckDbWriter:
    """
    Buffered DuckDB writer that offloads blocking inserts to a single-worker executor.
    """

    def __init__(
        self,
        con: "duckdb.DuckDBPyConnection",
        table_name: str,
        version: str = "na",
        batch_size: int = 100,
    ):
        self.con = con
        self.table_name = table_name
        self.version = version
        self.batch_size = batch_size
        self._buffer: list[dict] = []
        self._executor = ThreadPoolExecutor(max_workers=1)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    async def write(self, results: list[dict]):
        """Buffer results and flush if batch size is reached."""
        self._buffer.extend(results)
        if len(self._buffer) >= self.batch_size:
            await self.flush()

    async def flush(self):
        """Offload buffered inserts to thread pool."""
        if not self._buffer:
            return
        batch, self._buffer = self._buffer, []
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(self._executor, self._insert_batch, batch)

    def _insert_batch(self, results: list[dict]) -> None:
        try:
            data = []
            now = str(datetime.now())
            for item in results:
                source_id = item["_source_id"]
                is_empty = item.get("_empty", False)
                raw_json = (
                    None
                    if is_empty
                    else json.dumps(
                        {k: v for k, v in item.items() if k != "_source_id"}
                    )
                )
                data.append((source_id, raw_json, now, self.version))

            self.con.executemany(
                f"INSERT OR IGNORE INTO {self.table_name} VALUES (?, ?, ?, ?)",
                data,
            )
            self.con.commit()
            logger.debug("Inserted batch of %d items", len(results))
        except Exception as e:
            logger.error("DuckDB insert failed: %s", e)
            raise

    def close(self):
        """Final flush and shutdown."""
        if self._buffer:
            self._insert_batch(self._buffer)
            self._buffer = []
        self._executor.shutdown(wait=True)


class LocalBinaryWriter:
    """
    Writes raw bytes to the local filesystem, optionally organized by subfolders.
    """

    def __init__(self, target_dir: Union[str, Path]):
        self.target_dir = Path(target_dir)
        self.target_dir.mkdir(parents=True, exist_ok=True)
        self._executor = ThreadPoolExecutor(max_workers=4)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    async def write(
        self, data: bytes, filename: str, subfolder: str | None = None
    ) -> None:
        """Offload blocking file write to thread pool."""
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(
            self._executor, self._write_sync, data, filename, subfolder
        )

    def _write_sync(
        self, data: bytes, filename: str, subfolder: str | None = None
    ) -> None:
        base_dir = (
            self.target_dir / str(subfolder) if subfolder is not None else self.target_dir
        )
        target_path = base_dir / filename
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with open(target_path, "wb") as f:
            f.write(data)

    def close(self):
        self._executor.shutdown(wait=True)
