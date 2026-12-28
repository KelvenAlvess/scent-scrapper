import re
from urllib.parse import urljoin

from app.scrapers.base import BaseStoreConnector
from app.scrapers.normalizer import extract_perfume_attributes, parse_brl_price_to_cents
from app.scrapers.stores._common import parse_html_product_quote, simplify_house_query
from app.scrapers.types import ParseError, RawOffer, RawPriceQuote

_SHOPIFY_HANDLE_RE = re.compile(r"/products/([^/?#]+)", re.IGNORECASE)


class InTheBoxConnector(BaseStoreConnector):
    store_slug = "inthebox"
    store_name = "In The Box"
    base_url = "https://intheboxperfumes.com.br"
    allowed_domains = ("intheboxperfumes.com.br",)
    min_request_interval = 1.0

    def _extract_handle(self, url: str) -> str | None:
        match = _SHOPIFY_HANDLE_RE.search(url)
        return match.group(1).strip() if match else None

    async def _fetch_suggest(self, query: str, limit: int) -> list[dict]:
        response = await self.http.get(
            f"{self.base_url}/search/suggest.json",
            params={
                "q": query,
                "resources[type]": "product",
                "resources[limit]": limit,
            },
            headers={"Accept": "application/json"},
            min_request_interval=self.min_request_interval,
        )
        payload = response.json()
        products = (
            payload.get("resources", {})
            .get("results", {})
            .get("products", [])
        )
        return [p for p in products if isinstance(p, dict)]

    async def search(self, query: str, limit: int = 10) -> list[RawOffer]:
        simplified = simplify_house_query(query, ("in the box", "inthebox"))
        products = await self._fetch_suggest(query, limit)
        if not products and simplified.lower() != query.strip().lower():
            products = await self._fetch_suggest(simplified, limit)

        offers: list[RawOffer] = []
        for product in products[:limit]:
            raw_title = str(product.get("title") or "").strip()
            handle = str(product.get("handle") or "").strip()
            raw_url = str(product.get("url") or "").strip()
            if not raw_title:
                continue

            if handle:
                product_url = f"{self.base_url}/products/{handle}"
            elif raw_url:
                clean_path = raw_url.split("?", 1)[0]
                product_url = (
                    clean_path
                    if clean_path.startswith("http")
                    else urljoin(self.base_url, clean_path)
                )
            else:
                continue

            price_cash_cents = parse_brl_price_to_cents(
                product.get("price") or product.get("price_min")
            )
            in_stock = bool(product.get("available", True))
            sku = str(product["id"]) if product.get("id") is not None else None
            image_url = str(product["image"]) if product.get("image") else None

            offers.append(
                RawOffer(
                    store_slug=self.store_slug,
                    url=product_url,
                    raw_title=raw_title,
                    price_cash_cents=price_cash_cents,
                    in_stock=in_stock,
                    external_sku=sku,
                    image_url=image_url,
                    attributes=extract_perfume_attributes(raw_title),
                )
            )
        return offers

    async def fetch_listing(self, url: str) -> RawPriceQuote:
        handle = self._extract_handle(url)
        if handle:
            response = await self.http.get(
                f"{self.base_url}/products/{handle}.js",
                headers={"Accept": "application/json"},
                min_request_interval=self.min_request_interval,
            )
            data = response.json()
            title = str(data.get("title") or "").strip()
            if not title:
                raise ParseError(f"Resposta da Shopify sem título para {handle}")

            raw_price = data.get("price")
            if isinstance(raw_price, int) and not isinstance(raw_price, bool) and raw_price > 0:
                price_cash_cents: int | None = raw_price
            else:
                price_cash_cents = parse_brl_price_to_cents(raw_price)

            canonical_url = f"{self.base_url}/products/{handle}"
            return RawPriceQuote(
                store_slug=self.store_slug,
                url=canonical_url,
                raw_title=title,
                price_cash_cents=price_cash_cents,
                in_stock=bool(data.get("available", True)),
                external_sku=str(data["id"]) if data.get("id") is not None else None,
            )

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
