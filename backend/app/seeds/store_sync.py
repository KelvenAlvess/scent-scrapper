from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urljoin

from selectolax.parser import HTMLParser
from sqlalchemy import desc, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.text import normalize_search_text, slugify
from app.models.catalog import Brand, Perfume, PerfumeVariant
from app.models.pricing import PriceSnapshot, Store, StoreListing
from app.scrapers.http import ScraperHttpClient
from app.scrapers.normalizer import (
    extract_perfume_attributes,
    parse_brl_price_to_cents,
    parse_price_text,
)
from app.scrapers.types import ScraperError
from app.seeds.br_catalog import build_perfume_slug
from app.seeds.stores import seed_stores

_NON_PERFUME_RE = re.compile(
    r"\b(?:"
    r"sacola|caixa\s+presente|necessaire|vela\s+arom[aá]tica|difusor|"
    r"home\s+spray|sabonete|hidratante|creme\s+corporal|[oó]leo\s+corporal|lo[cç][aã]o"
    r")\b",
    re.IGNORECASE,
)
_VOLUME_SUFFIX_RE = re.compile(r"(?:\s*[-–—]\s*)?\b\d{2,4}\s*ml\b", re.IGNORECASE)
_CONC_SUFFIX_RE = re.compile(
    r"\s+(?:extrait(?:\s+de\s+parfum)?|eau\s+de\s+parfum|eau\s+de\s+toilette|"
    r"eau\s+de\s+cologne|edp|edt|edc|parfum)$",
    re.IGNORECASE,
)
_WS_RE = re.compile(r"\s+")
_NOTES_TIER_PATTERNS: dict[str, re.Pattern[str]] = {
    "top": re.compile(
        r"notas?\s+de\s+(?:topo|sa[ií]da)\s*:?\s*([^.;\n]+)",
        re.IGNORECASE,
    ),
    "heart": re.compile(
        r"notas?\s+de\s+(?:cora[cç][aã]o|corpo)\s*:?\s*([^.;\n]+)",
        re.IGNORECASE,
    ),
    "base": re.compile(
        r"notas?\s+de\s+(?:fundo|base)\s*:?\s*([^.;\n]+)",
        re.IGNORECASE,
    ),
}
_SNAPSHOT_DEDUP_WINDOW = timedelta(hours=12)


def _is_non_perfume_accessory(title: str) -> bool:
    return bool(_NON_PERFUME_RE.search(title))


def _clean_catalog_perfume_name(raw_title: str, house_terms: tuple[str, ...]) -> str:
    cleaned = raw_title.strip()
    for term in house_terms:
        cleaned = re.sub(rf"\b{re.escape(term)}\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = _VOLUME_SUFFIX_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s*[-–—]\s*$", "", cleaned).strip()
    cleaned = _CONC_SUFFIX_RE.sub("", cleaned).strip()
    cleaned = _WS_RE.sub(" ", cleaned).strip(" -–—")
    return cleaned or raw_title.strip()


def _extract_inthebox_metadata(
    title: str,
    body_html: str,
) -> tuple[str | None, dict[str, list[str]]]:
    plain = HTMLParser(body_html).text(separator=" ", strip=True) if body_html else ""
    combined_lower = f"{title} {plain}".lower()

    gender: str | None = None
    if any(tok in combined_lower for tok in ("compartilhável", "compartilhavel", "unissex")):
        gender = "unisex"
    elif "feminino" in combined_lower:
        gender = "feminine"
    elif "masculino" in combined_lower:
        gender = "masculine"

    notes: dict[str, list[str]] = {"top": [], "heart": [], "base": []}
    for tier, pattern in _NOTES_TIER_PATTERNS.items():
        match = pattern.search(plain)
        if not match:
            continue
        raw_items = re.split(r",|\be\b", match.group(1))
        parsed = [item.strip(" .") for item in raw_items if item.strip(" .")]
        notes[tier] = parsed[:12]

    return gender, notes


def _normalize_ean(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = re.sub(r"\D", "", str(raw))
    if 8 <= len(digits) <= 14:
        return digits
    return None


async def _ensure_store(
    session: AsyncSession,
    slug: str,
    *,
    name: str,
    base_url: str,
) -> Store:
    store = await session.scalar(select(Store).where(Store.slug == slug))
    if store is None:
        await seed_stores(session)
        store = await session.scalar(select(Store).where(Store.slug == slug))
    if store is None:
        store = Store(
            name=name,
            slug=slug,
            base_url=base_url,
            connector_type="http",
            is_active=True,
        )
        session.add(store)
        await session.flush()
    return store


async def upsert_synced_offer(
    session: AsyncSession,
    *,
    store: Store,
    brand_name: str,
    country: str | None,
    perfume_name: str,
    concentration: str | None,
    gender: str | None,
    notes: dict[str, list[str]] | None,
    accords: list[str] | None,
    image_url: str | None,
    volume_ml: int,
    packaging_type: str,
    ean_gtin: str | None,
    url: str,
    raw_title: str,
    external_sku: str | None,
    price_cash_cents: int | None,
    price_installment_cents: int | None,
    max_installments: int | None,
    in_stock: bool,
    source: str,
    brand_id_cache: dict[str, Any],
    perfumes_by_brand_name: dict[tuple[Any, str], Perfume],
) -> dict[str, int]:
    stats = {
        "perfumes_created": 0,
        "perfumes_reused": 0,
        "variants_upserted": 0,
        "listings_upserted": 0,
        "snapshots_inserted": 0,
    }
    brand_slug = slugify(brand_name)
    brand_id = brand_id_cache.get(brand_slug)
    if brand_id is None:
        b_stmt = insert(Brand).values(
            name=brand_name,
            slug=brand_slug,
            country=country,
        ).on_conflict_do_nothing(index_elements=["slug"])
        await session.execute(b_stmt)
        await session.flush()
        brand_id = await session.scalar(select(Brand.id).where(Brand.slug == brand_slug))
        brand_id_cache[brand_slug] = brand_id

    name_key = (brand_id, slugify(perfume_name))
    perfume = perfumes_by_brand_name.get(name_key)
    if perfume is None:
        existing_rows = list(
            (await session.scalars(select(Perfume).where(Perfume.brand_id == brand_id))).all()
        )
        for row in existing_rows:
            perfumes_by_brand_name[(brand_id, slugify(row.name))] = row
        perfume = perfumes_by_brand_name.get(name_key)

    if perfume is None:
        p_slug = build_perfume_slug(brand_slug, perfume_name, concentration)
        perfume = await session.scalar(select(Perfume).where(Perfume.slug == p_slug))

    if perfume is None:
        p_slug = build_perfume_slug(brand_slug, perfume_name, concentration)
        perfume = Perfume(
            brand_id=brand_id,
            name=perfume_name,
            slug=p_slug,
            search_text=normalize_search_text(brand_name, perfume_name, concentration),
            concentration=concentration,
            gender=gender,
            notes=notes or {"top": [], "heart": [], "base": []},
            accords=list(accords or []),
            image_url=image_url,
            source=source,
            external_url=url,
        )
        session.add(perfume)
        await session.flush()
        perfumes_by_brand_name[name_key] = perfume
        stats["perfumes_created"] = 1
    else:
        changed = False
        if image_url and not perfume.image_url:
            perfume.image_url = image_url
            changed = True
        if gender and not perfume.gender:
            perfume.gender = gender
            changed = True
        existing_notes = perfume.notes or {}
        if (
            notes
            and not any(existing_notes.get(t) for t in ("top", "heart", "base"))
            and any(notes.get(t) for t in ("top", "heart", "base"))
        ):
            perfume.notes = notes
            changed = True
        if changed:
            await session.flush()
        perfumes_by_brand_name[name_key] = perfume
        stats["perfumes_reused"] = 1

    clean_ean = _normalize_ean(ean_gtin)
    variant = await session.scalar(
        select(PerfumeVariant).where(
            PerfumeVariant.perfume_id == perfume.id,
            PerfumeVariant.volume_ml == volume_ml,
            PerfumeVariant.packaging_type == packaging_type,
        )
    )
    if variant is None:
        variant = PerfumeVariant(
            perfume_id=perfume.id,
            volume_ml=volume_ml,
            packaging_type=packaging_type,
            ean_gtin=clean_ean,
        )
        session.add(variant)
        await session.flush()
    elif clean_ean and not variant.ean_gtin:
        variant.ean_gtin = clean_ean
        await session.flush()
    stats["variants_upserted"] = 1

    listing = await session.scalar(select(StoreListing).where(StoreListing.url == url))
    if listing is None:
        listing = StoreListing(
            variant_id=variant.id,
            store_id=store.id,
            url=url,
            external_sku=external_sku,
            raw_title=raw_title[:400],
            match_confidence=1.0,
            is_verified=True,
            is_active=True,
        )
        session.add(listing)
        await session.flush()
    else:
        listing.variant_id = variant.id
        listing.store_id = store.id
        listing.raw_title = raw_title[:400]
        if external_sku:
            listing.external_sku = external_sku
        listing.match_confidence = 1.0
        listing.is_verified = True
        listing.is_active = True
        await session.flush()
    stats["listings_upserted"] = 1

    if price_cash_cents is not None and price_cash_cents > 0:
        latest = await session.scalar(
            select(PriceSnapshot)
            .where(PriceSnapshot.store_listing_id == listing.id)
            .order_by(desc(PriceSnapshot.captured_at))
            .limit(1)
        )
        should_insert = True
        if latest is not None:
            now = datetime.now(UTC)
            captured = (
                latest.captured_at
                if latest.captured_at.tzinfo is not None
                else latest.captured_at.replace(tzinfo=UTC)
            )
            if (
                latest.price_cash_cents == price_cash_cents
                and latest.in_stock == in_stock
                and (now - captured) < _SNAPSHOT_DEDUP_WINDOW
            ):
                should_insert = False
        if should_insert:
            session.add(
                PriceSnapshot(
                    store_listing_id=listing.id,
                    price_cash_cents=price_cash_cents,
                    price_installment_cents=price_installment_cents,
                    max_installments=max_installments,
                    in_stock=in_stock,
                )
            )
            await session.flush()
            stats["snapshots_inserted"] = 1

    return stats


def _merge_stats(target: dict[str, int], delta: dict[str, int]) -> None:
    for key, val in delta.items():
        target[key] = target.get(key, 0) + val


async def sync_inthebox_catalog(
    session: AsyncSession,
    *,
    http_client: ScraperHttpClient | None = None,
    max_pages: int = 10,
) -> dict[str, int]:
    base_url = "https://intheboxperfumes.com.br"
    client = http_client or ScraperHttpClient()
    store = await _ensure_store(
        session,
        "inthebox",
        name="In The Box",
        base_url=base_url,
    )
    totals = {
        "pages": 0,
        "products_seen": 0,
        "perfumes_created": 0,
        "perfumes_reused": 0,
        "variants_upserted": 0,
        "listings_upserted": 0,
        "snapshots_inserted": 0,
        "skipped": 0,
    }
    brand_cache: dict[str, Any] = {}
    perfume_cache: dict[tuple[Any, str], Perfume] = {}

    for page in range(1, max_pages + 1):
        resp = await client.get(
            f"{base_url}/products.json",
            params={"limit": 250, "page": page},
            headers={"Accept": "application/json"},
            min_request_interval=2.5,
        )
        products = resp.json().get("products") or []
        if not products:
            break
        totals["pages"] += 1

        for product in products:
            if not isinstance(product, dict):
                continue
            totals["products_seen"] += 1
            raw_title = str(product.get("title") or "").strip()
            handle = str(product.get("handle") or "").strip()
            if not raw_title or not handle or _is_non_perfume_accessory(raw_title):
                totals["skipped"] += 1
                continue

            attrs = extract_perfume_attributes(raw_title)
            perfume_name = _clean_catalog_perfume_name(
                raw_title,
                ("in the box", "inthebox"),
            )
            gender, notes = _extract_inthebox_metadata(
                raw_title,
                str(product.get("body_html") or ""),
            )
            images = product.get("images") or []
            image_url = (
                str(images[0].get("src"))
                if images and isinstance(images[0], dict) and images[0].get("src")
                else None
            )

            product_variants = product.get("variants") or []
            if not product_variants:
                totals["skipped"] += 1
                continue

            base_product_url = f"{base_url}/products/{handle}"
            for v in product_variants:
                if not isinstance(v, dict):
                    continue
                v_title = str(v.get("title") or "").strip()
                combined_title = (
                    f"{raw_title} {v_title}"
                    if v_title and v_title.lower() != "default title"
                    else raw_title
                )
                v_attrs = extract_perfume_attributes(combined_title)
                volume_ml = v_attrs.volume_ml or attrs.volume_ml or 100
                packaging = (
                    v_attrs.packaging_type
                    if v_attrs.packaging_type != "regular"
                    else attrs.packaging_type
                )
                price_cents = parse_brl_price_to_cents(v.get("price"))
                in_stock = bool(v.get("available", True))
                sku = str(v.get("sku") or v.get("id") or product.get("id") or "") or None
                listing_url = (
                    f"{base_product_url}?variant={v['id']}"
                    if len(product_variants) > 1 and v.get("id") is not None
                    else base_product_url
                )

                delta = await upsert_synced_offer(
                    session,
                    store=store,
                    brand_name="In The Box",
                    country="Brazil",
                    perfume_name=perfume_name,
                    concentration=v_attrs.concentration or attrs.concentration or "EDP",
                    gender=gender,
                    notes=notes,
                    accords=[],
                    image_url=image_url,
                    volume_ml=volume_ml,
                    packaging_type=packaging,
                    ean_gtin=v.get("barcode"),
                    url=listing_url,
                    raw_title=combined_title,
                    external_sku=sku,
                    price_cash_cents=price_cents,
                    price_installment_cents=None,
                    max_installments=None,
                    in_stock=in_stock,
                    source="store_sync:inthebox",
                    brand_id_cache=brand_cache,
                    perfumes_by_brand_name=perfume_cache,
                )
                _merge_stats(totals, delta)

        if len(products) < 250:
            break

    return totals


async def sync_nuancielo_catalog(
    session: AsyncSession,
    *,
    http_client: ScraperHttpClient | None = None,
    max_pages: int = 10,
) -> dict[str, int]:
    base_url = "https://www.nuancielo.com.br"
    client = http_client or ScraperHttpClient()
    store = await _ensure_store(
        session,
        "nuancielo",
        name="Nuancielo",
        base_url=base_url,
    )
    totals = {
        "pages": 0,
        "products_seen": 0,
        "perfumes_created": 0,
        "perfumes_reused": 0,
        "variants_upserted": 0,
        "listings_upserted": 0,
        "snapshots_inserted": 0,
        "skipped": 0,
    }
    brand_cache: dict[str, Any] = {}
    perfume_cache: dict[tuple[Any, str], Perfume] = {}
    seen_page_urls: set[str] = set()

    for page in range(1, max_pages + 1):
        resp = await client.get(
            f"{base_url}/produtos",
            params={"page": page},
            min_request_interval=1.0,
        )
        tree = HTMLParser(resp.text)
        cards = tree.css(".product-card, .item-product")
        if not cards:
            break

        page_urls: set[str] = set()
        parsed_cards: list[dict[str, Any]] = []
        for card in cards:
            title_node = card.css_first(".product-title, .product-name, .item-name, h2, h3")
            link_node = card.css_first("a[href]")
            if not title_node or not link_node:
                continue
            raw_title = title_node.text(strip=True)
            href = (link_node.attributes.get("href") or "").strip()
            if not raw_title or not href:
                continue
            product_url = href if href.startswith("http") else urljoin(base_url, href)
            page_urls.add(product_url)
            price_node = card.css_first(
                ".product-card-price .price, .price-box, .product-price, .price-pix, .price"
            )
            price_text = price_node.text(separator=" ", strip=True) if price_node else ""
            parsed_price = parse_price_text(price_text)
            img_node = card.css_first("img")
            image_url = (
                (img_node.attributes.get("src") or img_node.attributes.get("data-src"))
                if img_node
                else None
            )
            in_stock = "esgotado" not in card.text(separator=" ", strip=True).lower()
            parsed_cards.append(
                {
                    "raw_title": raw_title,
                    "url": product_url,
                    "parsed_price": parsed_price,
                    "image_url": image_url,
                    "in_stock": in_stock,
                }
            )

        if not page_urls or page_urls.issubset(seen_page_urls):
            break

        seen_page_urls.update(page_urls)
        totals["pages"] += 1

        for item in parsed_cards:
            totals["products_seen"] += 1
            raw_title = item["raw_title"]
            if _is_non_perfume_accessory(raw_title):
                totals["skipped"] += 1
                continue

            attrs = extract_perfume_attributes(raw_title)
            perfume_name = _clean_catalog_perfume_name(raw_title, ("nuancielo",))
            parsed_price = item["parsed_price"]

            delta = await upsert_synced_offer(
                session,
                store=store,
                brand_name="Nuancielo",
                country="Brazil",
                perfume_name=perfume_name.title() if perfume_name.isupper() else perfume_name,
                concentration=attrs.concentration or "EDP",
                gender=None,
                notes={"top": [], "heart": [], "base": []},
                accords=[],
                image_url=item["image_url"],
                volume_ml=attrs.volume_ml or 100,
                packaging_type=attrs.packaging_type,
                ean_gtin=None,
                url=item["url"],
                raw_title=raw_title,
                external_sku=None,
                price_cash_cents=parsed_price.price_cash_cents,
                price_installment_cents=parsed_price.price_installment_cents,
                max_installments=parsed_price.max_installments,
                in_stock=item["in_stock"],
                source="store_sync:nuancielo",
                brand_id_cache=brand_cache,
                perfumes_by_brand_name=perfume_cache,
            )
            _merge_stats(totals, delta)

    return totals


async def sync_store_catalog(
    session: AsyncSession,
    *,
    store_slug: str = "all",
    http_client: ScraperHttpClient | None = None,
    max_pages: int = 10,
) -> dict[str, dict[str, Any]]:
    slug = store_slug.strip().lower()
    if slug not in ("all", "inthebox", "nuancielo"):
        raise ValueError(
            f"Loja '{store_slug}' não suportada para sync-store. Use: all, inthebox ou nuancielo."
        )

    results: dict[str, dict[str, Any]] = {}
    targets: list[tuple[str, Any]] = []
    if slug in ("all", "inthebox"):
        targets.append(("inthebox", sync_inthebox_catalog))
    if slug in ("all", "nuancielo"):
        targets.append(("nuancielo", sync_nuancielo_catalog))

    for target_slug, fn in targets:
        try:
            results[target_slug] = await fn(
                session,
                http_client=http_client,
                max_pages=max_pages,
            )
        except ScraperError as exc:
            if slug != "all":
                raise
            results[target_slug] = {"error": str(exc)}

    return results
