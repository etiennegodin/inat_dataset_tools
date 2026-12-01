"""
inat_dataset_tools: Shared iNaturalist dataset ingestion, staging, SQL, and feature tools.
"""

from .db import DBConnection, DuckDBAdapter, DuckDbSQL, LineageTracker, SQLEngine
from .inat_client import (
    BaseRateLimiterFetcher,
    BatchEndpointClient,
    BinaryFetcher,
    BinaryFetcherProtocol,
    BinaryWriterProtocol,
    DuckDbWriter,
    EndpointConfig,
    JsonFetcherProtocol,
    JsonWriterProtocol,
    LocalBinaryWriter,
    MockFetcher,
    NullWriter,
    ParametrizedEndpointClient,
    PhotoClient,
    PhotoConfig,
    RateLimiterFetcher,
    make_client,
)

__all__ = [
    "DBConnection",
    "DuckDBAdapter",
    "DuckDbSQL",
    "LineageTracker",
    "SQLEngine",
    "BaseRateLimiterFetcher",
    "BatchEndpointClient",
    "BinaryFetcher",
    "BinaryFetcherProtocol",
    "BinaryWriterProtocol",
    "DuckDbWriter",
    "EndpointConfig",
    "JsonFetcherProtocol",
    "JsonWriterProtocol",
    "LocalBinaryWriter",
    "MockFetcher",
    "NullWriter",
    "ParametrizedEndpointClient",
    "PhotoClient",
    "PhotoConfig",
    "RateLimiterFetcher",
    "make_client",
]
