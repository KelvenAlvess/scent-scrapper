from datetime import UTC, datetime, timedelta

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.recommendations import get_embedding_provider
from app.core.database import get_db_session
from app.main import create_app
from app.models.catalog import Perfume, PerfumeVariant
from app.models.pricing import PriceSnapshot, Store, StoreListing
from app.recommendations.cli import generate_perfume_embeddings
from app.recommendations.encoder import DeterministicTokenEmbedder
from app.recommendations.profile import (
    compute_composite_score,
    compute_price_opportunity_score,
    compute_user_profile_vector,
)
from app.seeds.br_catalog import seed_br_catalog
from app.seeds.stores import seed_stores


async def _rec_client(db_session: AsyncSession) -> AsyncClient:
    app = create_app()
    embedder = DeterministicTokenEmbedder()

    async def _override_db():
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_embedding_provider] = lambda: embedder
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def test_profile_and_reranking_math() -> None:
    vec = compute_user_profile_vector(
        [
            ([1.0, 0.0, 0.0], "owned", 5),
            ([0.0, 1.0, 0.0], "disliked", 1),
        ]
    )
    assert vec is not None
    assert vec[0] > 0.0
    assert vec[1] < 0.0

    atl_score = compute_price_opportunity_score(
        current_price_cents=30000,
        avg_90d_cents=40000,
        is_all_time_low=True,
    )
    avg_score = compute_price_opportunity_score(
        current_price_cents=40000,
        avg_90d_cents=40000,
        is_all_time_low=False,
    )
    assert atl_score == 1.0
    assert avg_score < atl_score

    promo_final = compute_composite_score(
        olfactory_similarity=0.8,
        price_opportunity=atl_score,
        preferred_note_matches=1,
        avoided_note_matches=0,
    )
    regular_final = compute_composite_score(
        olfactory_similarity=0.8,
        price_opportunity=avg_score,
        preferred_note_matches=1,
        avoided_note_matches=0,
    )
    avoided_final = compute_composite_score(
        olfactory_similarity=0.8,
        price_opportunity=atl_score,
        preferred_note_matches=0,
        avoided_note_matches=2,
    )
    assert promo_final > regular_final
    assert avoided_final < regular_final


async def test_embeddings_similar_and_semantic_search(db_session: AsyncSession) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    embedder = DeterministicTokenEmbedder()
    stats1 = await generate_perfume_embeddings(db_session, embedder, batch_size=10)
    assert stats1["processed"] >= 25

    missing = await db_session.scalar(
        select(func.count(Perfume.id)).where(Perfume.olfactory_embedding.is_(None))
    )
    assert missing == 0

    # Incremental second run skips already-embedded perfumes
    stats2 = await generate_perfume_embeddings(db_session, embedder, batch_size=10)
    assert stats2["processed"] == 0

    sauvage = await db_session.scalar(select(Perfume).where(Perfume.slug == "dior-sauvage-edp"))
    assert sauvage is not None

    async with await _rec_client(db_session) as c:
        sim_resp = await c.get(f"/api/perfumes/{sauvage.id}/similar", params={"limit": 5})
        assert sim_resp.status_code == 200
        sim_items = sim_resp.json()["items"]
        assert len(sim_items) >= 2
        clone_items = [i for i in sim_items if i["is_clone_alternative"]]
        assert {i["name"] for i in clone_items}.intersection({"Wild", "Makathen"})
        assert any("contratipo" in r.lower() for r in clone_items[0]["reasons"])

        sem_resp = await c.get(
            "/api/recommendations/semantic",
            params={"q": "baunilha doce ambar canela", "limit": 5},
        )
        assert sem_resp.status_code == 200
        sem_items = sem_resp.json()["items"]
        assert len(sem_items) == 5
        assert sem_items[0]["similarity_score"] > 0.0


async def test_collection_preferences_and_for_you_price_reranking(
    db_session: AsyncSession,
) -> None:
    await seed_stores(db_session)
    await seed_br_catalog(db_session)

    embedder = DeterministicTokenEmbedder()
    await generate_perfume_embeddings(db_session, embedder, batch_size=16)

    sauvage = await db_session.scalar(select(Perfume).where(Perfume.slug == "dior-sauvage-edp"))
    wild = await db_session.scalar(select(Perfume).where(Perfume.slug == "nuancielo-wild-edp"))
    makathen = await db_session.scalar(
        select(Perfume).where(Perfume.slug == "in-the-box-makathen-edp")
    )
    lily = await db_session.scalar(select(Perfume).where(Perfume.slug == "o-boticario-lily-edp"))
    store_n = await db_session.scalar(select(Store).where(Store.slug == "nuancielo"))
    store_i = await db_session.scalar(select(Store).where(Store.slug == "inthebox"))
    assert all(x is not None for x in (sauvage, wild, makathen, lily, store_n, store_i))

    # Add identical price history except Wild is at all-time low (-25% vs 90d avg)
    wild_var = await db_session.scalar(
        select(PerfumeVariant).where(
            PerfumeVariant.perfume_id == wild.id, PerfumeVariant.volume_ml == 100
        )
    )
    mak_var = await db_session.scalar(
        select(PerfumeVariant).where(
            PerfumeVariant.perfume_id == makathen.id, PerfumeVariant.volume_ml == 100
        )
    )
    assert wild_var is not None and mak_var is not None

    wl = StoreListing(
        variant_id=wild_var.id,
        store_id=store_n.id,
        url="https://www.nuancielo.com.br/wild-test-rec",
        raw_title="Nuancielo Wild EDP 100ml",
    )
    ml = StoreListing(
        variant_id=mak_var.id,
        store_id=store_i.id,
        url="https://www.intheboxperfumes.com.br/makathen-test-rec",
        raw_title="In The Box Makathen EDP 100ml",
    )
    db_session.add_all([wl, ml])
    await db_session.flush()

    now = datetime.now(UTC)
    db_session.add_all(
        [
            PriceSnapshot(
                store_listing_id=wl.id,
                price_cash_cents=20000,
                in_stock=True,
                captured_at=now - timedelta(days=30),
            ),
            PriceSnapshot(
                store_listing_id=wl.id,
                price_cash_cents=14990,
                in_stock=True,
                captured_at=now,
            ),
            PriceSnapshot(
                store_listing_id=ml.id,
                price_cash_cents=18000,
                in_stock=True,
                captured_at=now - timedelta(days=30),
            ),
            PriceSnapshot(
                store_listing_id=ml.id,
                price_cash_cents=21000,
                in_stock=True,
                captured_at=now,
            ),
        ]
    )
    await db_session.flush()

    async with await _rec_client(db_session) as c:
        # Upsert user collection
        r1 = await c.put(
            "/api/collection",
            json={"perfume_id": str(sauvage.id), "status": "owned", "rating": 5},
        )
        r2 = await c.put(
            "/api/collection",
            json={"perfume_id": str(lily.id), "status": "disliked", "rating": 1},
        )
        assert r1.status_code == 200 and r2.status_code == 200

        # Avoid note "iris" (should still work and list preference)
        pref_resp = await c.put(
            "/api/preferences/notes",
            json={"note_name": "Íris", "preference": "avoided", "weight": 1.5},
        )
        assert pref_resp.status_code == 200
        assert pref_resp.json()["note_name"] == "iris"

        rec_resp = await c.get("/api/recommendations/for-you", params={"limit": 10})
        assert rec_resp.status_code == 200
        rec_data = rec_resp.json()
        assert rec_data["profile_perfumes_count"] == 2
        returned_ids = {item["perfume_id"] for item in rec_data["items"]}
        assert str(sauvage.id) not in returned_ids
        assert str(lily.id) not in returned_ids

        # Wild (at all-time low) should outrank Makathen (above avg)
        by_slug = {item["slug"]: item for item in rec_data["items"]}
        assert "nuancielo-wild-edp" in by_slug
        assert "in-the-box-makathen-edp" in by_slug
        assert by_slug["nuancielo-wild-edp"]["final_score"] > by_slug[
            "in-the-box-makathen-edp"
        ]["final_score"]
        assert any(
            "menor preço histórico" in r.lower()
            for r in by_slug["nuancielo-wild-edp"]["reasons"]
        )

        # Delete preference & collection entry
        assert (
            await c.delete(f"/api/preferences/notes/{pref_resp.json()['id']}")
        ).status_code == 204
        assert (await c.delete(f"/api/collection/{lily.id}")).status_code == 204
