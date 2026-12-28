import asyncio
import time
from urllib.parse import urlsplit

import httpx

from app.core.config import get_settings
from app.scrapers.types import (
    ConnectorBlockedError,
    ConnectorTimeoutError,
    ListingNotFoundError,
    ScraperError,
)


class DomainRateLimiter:
    def __init__(self) -> None:
        self._last_request: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def wait(self, url: str, min_interval_seconds: float) -> None:
        if min_interval_seconds <= 0:
            return
        hostname = (urlsplit(url).hostname or "").lower()
        if not hostname:
            return
        lock = self._locks.setdefault(hostname, asyncio.Lock())
        async with lock:
            now = time.monotonic()
            last = self._last_request.get(hostname, 0.0)
            delay = min_interval_seconds - (now - last)
            if delay > 0:
                await asyncio.sleep(delay)
            self._last_request[hostname] = time.monotonic()


class ScraperHttpClient:
    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float | None = None,
        user_agent: str | None = None,
        rate_limiter: DomainRateLimiter | None = None,
        max_retries: int = 2,
    ) -> None:
        settings = get_settings()
        self._timeout = timeout_seconds or float(settings.scraper_default_timeout_seconds)
        self._user_agent = user_agent or settings.scraper_user_agent
        self._rate_limiter = rate_limiter or DomainRateLimiter()
        self._max_retries = max_retries
        self._external_client = client

    def _default_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "User-Agent": self._user_agent,
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        }
        if extra:
            headers.update(extra)
        return headers

    async def get(
        self,
        url: str,
        *,
        params: dict[str, str | int] | None = None,
        headers: dict[str, str] | None = None,
        min_request_interval: float = 0.0,
    ) -> httpx.Response:
        merged_headers = self._default_headers(headers)

        async def _send(active_client: httpx.AsyncClient) -> httpx.Response:
            last_exc: Exception | None = None
            for attempt in range(self._max_retries + 1):
                await self._rate_limiter.wait(url, min_request_interval)
                try:
                    response = await active_client.get(
                        url,
                        params=params,
                        headers=merged_headers,
                        timeout=self._timeout,
                        follow_redirects=True,
                    )
                except httpx.TimeoutException as exc:
                    last_exc = exc
                    if attempt == self._max_retries:
                        raise ConnectorTimeoutError(f"Timeout ao acessar {url}") from exc
                    await asyncio.sleep(0.25 * (attempt + 1))
                    continue
                except httpx.RequestError as exc:
                    last_exc = exc
                    if attempt == self._max_retries:
                        raise ScraperError(f"Erro de rede ao acessar {url}: {exc}") from exc
                    await asyncio.sleep(0.25 * (attempt + 1))
                    continue

                if response.status_code in (403, 429):
                    raise ConnectorBlockedError(
                        f"Acesso bloqueado (HTTP {response.status_code}) em {url}"
                    )
                if response.status_code == 404:
                    raise ListingNotFoundError(f"Anúncio não encontrado (HTTP 404): {url}")
                if response.status_code >= 500:
                    if attempt == self._max_retries:
                        raise ScraperError(
                            f"Erro do servidor (HTTP {response.status_code}) em {url}"
                        )
                    await asyncio.sleep(0.25 * (attempt + 1))
                    continue
                if response.status_code >= 400:
                    raise ScraperError(f"Erro HTTP {response.status_code} ao acessar {url}")
                return response

            raise ScraperError(f"Falha ao acessar {url}: {last_exc}")

        if self._external_client is not None:
            return await _send(self._external_client)

        async with httpx.AsyncClient() as owned_client:
            return await _send(owned_client)
