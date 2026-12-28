from app.scrapers.base import BaseStoreConnector
from app.scrapers.stores._common import (
    parse_html_product_quote,
    parse_html_search_cards,
    simplify_house_query,
)
from app.scrapers.types import RawOffer, RawPriceQuote


class GranadoConnector(BaseStoreConnector):
    store_slug = "granado"
    store_name = "Granado"
    base_url = "https://www.granado.com.br"
    allowed_domains = ("granado.com.br",)
    min_request_interval = 1.0

    async def search(self, query: str, limit: int = 10) -> list[RawOffer]:
        effective_query = simplify_house_query(query, ("granado", "phebo")) or query
        response = await self.http.get(
            f"{self.base_url}/granado/catalogsearch/result",
            params={"q": effective_query},
            min_request_interval=self.min_request_interval,
        )
        return parse_html_search_cards(
            response.text,
            store_slug=self.store_slug,
            base_url=self.base_url,
            card_selector='[data-deco="view-product"], .product-item, .product-card',
            title_selector="a span.line-clamp-2, .product-item-link, .product-name, h2, h3",
            link_selector="a.product-item-link, a[href]",
            price_selector=".price-box, .product-price, .price, div.flex-col.grow",
            sku_attr="data-product-sku",
            limit=limit,
        )

    async def fetch_listing(self, url: str) -> RawPriceQuote:
        response = await self.http.get(url, min_request_interval=self.min_request_interval)
        return parse_html_product_quote(
            response.text,
            url=url,
            store_slug=self.store_slug,
            title_selectors=("h1.page-title span", "h1.page-title", "h1"),
            price_selectors=(".product-info-price", ".price-box", ".price"),
        )
