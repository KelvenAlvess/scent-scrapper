import re
from urllib.parse import urljoin

from selectolax.parser import HTMLParser

from app.scrapers.html import (
    detect_captcha_or_block,
    extract_json_ld_item_list_urls,
    extract_json_ld_products,
)
from app.scrapers.normalizer import (
    extract_perfume_attributes,
    parse_brl_price_to_cents,
    parse_price_text,
)
from app.scrapers.types import ConnectorBlockedError, ParseError, RawOffer, RawPriceQuote

_NOISE_CONCENTRATION_RE = re.compile(
    r"\b(?:deo\s+col[oô]nia|col[oô]nia|eau\s+de\s+parfum|eau\s+de\s+toilette|"
    r"eau\s+de\s+cologne|extrait(?:\s+de\s+parfum)?|edp|edt|edc|parfum)\b",
    re.IGNORECASE,
)
_NOISE_VOLUME_RE = re.compile(r"\b\d{2,4}\s*ml\b", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")


def simplify_house_query(query: str, house_terms: tuple[str, ...] = ()) -> str:
    """Remove house brand names, concentrations, and volumes for single-brand storefronts."""
    cleaned = query
    for term in house_terms:
        pattern = re.compile(rf"\b{re.escape(term)}\b", re.IGNORECASE)
        cleaned = pattern.sub(" ", cleaned)
    cleaned = _NOISE_CONCENTRATION_RE.sub(" ", cleaned)
    cleaned = _NOISE_VOLUME_RE.sub(" ", cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    return cleaned or query.strip()


def parse_vtex_search_results(
    payload: list[dict],
    *,
    store_slug: str,
    base_url: str,
    limit: int = 10,
) -> list[RawOffer]:
    offers: list[RawOffer] = []
    for product in payload:
        if len(offers) >= limit:
            break
        if not isinstance(product, dict):
            continue
        product_name = str(product.get("productName") or product.get("name") or "").strip()
        link = str(product.get("link") or "").strip()
        if not link and product.get("linkText"):
            link = urljoin(base_url, f"/{product['linkText']}/p")
        elif link and not link.startswith("http"):
            link = urljoin(base_url, link)

        items = product.get("items") or []
        chosen_item = items[0] if items and isinstance(items[0], dict) else {}
        item_name = str(chosen_item.get("nameComplete") or chosen_item.get("name") or "").strip()
        raw_title = item_name or product_name
        if not raw_title or not link:
            continue

        sku = str(chosen_item.get("itemId") or product.get("productId") or "").strip() or None
        images = chosen_item.get("images") or []
        image_url = (
            images[0].get("imageUrl") if images and isinstance(images[0], dict) else None
        )

        price_cash_cents: int | None = None
        price_inst_cents: int | None = None
        max_inst: int | None = None
        in_stock = True

        sellers = chosen_item.get("sellers") or []
        if sellers and isinstance(sellers[0], dict):
            comm = sellers[0].get("commertialOffer") or {}
            price_cash_cents = parse_brl_price_to_cents(comm.get("Price"))
            avail = comm.get("AvailableQuantity")
            if avail is not None:
                in_stock = int(avail) > 0
            best_inst = None
            for inst in comm.get("Installments") or []:
                if not isinstance(inst, dict):
                    continue
                n_inst = int(inst.get("NumberOfInstallments") or 0)
                total = parse_brl_price_to_cents(inst.get("TotalValuePlusInterestRate"))
                if (
                    n_inst > 1
                    and total is not None
                    and (best_inst is None or n_inst > best_inst[0])
                ):
                    best_inst = (n_inst, total)
            if best_inst:
                max_inst, price_inst_cents = best_inst

        offers.append(
            RawOffer(
                store_slug=store_slug,
                url=link,
                raw_title=raw_title,
                price_cash_cents=price_cash_cents,
                price_installment_cents=price_inst_cents,
                max_installments=max_inst,
                in_stock=in_stock,
                external_sku=sku,
                image_url=image_url,
                attributes=extract_perfume_attributes(raw_title),
            )
        )
    return offers


def parse_html_product_quote(
    html: str,
    *,
    url: str,
    store_slug: str,
    title_selectors: tuple[str, ...] = ("h1.product-title", "h1[itemprop='name']", "h1"),
    price_selectors: tuple[str, ...] = (
        ".price-pix",
        ".pix-price",
        ".product-price",
        ".price-box",
        "[data-testid='price']",
        "[itemprop='price']",
        ".price",
    ),
    out_of_stock_markers: tuple[str, ...] = ("produto esgotado", "indisponível", "avise-me"),
) -> RawPriceQuote:
    if detect_captcha_or_block(html):
        raise ConnectorBlockedError(f"Bloqueio/CAPTCHA detectado em {url}")

    tree = HTMLParser(html)
    json_ld_products = extract_json_ld_products(html)
    ld = json_ld_products[0] if json_ld_products else {}

    title = ld.get("name")
    if not title:
        for selector in title_selectors:
            node = tree.css_first(selector)
            if node and node.text(strip=True):
                title = node.text(strip=True)
                break
    if not title:
        raise ParseError(f"Não foi possível extrair título do produto em {url}")

    price_cash_cents: int | None = ld.get("price_cents")
    price_inst_cents: int | None = None
    max_inst: int | None = None

    price_block_texts: list[str] = []
    for selector in price_selectors:
        for node in tree.css(selector):
            text = node.text(separator=" ", strip=True)
            if text:
                price_block_texts.append(text)
    if price_block_texts:
        parsed_price = parse_price_text(" | ".join(price_block_texts))
        if parsed_price.price_cash_cents is not None:
            # Prefer explicit PIX / cash text extracted from the page over generic JSON-LD.
            joined_lower = " ".join(price_block_texts).lower()
            if price_cash_cents is None or "pix" in joined_lower or "à vista" in joined_lower:
                price_cash_cents = parsed_price.price_cash_cents
        price_inst_cents = parsed_price.price_installment_cents
        max_inst = parsed_price.max_installments

    in_stock = ld.get("in_stock", True)
    lowered_body = (tree.body.text(separator=" ", strip=True) if tree.body else "").lower()
    if any(marker in lowered_body for marker in out_of_stock_markers):
        # Only override to out-of-stock if buy button isn't clearly available.
        buy_btn = tree.css_first("button.buy-button, button[data-testid='buy-button']")
        if buy_btn is None or "disabled" in buy_btn.attributes:
            in_stock = False

    return RawPriceQuote(
        store_slug=store_slug,
        url=url,
        raw_title=str(title),
        price_cash_cents=price_cash_cents,
        price_installment_cents=price_inst_cents,
        max_installments=max_inst,
        in_stock=bool(in_stock),
        external_sku=ld.get("sku"),
    )


def parse_html_search_cards(
    html: str,
    *,
    store_slug: str,
    base_url: str,
    card_selector: str,
    title_selector: str,
    link_selector: str,
    price_selector: str,
    sku_attr: str = "data-sku",
    limit: int = 10,
) -> list[RawOffer]:
    if detect_captcha_or_block(html):
        raise ConnectorBlockedError(f"Bloqueio/CAPTCHA detectado em busca de {store_slug}")

    tree = HTMLParser(html)
    offers: list[RawOffer] = []

    for card in tree.css(card_selector):
        if len(offers) >= limit:
            break
        title_node = card.css_first(title_selector)
        link_node = card.css_first(link_selector)
        if not title_node or not link_node:
            continue

        raw_title = title_node.text(strip=True)
        href = (link_node.attributes.get("href") or "").strip()
        if not raw_title or not href:
            continue
        url = href if href.startswith("http") else urljoin(base_url, href)

        price_node = card.css_first(price_selector)
        price_text = price_node.text(separator=" ", strip=True) if price_node else ""
        parsed_price = parse_price_text(price_text)

        img_node = card.css_first("img")
        image_url = None
        if img_node:
            image_url = img_node.attributes.get("src") or img_node.attributes.get("data-src")

        sku = card.attributes.get(sku_attr) or card.attributes.get("data-product-id")
        in_stock = "esgotado" not in card.text(separator=" ", strip=True).lower()

        offers.append(
            RawOffer(
                store_slug=store_slug,
                url=url,
                raw_title=raw_title,
                price_cash_cents=parsed_price.price_cash_cents,
                price_installment_cents=parsed_price.price_installment_cents,
                max_installments=parsed_price.max_installments,
                in_stock=in_stock,
                external_sku=sku.strip() if sku else None,
                image_url=image_url,
                attributes=extract_perfume_attributes(raw_title),
            )
        )

    if offers:
        return offers

    # Fallback: structured ItemList JSON-LD
    for item in extract_json_ld_item_list_urls(html)[:limit]:
        raw_title = item["name"]
        offers.append(
            RawOffer(
                store_slug=store_slug,
                url=(
                    item["url"]
                    if item["url"].startswith("http")
                    else urljoin(base_url, item["url"])
                ),
                raw_title=raw_title,
                price_cash_cents=item["price_cents"],
                in_stock=item["in_stock"],
                external_sku=item["sku"],
                image_url=item["image"],
                attributes=extract_perfume_attributes(raw_title),
            )
        )
    return offers
