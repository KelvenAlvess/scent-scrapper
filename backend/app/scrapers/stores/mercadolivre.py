import re

from app.core.config import get_settings
from app.scrapers.base import BaseStoreConnector
from app.scrapers.http import ScraperHttpClient
from app.scrapers.normalizer import extract_perfume_attributes, parse_brl_price_to_cents
from app.scrapers.stores._common import parse_html_product_quote
from app.scrapers.types import ConnectorBlockedError, ParseError, RawOffer, RawPriceQuote

_ITEM_ID_RE = re.compile(r"\b(MLB)-?(\d{6,14})\b", re.IGNORECASE)


class MercadoLivreConnector(BaseStoreConnector):
    store_slug = "mercadolivre"
    store_name = "Mercado Livre"
    base_url = "https://www.mercadolivre.com.br"
    allowed_domains = ("mercadolivre.com.br", "produto.mercadolivre.com.br", "mercadolibre.com")
    min_request_interval = 0.5

    def __init__(self, http_client: ScraperHttpClient | None = None) -> None:
        super().__init__(http_client=http_client)
        self._access_token = get_settings().mercadolivre_access_token.strip()

    def _auth_headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self._access_token:
            headers["Authorization"] = f"Bearer {self._access_token}"
        return headers

    def _extract_item_id(self, url: str) -> str | None:
        if "/p/MLB" in url.upper():
            return None
        match = _ITEM_ID_RE.search(url)
        if not match:
            return None
        return f"MLB{match.group(2)}"

    async def search(self, query: str, limit: int = 10) -> list[RawOffer]:
        try:
            response = await self.http.get(
                "https://api.mercadolibre.com/sites/MLB/search",
                params={"q": query, "limit": limit},
                headers=self._auth_headers(),
                min_request_interval=self.min_request_interval,
            )
        except ConnectorBlockedError as exc:
            if not self._access_token:
                raise ConnectorBlockedError(
                    "A API do Mercado Livre exige autenticação OAuth (HTTP 403). "
                    "Configure MERCADOLIVRE_ACCESS_TOKEN no .env para habilitar buscas automáticas."
                ) from exc
            raise
        data = response.json()
        results = data.get("results") or []
        offers: list[RawOffer] = []

        for item in results[:limit]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            permalink = str(item.get("permalink") or "").strip()
            if not title or not permalink:
                continue

            price_cash_cents = parse_brl_price_to_cents(item.get("price"))
            inst = item.get("installments") or {}
            max_inst = None
            inst_total_cents = None
            if isinstance(inst, dict):
                qty = inst.get("quantity")
                amt_cents = parse_brl_price_to_cents(inst.get("amount"))
                if isinstance(qty, int) and qty > 0 and amt_cents is not None:
                    max_inst = qty
                    inst_total_cents = qty * amt_cents

            available_qty = item.get("available_quantity")
            in_stock = True if available_qty is None else int(available_qty) > 0

            offers.append(
                RawOffer(
                    store_slug=self.store_slug,
                    url=permalink,
                    raw_title=title,
                    price_cash_cents=price_cash_cents,
                    price_installment_cents=inst_total_cents,
                    max_installments=max_inst,
                    in_stock=in_stock,
                    external_sku=str(item["id"]) if item.get("id") else None,
                    image_url=item.get("thumbnail"),
                    attributes=extract_perfume_attributes(title),
                )
            )
        return offers

    async def fetch_listing(self, url: str) -> RawPriceQuote:
        item_id = self._extract_item_id(url)
        if item_id:
            try:
                response = await self.http.get(
                    f"https://api.mercadolibre.com/items/{item_id}",
                    headers=self._auth_headers(),
                    min_request_interval=self.min_request_interval,
                )
            except ConnectorBlockedError as exc:
                if not self._access_token:
                    raise ConnectorBlockedError(
                        "A API do Mercado Livre exige autenticação OAuth (HTTP 403). "
                        "Configure MERCADOLIVRE_ACCESS_TOKEN no .env para habilitar buscas "
                        "automáticas."
                    ) from exc
                raise
            data = response.json()
            title = str(data.get("title") or "").strip()
            if not title:
                raise ParseError(f"Resposta da API do Mercado Livre sem título para {item_id}")
            available_qty = int(data.get("available_quantity") or 0)
            status = str(data.get("status") or "active").lower()
            return RawPriceQuote(
                store_slug=self.store_slug,
                url=str(data.get("permalink") or url),
                raw_title=title,
                price_cash_cents=parse_brl_price_to_cents(data.get("price")),
                in_stock=(status == "active" and available_qty > 0),
                external_sku=str(data.get("id") or item_id),
            )

        # Fallback for catalog product pages (/p/MLB...) using JSON-LD / HTML
        response = await self.http.get(
            url,
            min_request_interval=self.min_request_interval,
        )
        return parse_html_product_quote(
            response.text,
            url=url,
            store_slug=self.store_slug,
            title_selectors=("h1.ui-pdp-title", "h1"),
            price_selectors=(".ui-pdp-price__second-line", ".andes-money-amount"),
        )
