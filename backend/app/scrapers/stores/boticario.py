from app.scrapers.base import BaseStoreConnector
from app.scrapers.stores._common import (
    parse_html_product_quote,
    parse_html_search_cards,
    parse_vtex_search_results,
)
from app.scrapers.types import RawOffer, RawPriceQuote


class BoticarioConnector(BaseStoreConnector):
    store_slug = "oboticario"
    store_name = "O Boticário"
    base_url = "https://www.boticario.com.br"
    allowed_domains = ("boticario.com.br",)
    min_request_interval = 1.0

    async def search(self, query: str, limit: int = 10) -> list[RawOffer]:
        response = await self.http.get(
            f"{self.base_url}/api/catalog_system/pub/products/search",
            params={"ft": query, "_from": 0, "_to": max(0, limit - 1)},
            headers={"Accept": "application/json"},
            min_request_interval=self.min_request_interval,
        )
        content_type = response.headers.get("content-type", "").lower()
        if "json" in content_type:
            payload = response.json()
            if isinstance(payload, list):
                return parse_vtex_search_results(
                    payload,
                    store_slug=self.store_slug,
                    base_url=self.base_url,
                    limit=limit,
                )

        return parse_html_search_cards(
            response.text,
            store_slug=self.store_slug,
            base_url=self.base_url,
            card_selector=".showcase-item, .product-card",
            title_selector=".showcase-item-title, .product-title, h2, h3",
            link_selector="a[href]",
            price_selector=".item-price, .product-price, .price",
            limit=limit,
        )

    async def fetch_listing(self, url: str) -> RawPriceQuote:
        response = await self.http.get(url, min_request_interval=self.min_request_interval)
        return parse_html_product_quote(
            response.text,
            url=url,
            store_slug=self.store_slug,
            title_selectors=("h1.nproduct-title", "h1[itemprop='name']", "h1"),
            price_selectors=(
                ".nproduct-price-value",
                ".price-pix",
                ".product-price",
                ".price",
            ),
        )
