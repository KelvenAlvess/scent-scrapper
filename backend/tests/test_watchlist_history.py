import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import respx
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import Perfume, PerfumeVariant
from app.models.pricing import PriceSnapshot, Store, StoreListing
from app.seeds.br_catalog import seed_br_catalog
from app.seeds.stores import seed_stores
from app.services.history import compute_variant_price_stats

FIXTURES = Path(__file__).parent / "fixtures"


def test_compute_variant_price_stats_ignores_out_of_stock() -> None:
    now = datetime.now(UTC)
    listing_a = StoreListing(id=None)  # dummy unused
    assert listing_a is not None
    import uuid

    lid_1 = uuid.uuid4()
    lid_2 = uuid.uuid4()
    snapshots = [
        PriceSnapshot(
            store_listing_id=lid_1,
            price_cash_cents=50000,
            in_stock=True,
            captured_at=now - timedelta(days=120),
        ),
        PriceSnapshot(
            store_listing_id=lid_1,
            price_cash_cents=40000,
            in_stock=True,
            captured_at=now - timedelta(days=20),
        ),
        PriceSnapshot(
            store_listing_id=lid_1,
            price_cash_cents=35000,
            in_stock=True,
            captured_at=now - timedelta(days=2),
        ),
        PriceSnapshot(
            store_listing_id=lid_2,
            price_cash_cents=19900,
            in_stock=False,
            captured_at=now,
        ),
    ]

    stats = compute_variant_price_stats(snapshots, now=now)
    assert stats.current_best_price_cents == 35000
    assert stats.all_time_low_cents == 35000
    assert stats.all_time_high_cents == 50000
    assert stats.avg_90d_cents == 37500
    assert stats.is_all_time_low is True
    assert stats.delta_vs_avg_90d_pct == -6.67
    assert stats.snapshots_count == 4


@respx.mock
async def test_watchlist_crud_price_history_ranges_and_refresh(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    sauvage = await db_session.scalar(select(Perfume).where(Perfume.slug == "dior-sauvage-edp"))
    assert sauvage is not None
    variant = await db_session.scalar(
        select(PerfumeVariant).where(
            PerfumeVariant.perfume_id == sauvage.id,
            PerfumeVariant.volume_ml == 100,
        )
    )
    store = await db_session.scalar(select(Store).where(Store.slug == "mercadolivre"))
    assert variant is not None
    assert store is not None

    listing = StoreListing(
        variant_id=variant.id,
        store_id=store.id,
        url="https://produto.mercadolivre.com.br/MLB-1234567890-dior-sauvage-edp-100ml-_JM",
        raw_title="Dior Sauvage Eau de Parfum 100ml",
        is_verified=True,
    )
    db_session.add(listing)
    await db_session.flush()

    now = datetime.now(UTC)
    db_session.add_all(
        [
            PriceSnapshot(
                store_listing_id=listing.id,
                price_cash_cents=70000,
                in_stock=True,
                captured_at=now - timedelta(days=180),
            ),
            PriceSnapshot(
                store_listing_id=listing.id,
                price_cash_cents=65000,
                in_stock=True,
                captured_at=now - timedelta(days=45),
            ),
            PriceSnapshot(
                store_listing_id=listing.id,
                price_cash_cents=60000,
                in_stock=True,
                captured_at=now - timedelta(days=5),
            ),
        ]
    )
    await db_session.flush()

    # Create watchlist item
    create_resp = await client.post(
        "/api/watchlist",
        json={"variant_id": str(variant.id), "target_price_cents": 62000},
    )
    assert create_resp.status_code == 201
    item = create_resp.json()
    assert item["current_best_price_cents"] == 60000
    assert item["target_reached"] is True
    assert item["is_all_time_low"] is True

    # Duplicate watchlist item -> 409
    dup_resp = await client.post("/api/watchlist", json={"variant_id": str(variant.id)})
    assert dup_resp.status_code == 409

    # PATCH clearing target_price_cents
    patch_resp = await client.patch(
        f"/api/watchlist/{item['id']}",
        json={"target_price_cents": None, "is_active": False},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["target_price_cents"] is None
    assert patch_resp.json()["is_active"] is False

    # Price history ranges
    h_30d = await client.get(f"/api/variants/{variant.id}/price-history", params={"range": "30d"})
    h_90d = await client.get(f"/api/variants/{variant.id}/price-history", params={"range": "90d"})
    h_all = await client.get(f"/api/variants/{variant.id}/price-history", params={"range": "all"})
    assert h_30d.status_code == 200
    assert len(h_30d.json()["series"][0]["points"]) == 1
    assert len(h_90d.json()["series"][0]["points"]) == 2
    assert len(h_all.json()["series"][0]["points"]) == 3
    assert h_all.json()["stats"]["all_time_high_cents"] == 70000
    assert h_all.json()["stats"]["all_time_low_cents"] == 60000

    # Manual refresh via connector
    ml_item = json.loads((FIXTURES / "mercadolivre_item.json").read_text(encoding="utf-8"))
    respx.get("https://api.mercadolibre.com/items/MLB1234567890").mock(
        return_value=httpx.Response(200, json=ml_item)
    )
    refresh_resp = await client.post(f"/api/watchlist/{item['id']}/refresh")
    assert refresh_resp.status_code == 200
    assert refresh_resp.json()["refreshed_count"] == 1
    assert refresh_resp.json()["errors"] == []

    # Delete watchlist item
    del_resp = await client.delete(f"/api/watchlist/{item['id']}")
    assert del_resp.status_code == 204
