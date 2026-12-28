from app.scrapers.base import BaseStoreConnector
from app.scrapers.stores._common import parse_html_product_quote, parse_html_search_cards
from app.scrapers.types import RawOffer, RawPriceQuote


class NuancieloConnector(BaseStoreConnector):
    store_slug = "nuancielo"
    store_name = "Nuancielo"
    base_url = "https://www.nuancielo.com.br"
    allowed_domains = ("nuancielo.com.br",)
    min_request_interval = 1.0

    async def search(self, query: str, limit: int = 10) -> list[RawOffer]:
        response = await self.http.get(
            f"{self.base_url}/busca",
            params={"q": query},
            min_request_interval=self.min_request_interval,
        )
        return parse_html_search_cards(
            response.text,
            store_slug=self.store_slug,
            base_url=self.base_url,
            card_selector=".product-card, .item-product",
            title_selector=".product-name, .item-name, h2, h3",
            link_selector="a[href]",
            price_selector=".price-box, .product-price, .price-pix, .price",
            limit=limit,
        )

    async def fetch_listing(self, url: str) -> RawPriceQuote:
        response = await self.http.get(url, min_request_interval=self.min_request_interval)
        return parse_html_product_quote(
            response.text,
            url=url,
            store_slug=self.store_slug,
            title_selectors=("h1.product-name", "h1.page-title", "h1"),
            price_selectors=(".price-pix", ".pix-price", ".price-box", ".product-price", ".price"),
        )
