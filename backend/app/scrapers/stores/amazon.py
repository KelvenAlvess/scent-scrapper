import re
from urllib.parse import urljoin

from selectolax.parser import HTMLParser

from app.scrapers.base import BaseStoreConnector
from app.scrapers.html import detect_captcha_or_block, extract_json_ld_products
from app.scrapers.normalizer import (
    extract_perfume_attributes,
    parse_brl_price_to_cents,
    parse_price_text,
)
from app.scrapers.types import ConnectorBlockedError, ParseError, RawOffer, RawPriceQuote

_ASIN_RE = re.compile(r"/(?:dp|gp/product)/([A-Z0-9]{10})(?:[/?#]|$)", re.IGNORECASE)


class AmazonBrazilConnector(BaseStoreConnector):
    store_slug = "amazon-br"
    store_name = "Amazon Brasil"
    base_url = "https://www.amazon.com.br"
    allowed_domains = ("amazon.com.br",)
    min_request_interval = 2.5

    def _extract_asin(self, url: str) -> str | None:
        match = _ASIN_RE.search(url)
        return match.group(1).upper() if match else None

    async def search(self, query: str, limit: int = 10) -> list[RawOffer]:
        response = await self.http.get(
            f"{self.base_url}/s",
            params={"k": query, "i": "beauty"},
            min_request_interval=self.min_request_interval,
        )
        html = response.text
        if detect_captcha_or_block(html):
            raise ConnectorBlockedError("Amazon Brasil retornou verificação anti-bot/CAPTCHA.")

        tree = HTMLParser(html)
        offers: list[RawOffer] = []

        for card in tree.css('[data-component-type="s-search-result"][data-asin]'):
            if len(offers) >= limit:
                break
            asin = (card.attributes.get("data-asin") or "").strip().upper()
            if not asin:
                continue

            title_node = card.css_first("h2 span") or card.css_first("h2")
            raw_title = title_node.text(strip=True) if title_node else ""
            if not raw_title:
                continue

            link_node = card.css_first("h2 a") or card.css_first("a.a-link-normal")
            href = (link_node.attributes.get("href") or "") if link_node else ""
            product_url = f"{self.base_url}/dp/{asin}"
            if href and "/dp/" in href:
                maybe_asin = self._extract_asin(urljoin(self.base_url, href))
                if maybe_asin:
                    product_url = f"{self.base_url}/dp/{maybe_asin}"

            price_node = card.css_first(".a-price .a-offscreen")
            price_cash_cents = (
                parse_brl_price_to_cents(price_node.text(strip=True)) if price_node else None
            )
            img_node = card.css_first("img.s-image")
            image_url = img_node.attributes.get("src") if img_node else None

            offers.append(
                RawOffer(
                    store_slug=self.store_slug,
                    url=product_url,
                    raw_title=raw_title,
                    price_cash_cents=price_cash_cents,
                    in_stock=price_cash_cents is not None,
                    external_sku=asin,
                    image_url=image_url,
                    attributes=extract_perfume_attributes(raw_title),
                )
            )
        return offers

    async def fetch_listing(self, url: str) -> RawPriceQuote:
        asin = self._extract_asin(url)
        target_url = f"{self.base_url}/dp/{asin}" if asin else url
        response = await self.http.get(
            target_url,
            min_request_interval=self.min_request_interval,
        )
        html = response.text
        if detect_captcha_or_block(html):
            raise ConnectorBlockedError(
                f"Amazon Brasil retornou verificação anti-bot/CAPTCHA para {target_url}."
            )

        tree = HTMLParser(html)
        ld_products = extract_json_ld_products(html)
        ld = ld_products[0] if ld_products else {}

        title_node = tree.css_first("#productTitle")
        raw_title = (
            title_node.text(strip=True)
            if title_node and title_node.text(strip=True)
            else ld.get("name")
        )
        if not raw_title:
            raise ParseError(f"Não foi possível extrair título da Amazon em {target_url}")

        price_cash_cents: int | None = ld.get("price_cents")
        for selector in (
            ".priceToPay .a-offscreen",
            "#corePriceDisplay_desktop_feature_div .a-price .a-offscreen",
            "#corePrice_feature_div .a-price .a-offscreen",
        ):
            node = tree.css_first(selector)
            if node and node.text(strip=True):
                parsed = parse_brl_price_to_cents(node.text(strip=True))
                if parsed is not None:
                    price_cash_cents = parsed
                    break

        price_inst_cents: int | None = None
        max_inst: int | None = None
        inst_node = tree.css_first("#installmentCalculator_feature_div, .best-offer-name")
        if inst_node:
            parsed_inst = parse_price_text(inst_node.text(separator=" ", strip=True))
            price_inst_cents = parsed_inst.price_installment_cents
            max_inst = parsed_inst.max_installments

        avail_node = tree.css_first("#availability")
        avail_text = avail_node.text(separator=" ", strip=True).lower() if avail_node else ""
        in_stock = not any(
            marker in avail_text
            for marker in ("não disponível", "nao disponivel", "esgotado", "indisponível")
        )
        if price_cash_cents is None and not avail_text:
            in_stock = False

        return RawPriceQuote(
            store_slug=self.store_slug,
            url=target_url,
            raw_title=str(raw_title),
            price_cash_cents=price_cash_cents,
            price_installment_cents=price_inst_cents,
            max_installments=max_inst,
            in_stock=in_stock,
            external_sku=asin or ld.get("sku"),
        )
