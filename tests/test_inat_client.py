import asyncio
from pathlib import Path

import duckdb

from inat_dataset_tools.inat_client import (
    BatchEndpointClient,
    BinaryFetcher,
    DuckDbWriter,
    EndpointConfig,
    LocalBinaryWriter,
    MockFetcher,
    NullWriter,
    ParametrizedEndpointClient,
    PhotoClient,
    PhotoConfig,
    make_client,
)
from inat_dataset_tools.utils.network import BaseRateLimiterFetcher


def test_make_client_factory():
    fetcher = MockFetcher({"total_results": 0, "results": []})
    writer = NullWriter()

    batch = make_client(EndpointConfig(endpoint="observations"), fetcher, writer)
    assert isinstance(batch, BatchEndpointClient)

    param = make_client(
        EndpointConfig(endpoint="observations", id_param="taxon_id"), fetcher, writer
    )
    assert isinstance(param, ParametrizedEndpointClient)

    photo = make_client(PhotoConfig(), BinaryFetcher(), writer)
    assert isinstance(photo, PhotoClient)


def test_batch_client_with_duckdb_writer(tmp_path: Path):
    db_path = tmp_path / "test.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE raw_obs (
            raw_id VARCHAR PRIMARY KEY,
            raw_json JSON,
            ingested_at VARCHAR,
            version VARCHAR
        )
        """
    )

    fixture = {
        "total_results": 2,
        "results": [
            {"id": 101, "name": "obs1"},
            {"id": 102, "name": "obs2"},
        ],
    }
    config = EndpointConfig(endpoint="observations", fields={"id": True})
    fetcher = MockFetcher(fixture)

    with DuckDbWriter(con, "raw_obs", version="v1", batch_size=1) as writer:
        client = make_client(config, fetcher, writer)
        asyncio.run(client.execute([101, 102]))

    rows = con.execute("SELECT raw_id, version FROM raw_obs ORDER BY raw_id").fetchall()
    con.close()
    assert rows == [("101", "v1"), ("102", "v1")]


def test_local_binary_writer_with_and_without_subfolder(tmp_path: Path):
    async def _run():
        with LocalBinaryWriter(tmp_path) as writer:
            await writer.write(b"abc", "root.jpg")
            await writer.write(b"def", "sub.jpg", subfolder="42")

    asyncio.run(_run())
    assert (tmp_path / "root.jpg").read_bytes() == b"abc"
    assert (tmp_path / "42" / "sub.jpg").read_bytes() == b"def"


def test_swap_extension():
    fetcher = BaseRateLimiterFetcher()
    assert (
        fetcher._swap_extension("https://example.com/123/medium.jpg", ".png")
        == "https://example.com/123/medium.png"
    )
    assert (
        fetcher._swap_extension("https://example.com/123/medium.jpg", "jpeg")
        == "https://example.com/123/medium.jpeg"
    )
