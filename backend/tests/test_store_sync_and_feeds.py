from pathlib import Path
from uuid import uuid4

import httpx
import respx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import Perfume, PerfumeVariant
from app.models.pricing import PriceSnapshot, StoreListing
from app.scrapers.http import ScraperHttpClient
from app.seeds.affiliate_feed import import_affiliate_feed
from app.seeds.br_catalog import seed_br_catalog
from app.seeds.store_sync import (
    sync_inthebox_catalog,
    sync_nuancielo_catalog,
    sync_store_catalog,
)
from app.seeds.stores import seed_stores


def _make_local_scratch_dir() -> Path:
    path = Path(__file__).resolve().parent / f"_tmp_feed_{uuid4().hex[:8]}"
    path.mkdir(parents=True, exist_ok=True)
    return path


@respx.mock
async def test_sync_inthebox_catalog_dedupes_curated_and_is_idempotent(
    db_session: AsyncSession,
) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    page1 = {
        "products": [
            {
                "id": 1001,
                "title": "Makathén - 100ml",
                "handle": "makathen-100ml",
                "body_html": (
                    "<p>Perfume masculino. Notas de Topo: Bergamota, Pimenta. "
                    "Notas de Coração: Lavanda. Notas de Fundo: Ambroxan, Baunilha.</p>"
                ),
                "images": [{"src": "https://cdn.shopify.com/makathen.jpg"}],
                "variants": [
                    {
                        "id": 2001,
                        "title": "Default Title",
                        "price": "199.90",
                        "available": True,
                        "sku": "ITB-MAK-100",
                        "barcode": None,
                    }
                ],
            },
            {
                "id": 1002,
                "title": "Sole Di Roma - 100ml",
                "handle": "sole-di-roma-100ml",
                "body_html": (
                    "<p>Perfume compartilhável. Notas de Topo: Limão, Hortelã. "
                    "Notas de Fundo: Cedro.</p>"
                ),
                "images": [{"src": "https://cdn.shopify.com/sole.jpg"}],
                "variants": [
                    {
                        "id": 2002,
                        "title": "Default Title",
                        "price": "189.90",
                        "available": True,
                        "sku": "ITB-SOL-100",
                        "barcode": "7891234567890",
                    }
                ],
            },
            {
                "id": 1003,
                "title": "Sacola Presente In The Box",
                "handle": "sacola-presente",
                "body_html": "",
                "variants": [{"id": 2003, "price": "15.00", "available": True}],
            },
        ]
    }

    suggest_route = respx.get("https://intheboxperfumes.com.br/products.json").mock(
        return_value=httpx.Response(200, json=page1)
    )

    client = ScraperHttpClient(max_retries=0)
    first = await sync_inthebox_catalog(db_session, http_client=client, max_pages=3)
    assert suggest_route.call_count == 1
    assert first["perfumes_reused"] == 1
    assert first["perfumes_created"] == 1
    assert first["skipped"] == 1
    assert first["listings_upserted"] == 2
    assert first["snapshots_inserted"] == 2

    sole = await db_session.scalar(select(Perfume).where(Perfume.name == "Sole Di Roma"))
    assert sole is not None
    assert sole.gender == "unisex"
    assert "Limão" in sole.notes["top"]
    sole_var = await db_session.scalar(
        select(PerfumeVariant).where(PerfumeVariant.perfume_id == sole.id)
    )
    assert sole_var is not None
    assert sole_var.ean_gtin == "7891234567890"

    # Re-run must not duplicate snapshots within 12h
    second = await sync_inthebox_catalog(db_session, http_client=client, max_pages=3)
    assert suggest_route.call_count == 2
    assert second["snapshots_inserted"] == 0
    assert second["perfumes_created"] == 0


@respx.mock
async def test_sync_nuancielo_catalog_paginates_and_stops_on_repeat(
    db_session: AsyncSession,
) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    page1_html = """
    <div class="product-card">
      <a href="/wild">
        <div class="product-title">WILD</div>
        <div class="product-card-price">
          <div class="discount">R$ 219,90</div>
          <div class="price">R$ 169,90</div>
        </div>
      </a>
    </div>
    """
    page2_html = """
    <div class="product-card">
      <a href="/atlantis">
        <div class="product-title">ATLANTIS</div>
        <div class="product-card-price">
          <div class="price">R$ 189,90</div>
        </div>
      </a>
    </div>
    """

    route = respx.get("https://www.nuancielo.com.br/produtos").mock(
        side_effect=[
            httpx.Response(200, text=page1_html),
            httpx.Response(200, text=page2_html),
            httpx.Response(200, text=page2_html),
        ]
    )

    client = ScraperHttpClient(max_retries=0)
    stats = await sync_nuancielo_catalog(db_session, http_client=client, max_pages=5)
    assert route.call_count == 3
    assert stats["pages"] == 2
    assert stats["perfumes_reused"] == 1
    assert stats["perfumes_created"] == 1
    assert stats["snapshots_inserted"] == 2

    wild_listing = await db_session.scalar(
        select(StoreListing).where(StoreListing.url == "https://www.nuancielo.com.br/wild")
    )
    assert wild_listing is not None
    snap = await db_session.scalar(
        select(PriceSnapshot).where(PriceSnapshot.store_listing_id == wild_listing.id)
    )
    assert snap is not None
    assert snap.price_cash_cents == 16990


async def test_import_affiliate_feed_csv_ean_fuzzy_and_create_missing(
    db_session: AsyncSession,
) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    # Pre-assign EAN to Dior Sauvage EDP 100ml for Level 1 exact matching
    sauvage = await db_session.scalar(select(Perfume).where(Perfume.slug == "dior-sauvage-edp"))
    assert sauvage is not None
    sauvage_100 = await db_session.scalar(
        select(PerfumeVariant).where(
            PerfumeVariant.perfume_id == sauvage.id,
            PerfumeVariant.volume_ml == 100,
        )
    )
    assert sauvage_100 is not None
    sauvage_100.ean_gtin = "3348901368247"
    await db_session.flush()

    scratch = _make_local_scratch_dir()
    csv_path = scratch / "feed.csv"
    try:
        csv_path.write_text(
            "brand_name,product_name,sale_price,aw_deep_link,ean,in_stock\n"
            "Dior,Perfume Importado Sauvage 100ml,689.90,https://www.epocacosmeticos.com.br/sauvage/p,3348901368247,true\n"
            "O Boticário,O Boticário The Blend Bourbon EDP 100ml,319.90,https://www.epocacosmeticos.com.br/blend-bourbon/p,7891033774654,true\n"
            "Maison Test,Velvet Oud Extrait 100ml,499.90,https://www.epocacosmeticos.com.br/velvet-oud/p,7899999999999,true\n",
            encoding="utf-8",
        )
        stats = await import_affiliate_feed(
            db_session,
            csv_path,
            store_slug="epocacosmeticos",
            store_name="Época Cosméticos",
            store_base_url="https://www.epocacosmeticos.com.br",
            create_missing=True,
        )
        assert stats["rows_read"] == 3
        assert stats["matched_ean"] == 1
        assert stats["matched_fuzzy"] == 1
        assert stats["created_perfumes"] == 1
        assert stats["listings_upserted"] == 3
        assert stats["snapshots_inserted"] == 3

        # Idempotency check
        stats_again = await import_affiliate_feed(
            db_session,
            csv_path,
            store_slug="epocacosmeticos",
            create_missing=True,
        )
        assert stats_again["snapshots_inserted"] == 0
    finally:
        if csv_path.exists():
            csv_path.unlink()
        scratch.rmdir()


async def test_import_affiliate_feed_xml_google_shopping_format(
    db_session: AsyncSession,
) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    scratch = _make_local_scratch_dir()
    xml_path = scratch / "feed.xml"
    try:
        xml_path.write_text(
            """<?xml version="1.0" encoding="UTF-8"?>
            <rss version="2.0" xmlns:g="http://base.google.com/ns/1.0">
              <channel>
                <item>
                  <g:id>SEP-001</g:id>
                  <g:title>Dior Sauvage Eau de Parfum 100ml</g:title>
                  <g:brand>Dior</g:brand>
                  <g:price>719.00 BRL</g:price>
                  <g:availability>in stock</g:availability>
                  <g:link>https://www.sephora.com.br/dior-sauvage-edp-100ml.html</g:link>
                  <g:gtin>3348901368247</g:gtin>
                </item>
              </channel>
            </rss>
            """,
            encoding="utf-8",
        )
        stats = await import_affiliate_feed(
            db_session,
            xml_path,
            store_slug="sephora",
            store_name="Sephora Brasil",
            store_base_url="https://www.sephora.com.br",
        )
        assert stats["rows_read"] == 1
        assert stats["matched_fuzzy"] == 1
        assert stats["listings_upserted"] == 1
        assert stats["snapshots_inserted"] == 1

        total_snaps = await db_session.scalar(select(func.count(PriceSnapshot.id)))
        assert total_snaps == 1
    finally:
        if xml_path.exists():
            xml_path.unlink()
        scratch.rmdir()


@respx.mock
async def test_sync_store_catalog_all_isolates_store_errors(
    db_session: AsyncSession,
) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    respx.get("https://intheboxperfumes.com.br/products.json").mock(
        return_value=httpx.Response(429, json={"errors": [{"message": "too many requests"}]})
    )
    page1_html = """
    <div class="product-card">
      <a href="/wild">
        <div class="product-title">WILD</div>
        <div class="product-card-price">
          <div class="price">R$ 169,90</div>
        </div>
      </a>
    </div>
    """
    respx.get("https://www.nuancielo.com.br/produtos").mock(
        side_effect=[
            httpx.Response(200, text=page1_html),
            httpx.Response(200, text=page1_html),
        ]
    )

    results = await sync_store_catalog(
        db_session,
        store_slug="all",
        http_client=ScraperHttpClient(max_retries=0),
        max_pages=2,
    )
    assert "error" in results["inthebox"]
    assert "429" in results["inthebox"]["error"]
    assert results["nuancielo"]["snapshots_inserted"] == 1
