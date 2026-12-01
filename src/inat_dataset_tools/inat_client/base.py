import asyncio
import logging
from abc import ABC, abstractmethod
from asyncio import Queue
from itertools import islice
from typing import Any, Iterator

import aiohttp
from tqdm.asyncio import tqdm_asyncio

from .config import EndpointConfig
from .protocols import JsonFetcherProtocol, JsonWriterProtocol

logger = logging.getLogger(__name__)


def _chunked(iterable, n):
    it = iter(iterable)
    while chunk := list(islice(it, n)):
        yield chunk


class BaseInatClient(ABC):
    """
    Shared execution loop: iterate requests → paginate each → write results.
    Subclasses only implement _iter_requests() to control how IDs map to HTTP params.
    """

    def __init__(
        self,
        config: EndpointConfig,
        fetcher: JsonFetcherProtocol,
        writer: JsonWriterProtocol,
    ):
        self.config = config
        self.fetcher = fetcher
        self.writer = writer
        self.queue = Queue()

    @abstractmethod
    def _iter_requests(self, ids: list) -> Iterator[tuple[Any, dict]]:
        """Yield one param-dict per HTTP request (before pagination)."""
        ...

    async def execute(self, ids: list[str]):
        async with aiohttp.ClientSession() as session:
            writer_task = asyncio.create_task(self._consume_queue())

            fetch_tasks = [
                asyncio.create_task(
                    self._fetch_all_pages(session, source_id, base_params)
                )
                for source_id, base_params in self._iter_requests(ids)
            ]

            await tqdm_asyncio.gather(*fetch_tasks)
            await self.queue.join()
            await self.queue.put(None)
            await writer_task

    async def _fetch_all_pages(
        self, session: aiohttp.ClientSession, source_id: Any, base_params: dict
    ) -> None:
        """Producer: fetch all pages for one logical request, enqueue each page."""
        page = 1
        while True:
            params = {**base_params, "page": page, "per_page": self.config.per_page}
            response = await self.fetcher.fetch(session, self.config.url, params)

            results = response.get("results", [])

            if not results:
                if self.config.write_empty_rows:
                    await self.queue.put(
                        [
                            {
                                "_source_id": source_id,
                                "_empty": True,
                            }
                        ]
                    )
                logger.debug("No results for source_id %s", source_id)
                break
            if isinstance(results, list):
                tagged = [
                    {
                        "_source_id": _resolve_id(
                            item, source_id, *self.config.id_fields
                        ),
                        **item,
                    }
                    for item in results
                ]
            else:
                results["_source_id"] = source_id
                tagged = [results]
            try:
                await self.queue.put(tagged)
            except Exception as e:
                logger.error("FAILED to queue result: %s", e)

            total = response.get("total_results", 0)
            if page * self.config.per_page >= total:
                break

            page += 1

    async def _consume_queue(self) -> None:
        """Consumer: drain the queue and delegate to writer."""
        logger.info("Init consumer task")
        processed = 0

        while True:
            page = await self.queue.get()
            if page is None:
                self.queue.task_done()
                logger.info("Writer done, processed %d items", processed)
                break

            batch = page
            while not self.queue.empty():
                next_page = self.queue.get_nowait()
                if next_page is None:
                    await self.queue.put(None)
                    break
                batch = batch + next_page
                self.queue.task_done()

            await self.writer.write(batch)
            processed += len(batch)
            self.queue.task_done()


def _resolve_id(item: dict, source_id: Any, *id_fields: str) -> Any:
    for field in id_fields:
        if (value := item.get(field)) is not None:
            return value
    return source_id
