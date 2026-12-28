import json
from pathlib import Path

import httpx
import pytest
import respx
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import Perfume, PerfumeVariant
from app.seeds.br_catalog import seed_br_catalog
from app.seeds.stores import seed_stores
from app.services.live_search import live_search_cache

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _clear_live_cache() -> None:
    live_search_cache.clear()


@respx.mock
async def test_live_offers_aggregates_with_graceful_degradation_and_cache(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    sauvage = await db_session.scalar(select(Perfume).where(Perfume.slug == "dior-sauvage-edp"))
    assert sauvage is not None
    variant_100 = await db_session.scalar(
        select(PerfumeVariant).where(
            PerfumeVariant.perfume_id == sauvage.id,
            PerfumeVariant.volume_ml == 100,
        )
    )
    assert variant_100 is not None

    ml_json = json.loads((FIXTURES / "mercadolivre_search.json").read_text(encoding="utf-8"))
    captcha_html = (FIXTURES / "amazon_captcha.html").read_text(encoding="utf-8")

    ml_route = respx.get("https://api.mercadolibre.com/sites/MLB/search").mock(
        return_value=httpx.Response(200, json=ml_json)
    )
    respx.get("https://www.amazon.com.br/s").mock(
        return_value=httpx.Response(200, text=captcha_html)
    )

    resp1 = await client.get(
        f"/api/perfumes/{sauvage.id}/live-offers",
        params={"variant_id": str(variant_100.id), "stores": "mercadolivre,amazon-br"},
    )
    assert resp1.status_code == 200
    data1 = resp1.json()
    assert len(data1["offers"]) == 1
    assert data1["offers"][0]["store_slug"] == "mercadolivre"
    assert data1["offers"][0]["raw_title"] == "Dior Sauvage Eau de Parfum 100ml Original"
    assert data1["offers"][0]["from_cache"] is False
    assert data1["offers"][0]["match_confidence"] >= 0.85
    assert len(data1["store_errors"]) == 1
    assert data1["store_errors"][0]["store_slug"] == "amazon-br"
    assert data1["store_errors"][0]["error_type"] == "ConnectorBlockedError"
    assert ml_route.call_count == 1

    # Second call should serve Mercado Livre from TTL cache without hitting HTTP again.
    resp2 = await client.get(
        f"/api/perfumes/{sauvage.id}/live-offers",
        params={"variant_id": str(variant_100.id), "stores": "mercadolivre"},
    )
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["offers"][0]["from_cache"] is True
    assert ml_route.call_count == 1

    # With min_confidence=0, raw mismatched results (EDT 60ml) are still visible if requested.
    resp_unfiltered = await client.get(
        f"/api/perfumes/{sauvage.id}/live-offers",
        params={
            "variant_id": str(variant_100.id),
            "stores": "mercadolivre",
            "min_confidence": 0,
        },
    )
    assert resp_unfiltered.status_code == 200
    assert len(resp_unfiltered.json()["offers"]) == 2


@respx.mock
async def test_link_listing_manual_url_direct_payload_and_delete(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    sauvage = await db_session.scalar(select(Perfume).where(Perfume.slug == "dior-sauvage-edp"))
    assert sauvage is not None
    variants = list(
        (
            await db_session.scalars(
                select(PerfumeVariant)
                .where(PerfumeVariant.perfume_id == sauvage.id)
                .order_by(PerfumeVariant.volume_ml)
            )
        ).all()
    )
    var_60, var_100 = variants[0], variants[1]

    item_json = json.loads((FIXTURES / "mercadolivre_item.json").read_text(encoding="utf-8"))
    respx.get("https://api.mercadolibre.com/items/MLB1234567890").mock(
        return_value=httpx.Response(200, json=item_json)
    )

    # Link by URL only -> calls connector.fetch_listing()
    manual_resp = await client.post(
        "/api/listings",
        json={
            "variant_id": str(var_100.id),
            "url": "https://produto.mercadolivre.com.br/MLB-1234567890-dior-sauvage-edp-100ml-_JM",
        },
    )
    assert manual_resp.status_code == 201
    created = manual_resp.json()
    assert created["store_slug"] == "mercadolivre"
    assert created["latest_price_cash_cents"] == 61990
    assert created["in_stock"] is True

    # Linking same URL to a different variant -> 409 Conflict
    conflict_resp = await client.post(
        "/api/listings",
        json={
            "variant_id": str(var_60.id),
            "url": "https://produto.mercadolivre.com.br/MLB-1234567890-dior-sauvage-edp-100ml-_JM",
        },
    )
    assert conflict_resp.status_code == 409

    # Appears in perfume detail endpoint
    detail_resp = await client.get(f"/api/perfumes/{sauvage.id}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["best_price_cash_cents"] == 61990

    # Delete listing
    del_resp = await client.delete(f"/api/listings/{created['id']}")
    assert del_resp.status_code == 204
    assert (await client.delete(f"/api/listings/{created['id']}")).status_code == 404


@respx.mock
async def test_live_offers_skips_unrelated_single_brand_stores(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    sauvage = await db_session.scalar(select(Perfume).where(Perfume.slug == "dior-sauvage-edp"))
    assert sauvage is not None

    ml_route = respx.get("https://api.mercadolibre.com/sites/MLB/search").mock(
        return_value=httpx.Response(200, json={"results": []})
    )
    amz_route = respx.get("https://www.amazon.com.br/s").mock(
        return_value=httpx.Response(200, text="<html></html>")
    )
    nuancielo_route = respx.get("https://www.nuancielo.com.br/produtos").mock(
        return_value=httpx.Response(200, text="<html></html>")
    )
    itb_route = respx.get("https://intheboxperfumes.com.br/search/suggest.json").mock(
        return_value=httpx.Response(200, json={"resources": {"results": {"products": []}}})
    )
    natura_route = respx.get("https://www.natura.com.br/s/produtos").mock(
        return_value=httpx.Response(403, text="blocked")
    )
    boti_route = respx.get(
        "https://www.boticario.com.br/api/catalog_system/pub/products/search"
    ).mock(return_value=httpx.Response(403, text="blocked"))
    granado_route = respx.get("https://www.granado.com.br/granado/catalogsearch/result").mock(
        return_value=httpx.Response(200, text="<html></html>")
    )

    resp = await client.get(f"/api/perfumes/{sauvage.id}/live-offers")
    assert resp.status_code == 200
    assert ml_route.call_count == 1
    assert amz_route.call_count == 1
    assert nuancielo_route.call_count == 0
    assert itb_route.call_count == 0
    assert natura_route.call_count == 0
    assert boti_route.call_count == 0
    assert granado_route.call_count == 0


@respx.mock
async def test_live_offers_filters_low_confidence_marketplace_items(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    sauvage = await db_session.scalar(select(Perfume).where(Perfume.slug == "dior-sauvage-edp"))
    assert sauvage is not None

    payload = {
        "results": [
            {
                "id": "MLB1111111111",
                "title": "Creme Hidratante Corporal Baunilha 200ml",
                "price": 49.9,
                "available_quantity": 10,
                "permalink": "https://produto.mercadolivre.com.br/MLB-1111111111-creme-_JM",
            }
        ]
    }
    respx.get("https://api.mercadolibre.com/sites/MLB/search").mock(
        return_value=httpx.Response(200, json=payload)
    )

    resp = await client.get(
        f"/api/perfumes/{sauvage.id}/live-offers",
        params={"stores": "mercadolivre"},
    )
    assert resp.status_code == 200
    assert resp.json()["offers"] == []
