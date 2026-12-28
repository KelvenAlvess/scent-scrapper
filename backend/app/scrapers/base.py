from abc import ABC, abstractmethod
from urllib.parse import urlsplit

from app.scrapers.http import ScraperHttpClient
from app.scrapers.types import RawOffer, RawPriceQuote


class BaseStoreConnector(ABC):
    store_slug: str
    store_name: str
    base_url: str
    allowed_domains: tuple[str, ...]
    min_request_interval: float = 1.0

    def __init__(self, http_client: ScraperHttpClient | None = None) -> None:
        self.http = http_client or ScraperHttpClient()

    def can_handle_url(self, url: str) -> bool:
        hostname = (urlsplit(url).hostname or "").lower()
        if not hostname:
            return False
        return any(
            hostname == domain or hostname.endswith(f".{domain}")
            for domain in self.allowed_domains
        )

    @abstractmethod
    async def search(self, query: str, limit: int = 10) -> list[RawOffer]:
        """Search offers on the store matching the given text query."""

    @abstractmethod
    async def fetch_listing(self, url: str) -> RawPriceQuote:
        """Fetch current price and stock status for a single product listing URL."""
