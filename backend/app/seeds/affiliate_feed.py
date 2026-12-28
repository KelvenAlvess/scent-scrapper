from __future__ import annotations

import csv
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import desc, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.text import normalize_search_text, slugify
from app.models.catalog import Brand, Perfume, PerfumeVariant
from app.models.pricing import PriceSnapshot, Store, StoreListing
from app.scrapers.normalizer import (
    extract_perfume_attributes,
    parse_brl_price_to_cents,
    score_offer_match,
)
from app.scrapers.registry import build_default_registry
from app.seeds.br_catalog import build_perfume_slug
from app.seeds.stores import seed_stores

_SNAPSHOT_DEDUP_WINDOW = timedelta(hours=12)

_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "title": ("product_name", "title", "name", "nome", "produto"),
    "brand": ("brand_name", "brand", "marca", "merchant_brand", "manufacturer"),
    "price": ("sale_price", "search_price", "store_price", "price", "preco", "preco_avista"),
    "price_installment": ("price_installment", "installment_price", "preco_parcelado"),
    "max_installments": ("max_installments", "installments", "parcelas"),
    "url": ("aw_deep_link", "merchant_deep_link", "link", "url", "product_url"),
    "ean": ("ean", "gtin", "product_gtin", "barcode", "codigo_barras", "upc"),
    "sku": ("merchant_product_id", "sku", "id", "product_id", "external_sku"),
    "availability": ("in_stock", "availability", "stock_status", "estoque", "disponivel"),
    "image": ("image_link", "aw_image_url", "merchant_image_url", "image_url", "image", "imagem"),
    "volume_ml": ("volume_ml", "volume", "size"),
}


def _detect_delimiter(sample: str) -> str:
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
        return dialect.delimiter
    except csv.Error:
        return ";" if sample.count(";") >= sample.count(",") else ","


def _normalize_ean(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = re.sub(r"\D", "", str(raw))
    return digits if 8 <= len(digits) <= 14 else None


def _parse_availability(value: str | None) -> bool:
    if not value:
        return True
    lowered = value.strip().lower()
    if lowered in ("0", "false", "no", "nao", "não", "out of stock", "out_of_stock", "esgotado"):
        return False
    return not ("indispon" in lowered or "esgotad" in lowered)


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _extract_canonical(raw_dict: dict[str, str]) -> dict[str, str]:
    lowered = {k.strip().lower(): (v or "").strip() for k, v in raw_dict.items() if k}
    out: dict[str, str] = {}
    for canonical, aliases in _FIELD_ALIASES.items():
        for alias in aliases:
            val = lowered.get(alias)
            if val:
                out[canonical] = val
                break
    return out


def _parse_feed_rows(feed_path: Path, limit: int | None = None) -> list[dict[str, str]]:
    suffix = feed_path.suffix.lower()
    rows: list[dict[str, str]] = []

    if suffix == ".xml":
        tree = ET.parse(feed_path)
        root = tree.getroot()
        for elem in root.iter():
            tag = _strip_ns(elem.tag)
            if tag not in ("item", "entry", "product"):
                continue
            raw_dict: dict[str, str] = {}
            for child in list(elem):
                key = _strip_ns(child.tag)
                text = (child.text or "").strip()
                if text and key not in raw_dict:
                    raw_dict[key] = text
                elif key == "link" and child.attrib.get("href"):
                    raw_dict.setdefault(key, child.attrib["href"].strip())
            if raw_dict:
                rows.append(_extract_canonical(raw_dict))
                if limit is not None and len(rows) >= limit:
                    break
        return rows

    with feed_path.open("r", encoding="utf-8-sig", newline="") as handle:
        sample = handle.read(4096)
        handle.seek(0)
        delimiter = _detect_delimiter(sample)
        reader = csv.DictReader(handle, delimiter=delimiter)
        for raw_row in reader:
            rows.append(_extract_canonical(raw_row))
            if limit is not None and len(rows) >= limit:
                break
    return rows


async def _resolve_feed_store(
    session: AsyncSession,
    *,
    store_slug: str | None,
    store_name: str | None,
    store_base_url: str | None,
    sample_url: str,
) -> Store:
    registry = build_default_registry()
    slug = (
        slugify(store_slug)
        if store_slug
        else registry.resolve_slug_for_url(sample_url)
    )
    if not slug:
        parsed = urlsplit(sample_url)
        host = (parsed.hostname or "").lower().removeprefix("www.")
        slug = slugify(host.split(".")[0]) if host else "affiliate-feed"

    store = await session.scalar(select(Store).where(Store.slug == slug))
    if store is None:
        await seed_stores(session)
        store = await session.scalar(select(Store).where(Store.slug == slug))

    if store is None:
        parsed = urlsplit(sample_url)
        inferred_base = (
            f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""
        )
        store = Store(
            name=store_name or slug.replace("-", " ").title(),
            slug=slug,
            base_url=store_base_url or inferred_base or "https://example.com",
            connector_type="affiliate_feed",
            is_active=True,
        )
        session.add(store)
        await session.flush()

    return store


async def import_affiliate_feed(
    session: AsyncSession,
    feed_path: Path,
    *,
    store_slug: str | None = None,
    store_name: str | None = None,
    store_base_url: str | None = None,
    min_confidence: float = 0.72,
    create_missing: bool = False,
    limit: int | None = None,
) -> dict[str, int]:
    rows = _parse_feed_rows(feed_path, limit=limit)
    stats = {
        "rows_read": len(rows),
        "matched_ean": 0,
        "matched_fuzzy": 0,
        "created_perfumes": 0,
        "listings_upserted": 0,
        "snapshots_inserted": 0,
        "unmatched": 0,
        "skipped": 0,
    }
    if not rows:
        return stats

    perfumes = list(
        (await session.scalars(select(Perfume).options(selectinload(Perfume.brand)))).all()
    )
    perfumes_by_brand: dict[str, list[Perfume]] = {}
    for p in perfumes:
        perfumes_by_brand.setdefault(p.brand.slug, []).append(p)

    variants = list((await session.scalars(select(PerfumeVariant))).all())
    variant_by_ean: dict[str, PerfumeVariant] = {
        v.ean_gtin: v for v in variants if v.ean_gtin
    }
    variant_by_key: dict[tuple[Any, int, str], PerfumeVariant] = {
        (v.perfume_id, v.volume_ml, v.packaging_type): v for v in variants
    }

    store_cache: dict[str, Store] = {}

    for row in rows:
        title = row.get("title", "").strip()
        url = row.get("url", "").strip()
        if not title or not url:
            stats["skipped"] += 1
            continue

        brand_name = row.get("brand", "").strip()
        brand_slug = slugify(brand_name) if brand_name else ""
        ean = _normalize_ean(row.get("ean"))
        attrs = extract_perfume_attributes(title)
        raw_vol = row.get("volume_ml")
        vol_from_col = (
            int(re.search(r"\d{2,4}", raw_vol).group(0))
            if raw_vol and re.search(r"\d{2,4}", raw_vol)
            else None
        )
        volume_ml = vol_from_col or attrs.volume_ml or 100
        packaging = attrs.packaging_type

        price_cash_cents = parse_brl_price_to_cents(row.get("price"))
        price_inst_cents = parse_brl_price_to_cents(row.get("price_installment"))
        raw_max_inst = row.get("max_installments", "")
        max_inst_match = re.search(r"\d{1,2}", raw_max_inst)
        max_inst = int(max_inst_match.group(0)) if max_inst_match else None
        in_stock = _parse_availability(row.get("availability"))

        matched_variant: PerfumeVariant | None = None
        confidence = 0.0

        # Level 1: Exact EAN/GTIN match
        if ean and ean in variant_by_ean:
            matched_variant = variant_by_ean[ean]
            confidence = 1.0
            stats["matched_ean"] += 1

        # Level 2: Brand + fuzzy title/volume/concentration match
        if matched_variant is None and brand_slug in perfumes_by_brand:
            best_perfume: Perfume | None = None
            best_score = 0.0
            for candidate in perfumes_by_brand[brand_slug]:
                score = score_offer_match(
                    title,
                    brand_name=candidate.brand.name,
                    perfume_name=candidate.name,
                    concentration=candidate.concentration,
                    volume_ml=volume_ml,
                    packaging_type=packaging,
                )
                if score > best_score:
                    best_score = score
                    best_perfume = candidate
            if best_perfume is not None and best_score >= min_confidence:
                key = (best_perfume.id, volume_ml, packaging)
                matched_variant = variant_by_key.get(key)
                if matched_variant is None:
                    matched_variant = PerfumeVariant(
                        perfume_id=best_perfume.id,
                        volume_ml=volume_ml,
                        packaging_type=packaging,
                        ean_gtin=ean,
                    )
                    session.add(matched_variant)
                    await session.flush()
                    variant_by_key[key] = matched_variant
                    if ean:
                        variant_by_ean[ean] = matched_variant
                elif ean and not matched_variant.ean_gtin:
                    matched_variant.ean_gtin = ean
                    variant_by_ean[ean] = matched_variant
                    await session.flush()
                confidence = round(best_score, 4)
                stats["matched_fuzzy"] += 1

        # Level 3: Optional creation of missing perfume
        if matched_variant is None and create_missing and brand_name:
            b_stmt = insert(Brand).values(
                name=brand_name,
                slug=brand_slug,
            ).on_conflict_do_nothing(index_elements=["slug"])
            await session.execute(b_stmt)
            await session.flush()
            brand = await session.scalar(select(Brand).where(Brand.slug == brand_slug))
            if brand is not None:
                p_name = re.sub(r"\s+\d{2,4}\s*ml\b", "", title, flags=re.IGNORECASE).strip()
                p_slug = build_perfume_slug(brand_slug, p_name or title, attrs.concentration)
                perfume = await session.scalar(select(Perfume).where(Perfume.slug == p_slug))
                if perfume is None:
                    perfume = Perfume(
                        brand_id=brand.id,
                        name=p_name or title,
                        slug=p_slug,
                        search_text=normalize_search_text(
                            brand_name,
                            p_name or title,
                            attrs.concentration,
                        ),
                        concentration=attrs.concentration,
                        notes={"top": [], "heart": [], "base": []},
                        accords=[],
                        image_url=row.get("image") or None,
                        source="affiliate_feed",
                        external_url=url,
                    )
                    perfume.brand = brand
                    session.add(perfume)
                    await session.flush()
                    perfumes_by_brand.setdefault(brand_slug, []).append(perfume)
                    stats["created_perfumes"] += 1

                key = (perfume.id, volume_ml, packaging)
                matched_variant = variant_by_key.get(key)
                if matched_variant is None:
                    matched_variant = PerfumeVariant(
                        perfume_id=perfume.id,
                        volume_ml=volume_ml,
                        packaging_type=packaging,
                        ean_gtin=ean,
                    )
                    session.add(matched_variant)
                    await session.flush()
                    variant_by_key[key] = matched_variant
                    if ean:
                        variant_by_ean[ean] = matched_variant
                confidence = 1.0

        if matched_variant is None:
            stats["unmatched"] += 1
            continue

        cache_key = store_slug or (urlsplit(url).hostname or "").lower()
        store = store_cache.get(cache_key)
        if store is None:
            store = await _resolve_feed_store(
                session,
                store_slug=store_slug,
                store_name=store_name,
                store_base_url=store_base_url,
                sample_url=url,
            )
            store_cache[cache_key] = store

        listing = await session.scalar(select(StoreListing).where(StoreListing.url == url))
        if listing is None:
            listing = StoreListing(
                variant_id=matched_variant.id,
                store_id=store.id,
                url=url,
                external_sku=row.get("sku") or None,
                raw_title=title[:400],
                match_confidence=confidence,
                is_verified=(confidence >= 0.99),
                is_active=True,
            )
            session.add(listing)
            await session.flush()
        else:
            listing.variant_id = matched_variant.id
            listing.store_id = store.id
            listing.raw_title = title[:400]
            listing.match_confidence = confidence
            if row.get("sku"):
                listing.external_sku = row["sku"]
            listing.is_active = True
            await session.flush()
        stats["listings_upserted"] += 1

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
                        price_installment_cents=price_inst_cents,
                        max_installments=max_inst,
                        in_stock=in_stock,
                    )
                )
                await session.flush()
                stats["snapshots_inserted"] += 1

    return stats
