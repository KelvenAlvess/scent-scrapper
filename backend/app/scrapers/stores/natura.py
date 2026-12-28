from app.scrapers.base import BaseStoreConnector
from app.scrapers.stores._common import parse_html_product_quote, parse_html_search_cards
from app.scrapers.types import RawOffer, RawPriceQuote


class NaturaConnector(BaseStoreConnector):
    store_slug = "natura"
    store_name = "Natura"
    base_url = "https://www.natura.com.br"
    allowed_domains = ("natura.com.br",)
    min_request_interval = 1.0

    async def search(self, query: str, limit: int = 10) -> list[RawOffer]:
        response = await self.http.get(
            f"{self.base_url}/s/produtos",
            params={"busca": query},
            min_request_interval=self.min_request_interval,
        )
        return parse_html_search_cards(
            response.text,
            store_slug=self.store_slug,
            base_url=self.base_url,
            card_selector="[data-testid='product-card'], .product-card",
            title_selector="[data-testid='product-title'], .product-title, h2, h3",
            link_selector="a[href]",
            price_selector="[data-testid='product-price'], .product-price, .price",
            limit=limit,
        )

    async def fetch_listing(self, url: str) -> RawPriceQuote:
        response = await self.http.get(url, min_request_interval=self.min_request_interval)
        return parse_html_product_quote(
            response.text,
            url=url,
            store_slug=self.store_slug,
            title_selectors=("h1[data-testid='product-title']", "h1"),
            price_selectors=(
                "[data-testid='product-price']",
                ".price-box",
                ".product-price",
                ".price",
            ),
        )
