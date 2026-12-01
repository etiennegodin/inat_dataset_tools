import logging

import aiohttp

from ..utils.network import BaseRateLimiterFetcher

logger = logging.getLogger(__name__)


class RateLimiterFetcher(BaseRateLimiterFetcher):
    """
    Specialized fetcher for iNaturalist JSON API.
    Handles iNat-specific 'empty' responses for 404s/500s.
    """

    def __init__(
        self,
        rate: int,
        ignore_not_found: bool,
        **kwargs,
    ):
        super().__init__(rate=rate, **kwargs)
        self.ignore_not_found = ignore_not_found

    async def fetch(self, session: aiohttp.ClientSession, url: str, params: dict):
        """Fetch data for multiple IDs in a single request."""

        async def _handle_inat_json(response: aiohttp.ClientResponse):
            if response.status in (404, 500) and self.ignore_not_found:
                logger.debug(
                    "HTTP %d for %s — returning empty response",
                    response.status,
                    url,
                )
                return self._empty_response(params)

            response.raise_for_status()
            return await response.json()

        return await self._fetch_with_retries(
            session, url, _handle_inat_json, params=params, timeout=10
        )

    def _empty_response(self, params: dict) -> dict:
        """Mirrors iNat's response shape so the pipeline never needs to special-case it."""
        return {
            "total_results": 0,
            "page": 1,
            "per_page": params.get("per_page", 0),
            "results": [],
        }


class BinaryFetcher(BaseRateLimiterFetcher):
    """
    Generic fetcher for raw binary data (e.g. photos) with extension fallbacks.
    """

    def __init__(
        self,
        fallback_extensions: list[str] | None = None,
        ignore_not_found: bool = False,
        rate: int = 60,
        period: int = 60,
        max_retries: int = 3,
        base_delay: float = 2.0,
        max_delay: float = 60.0,
        backoff_factor: float = 2.0,
    ):
        super().__init__(
            rate=rate,
            period=period,
            max_retries=max_retries,
            base_delay=base_delay,
            max_delay=max_delay,
            backoff_factor=backoff_factor,
        )
        self.fallback_extensions = fallback_extensions or []
        self.ignore_not_found = ignore_not_found

    async def fetch(
        self,
        session: aiohttp.ClientSession,
        url: str,
        fallbacks: list[str] | None = None,
    ) -> bytes | None:
        async def _handle_binary(response: aiohttp.ClientResponse):
            response.raise_for_status()
            return await response.read()

        extensions = fallbacks if fallbacks is not None else self.fallback_extensions
        try:
            return await self._fetch_with_retries(
                session,
                url,
                _handle_binary,
                fallback_extensions=extensions,
                timeout=30,
            )
        except Exception as e:
            cause = e.__cause__ if isinstance(e, RuntimeError) else e
            is_404 = (
                isinstance(cause, aiohttp.ClientResponseError) and cause.status == 404
            )
            if is_404 and self.ignore_not_found:
                logger.debug("404 for %s — ignoring as requested", url)
                return None
            raise


class MockFetcher:
    def __init__(self, fixture: dict):
        self.fixture = fixture

    async def fetch(self, session: aiohttp.ClientSession, url: str, params: dict):
        return self.fixture
