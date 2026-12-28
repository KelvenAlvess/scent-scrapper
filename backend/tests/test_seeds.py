from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import Brand, Perfume, PerfumeRelation, PerfumeVariant
from app.models.pricing import Store
from app.seeds.br_catalog import seed_br_catalog
from app.seeds.fragrantica import import_fragrantica_csv
from app.seeds.stores import seed_stores

SAMPLE_CSV = Path(__file__).resolve().parents[2] / "data" / "seeds" / "sample_fragrantica.csv"


async def test_seed_stores_is_idempotent(db_session: AsyncSession) -> None:
    first = await seed_stores(db_session)
    second = await seed_stores(db_session)

    assert first == 7
    assert second == 7

    count = await db_session.scalar(select(func.count(Store.id)))
    assert count == 7

    slugs = set((await db_session.scalars(select(Store.slug))).all())
    assert slugs == {
        "mercadolivre",
        "amazon-br",
        "natura",
        "oboticario",
        "granado",
        "nuancielo",
        "inthebox",
    }


async def test_seed_br_catalog_is_idempotent(db_session: AsyncSession) -> None:
    stats_first = await seed_br_catalog(db_session)
    brands_after_first = await db_session.scalar(select(func.count(Brand.id)))
    perfumes_after_first = await db_session.scalar(select(func.count(Perfume.id)))
    variants_after_first = await db_session.scalar(select(func.count(PerfumeVariant.id)))
    relations_after_first = await db_session.scalar(select(func.count(PerfumeRelation.id)))

    assert stats_first["perfumes"] >= 25
    assert stats_first["relations"] >= 8
    assert perfumes_after_first == stats_first["perfumes"]
    assert variants_after_first == stats_first["variants"]
    assert relations_after_first == stats_first["relations"]

    await seed_br_catalog(db_session)
    assert await db_session.scalar(select(func.count(Brand.id))) == brands_after_first
    assert await db_session.scalar(select(func.count(Perfume.id))) == perfumes_after_first
    assert await db_session.scalar(select(func.count(PerfumeVariant.id))) == variants_after_first
    assert await db_session.scalar(select(func.count(PerfumeRelation.id))) == relations_after_first


async def test_import_fragrantica_csv_is_idempotent(db_session: AsyncSession) -> None:
    stats_first = await import_fragrantica_csv(db_session, SAMPLE_CSV, batch_size=2)
    assert stats_first["perfumes_upserted"] == 6
    assert stats_first["variants_created"] == 6
    assert stats_first["skipped"] == 0

    perfumes_count = await db_session.scalar(
        select(func.count(Perfume.id)).where(Perfume.source == "fragrantica_csv")
    )
    assert perfumes_count == 6

    stats_second = await import_fragrantica_csv(db_session, SAMPLE_CSV, batch_size=2)
    assert stats_second["perfumes_upserted"] == 6
    assert stats_second["variants_created"] == 0
    perfumes_count_after = await db_session.scalar(
        select(func.count(Perfume.id)).where(Perfume.source == "fragrantica_csv")
    )
    assert perfumes_count_after == 6

    oud_wood = await db_session.scalar(
        select(Perfume).where(Perfume.name == "Oud Wood Eau de Parfum")
    )
    assert oud_wood is not None
    assert oud_wood.concentration == "EDP"
    assert oud_wood.release_year == 2007
    assert "Agarwood" in oud_wood.notes["heart"]
    assert "oud" in oud_wood.accords

    default_variant = await db_session.scalar(
        select(PerfumeVariant).where(PerfumeVariant.perfume_id == oud_wood.id)
    )
    assert default_variant is not None
    assert default_variant.volume_ml == 100
    assert default_variant.packaging_type == "regular"
