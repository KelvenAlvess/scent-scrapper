from app.scrapers.base import BaseStoreConnector
from app.scrapers.stores._common import parse_html_product_quote, parse_html_search_cards
from app.scrapers.types import RawOffer, RawPriceQuote


class InTheBoxConnector(BaseStoreConnector):
    store_slug = "inthebox"
    store_name = "In The Box"
    base_url = "https://www.intheboxperfumes.com.br"
    allowed_domains = ("intheboxperfumes.com.br",)
    min_request_interval = 1.0

    async def search(self, query: str, limit: int = 10) -> list[RawOffer]:
        response = await self.http.get(
            f"{self.base_url}/search/",
            params={"q": query},
            min_request_interval=self.min_request_interval,
        )
        return parse_html_search_cards(
            response.text,
            store_slug=self.store_slug,
            base_url=self.base_url,
            card_selector=".js-item-product, .product-card",
            title_selector=".js-item-name, .product-name, h2, h3",
            link_selector="a[href]",
            price_selector=".js-price-display, .price-box, .product-price, .price",
            sku_attr="data-product-id",
            limit=limit,
        )

    async def fetch_listing(self, url: str) -> RawPriceQuote:
        response = await self.http.get(url, min_request_interval=self.min_request_interval)
        return parse_html_product_quote(
            response.text,
            url=url,
            store_slug=self.store_slug,
            title_selectors=("h1.js-product-name", "h1.product-name", "h1"),
            price_selectors=(
                ".js-price-with-discount",
                ".price-pix",
                ".js-price-display",
                ".price-box",
                ".price",
            ),
        )
