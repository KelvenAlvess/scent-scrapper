from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import Perfume, PerfumeVariant
from app.models.pricing import PriceSnapshot, Store, StoreListing
from app.seeds.br_catalog import seed_br_catalog
from app.seeds.stores import seed_stores


async def _setup_catalog(db_session: AsyncSession) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)


async def test_fuzzy_search_handles_typo_and_accents(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await _setup_catalog(db_session)

    typo_resp = await client.get("/api/perfumes/search", params={"q": "sauvaje"})
    assert typo_resp.status_code == 200
    typo_data = typo_resp.json()
    assert typo_data["total"] >= 1
    assert any("Sauvage" in item["name"] for item in typo_data["items"])
    assert typo_data["items"][0]["similarity_score"] is not None

    accent_resp = await client.get("/api/perfumes/search", params={"q": "boticario"})
    assert accent_resp.status_code == 200
    accent_data = accent_resp.json()
    assert accent_data["total"] >= 4
    assert all(item["brand"]["name"] == "O Boticário" for item in accent_data["items"])

    exact_blend_resp = await client.get("/api/perfumes/search", params={"q": "the blend bourbon"})
    assert exact_blend_resp.status_code == 200
    assert any(
        item["brand"]["name"] == "O Boticário" and item["name"] == "The Blend Bourbon"
        for item in exact_blend_resp.json()["items"]
    )

    multi_token_resp = await client.get("/api/perfumes/search", params={"q": "boticario bourbon"})
    assert multi_token_resp.status_code == 200
    assert any(
        item["brand"]["name"] == "O Boticário" and item["name"] == "The Blend Bourbon"
        for item in multi_token_resp.json()["items"]
    )


async def test_search_filters_by_note_brand_concentration_and_gender(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await _setup_catalog(db_session)

    note_resp = await client.get("/api/perfumes/search", params={"note": "oud"})
    assert note_resp.status_code == 200
    note_names = [i["name"] for i in note_resp.json()["items"]]
    assert "Essencial Oud" in note_names

    filtered_resp = await client.get(
        "/api/perfumes/search",
        params={
            "brand": "o-boticario",
            "concentration": "edp",
            "gender": "feminine",
        },
    )
    assert filtered_resp.status_code == 200
    items = filtered_resp.json()["items"]
    assert len(items) >= 1
    assert {"Lily", "Lily Lumière"}.issubset({i["name"] for i in items})
    assert all(i["gender"] == "feminine" and i["concentration"] == "EDP" for i in items)


async def test_perfume_detail_includes_relations_variants_and_latest_price(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await _setup_catalog(db_session)

    sauvage = await db_session.scalar(
        select(Perfume).where(Perfume.slug == "dior-sauvage-edp")
    )
    assert sauvage is not None
    variant_100 = await db_session.scalar(
        select(PerfumeVariant).where(
            PerfumeVariant.perfume_id == sauvage.id,
            PerfumeVariant.volume_ml == 100,
        )
    )
    store = await db_session.scalar(select(Store).where(Store.slug == "mercadolivre"))
    assert variant_100 is not None
    assert store is not None

    listing = StoreListing(
        variant_id=variant_100.id,
        store_id=store.id,
        url="https://www.mercadolivre.com.br/dior-sauvage-edp-100ml-test",
        raw_title="Dior Sauvage Eau de Parfum 100ml",
        match_confidence=0.98,
        is_verified=True,
    )
    db_session.add(listing)
    await db_session.flush()

    now = datetime.now(UTC)
    db_session.add_all(
        [
            PriceSnapshot(
                store_listing_id=listing.id,
                price_cash_cents=69900,
                in_stock=True,
                captured_at=now - timedelta(days=2),
            ),
            PriceSnapshot(
                store_listing_id=listing.id,
                price_cash_cents=62990,
                price_installment_cents=67990,
                max_installments=10,
                in_stock=True,
                captured_at=now,
            ),
        ]
    )
    await db_session.flush()

    resp = await client.get(f"/api/perfumes/{sauvage.id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "Sauvage"
    assert data["best_price_cash_cents"] == 62990
    assert "Ambroxan" in data["notes"]["base"]

    incoming_clones = [
        r
        for r in data["relations"]
        if r["direction"] == "incoming" and r["relation_type"] == "inspired_by"
    ]
    clone_names = {r["related_perfume_name"] for r in incoming_clones}
    assert {"Wild", "Makathen"}.issubset(clone_names)

    var_payload = next(v for v in data["variants"] if v["volume_ml"] == 100)
    assert var_payload["best_price_cash_cents"] == 62990
    assert var_payload["offers"][0]["store_slug"] == "mercadolivre"
    assert var_payload["offers"][0]["latest_price_cash_cents"] == 62990


async def test_manual_create_perfume_and_variant_with_conflict_handling(
    client: AsyncClient,
) -> None:
    payload = {
        "brand_name": "Phebo",
        "brand_country": "Brazil",
        "name": "Água de Neroli",
        "concentration": "EDT",
        "release_year": 2022,
        "gender": "unisex",
        "notes": {"top": ["Néroli"], "heart": ["Jasmim"], "base": ["Almíscar"]},
        "accords": ["citrus", "white floral"],
        "variants": [{"volume_ml": 100, "packaging_type": "regular"}],
    }

    create_resp = await client.post("/api/perfumes", json=payload)
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["slug"] == "phebo-agua-de-neroli-edt"
    assert created["variants_count"] == 1

    dup_resp = await client.post("/api/perfumes", json=payload)
    assert dup_resp.status_code == 409

    var_resp = await client.post(
        f"/api/perfumes/{created['id']}/variants",
        json={"volume_ml": 200, "packaging_type": "regular"},
    )
    assert var_resp.status_code == 201
    assert var_resp.json()["volume_ml"] == 200

    dup_var_resp = await client.post(
        f"/api/perfumes/{created['id']}/variants",
        json={"volume_ml": 200, "packaging_type": "regular"},
    )
    assert dup_var_resp.status_code == 409


async def test_list_brands_and_stores(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await _setup_catalog(db_session)

    brands_resp = await client.get("/api/brands")
    assert brands_resp.status_code == 200
    brand_slugs = {b["slug"] for b in brands_resp.json()}
    assert {"natura", "o-boticario", "granado", "nuancielo", "in-the-box"}.issubset(brand_slugs)

    stores_resp = await client.get("/api/stores")
    assert stores_resp.status_code == 200
    assert len(stores_resp.json()) == 7
