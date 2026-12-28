import json
from typing import Any

from selectolax.parser import HTMLParser

from app.scrapers.normalizer import parse_brl_price_to_cents

_BLOCK_MARKERS = (
    "validatecaptcha",
    "digite os caracteres que você vê",
    "digite os caracteres que voce ve",
    "robot check",
    "cf-turnstile",
    "just a moment...",
    "checking your browser before accessing",
    "sorry, we just need to make sure you're not a robot",
)


def detect_captcha_or_block(html: str) -> bool:
    if not html:
        return False
    lowered = html.lower()
    return any(marker in lowered for marker in _BLOCK_MARKERS)


def _iter_json_ld_nodes(data: Any) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    if isinstance(data, list):
        for item in data:
            nodes.extend(_iter_json_ld_nodes(item))
    elif isinstance(data, dict):
        graph = data.get("@graph")
        if isinstance(graph, list):
            nodes.extend(_iter_json_ld_nodes(graph))
        nodes.append(data)
    return nodes


def _parse_availability(value: Any) -> bool:
    if value is None:
        return True
    text = str(value).lower()
    out_markers = ("outofstock", "soldout", "discontinued", "preorder", "esgotado")
    return not any(marker in text for marker in out_markers)


def _extract_image(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and value:
        first = value[0]
        if isinstance(first, str):
            return first
        if isinstance(first, dict) and isinstance(first.get("url"), str):
            return first["url"]
    if isinstance(value, dict) and isinstance(value.get("url"), str):
        return value["url"]
    return None


def _parse_offer(offer: dict[str, Any]) -> tuple[int | None, bool, str | None]:
    price_raw = offer.get("price") or offer.get("lowPrice")
    price_cents = parse_brl_price_to_cents(price_raw)
    in_stock = _parse_availability(offer.get("availability"))
    url = offer.get("url") if isinstance(offer.get("url"), str) else None
    return price_cents, in_stock, url


def extract_json_ld_products(html: str) -> list[dict[str, Any]]:
    if not html:
        return []
    tree = HTMLParser(html)
    products: list[dict[str, Any]] = []

    for script in tree.css('script[type="application/ld+json"]'):
        raw_json = script.text(strip=True)
        if not raw_json:
            continue
        try:
            payload = json.loads(raw_json)
        except json.JSONDecodeError:
            continue

        for node in _iter_json_ld_nodes(payload):
            raw_type = node.get("@type")
            types = raw_type if isinstance(raw_type, list) else [raw_type]
            if not any(t in ("Product", "ProductGroup") for t in types):
                continue

            name = node.get("name")
            if not isinstance(name, str) or not name.strip():
                continue

            offers_field = node.get("offers")
            price_cents: int | None = None
            in_stock = True
            offer_url: str | None = None

            if isinstance(offers_field, dict):
                price_cents, in_stock, offer_url = _parse_offer(offers_field)
            elif isinstance(offers_field, list):
                parsed_offers = [
                    _parse_offer(item) for item in offers_field if isinstance(item, dict)
                ]
                in_stock_offers = [o for o in parsed_offers if o[1] and o[0] is not None]
                chosen = (
                    min(in_stock_offers, key=lambda o: o[0] or 10**12)
                    if in_stock_offers
                    else (parsed_offers[0] if parsed_offers else None)
                )
                if chosen:
                    price_cents, in_stock, offer_url = chosen

            products.append(
                {
                    "name": name.strip(),
                    "sku": str(node["sku"]).strip() if node.get("sku") else None,
                    "url": offer_url
                    or (node.get("url") if isinstance(node.get("url"), str) else None),
                    "image": _extract_image(node.get("image")),
                    "price_cents": price_cents,
                    "in_stock": in_stock,
                }
            )

    return products


def extract_json_ld_item_list_urls(html: str) -> list[dict[str, Any]]:
    if not html:
        return []
    tree = HTMLParser(html)
    results: list[dict[str, Any]] = []
    for script in tree.css('script[type="application/ld+json"]'):
        raw_json = script.text(strip=True)
        if not raw_json:
            continue
        try:
            payload = json.loads(raw_json)
        except json.JSONDecodeError:
            continue
        for node in _iter_json_ld_nodes(payload):
            if node.get("@type") != "ItemList":
                continue
            for element in node.get("itemListElement", []):
                if not isinstance(element, dict):
                    continue
                item = element.get("item", element)
                if isinstance(item, dict) and item.get("name") and item.get("url"):
                    offers = item.get("offers")
                    price_cents = None
                    in_stock = True
                    if isinstance(offers, dict):
                        price_cents, in_stock, _ = _parse_offer(offers)
                    results.append(
                        {
                            "name": str(item["name"]).strip(),
                            "url": str(item["url"]).strip(),
                            "sku": str(item["sku"]).strip() if item.get("sku") else None,
                            "image": _extract_image(item.get("image")),
                            "price_cents": price_cents,
                            "in_stock": in_stock,
                        }
                    )
    return results
