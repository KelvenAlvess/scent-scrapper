import uuid

from fastapi import HTTPException, status
from sqlalchemy import and_, asc, desc, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.text import normalize_search_text, slugify
from app.models.catalog import Brand, Perfume, PerfumeRelation, PerfumeVariant
from app.models.pricing import PriceSnapshot, Store, StoreListing
from app.schemas.catalog import (
    BrandRead,
    ListingOfferSummary,
    NotesSchema,
    PerfumeCreate,
    PerfumeDetailRead,
    PerfumeRelationRead,
    PerfumeSearchResponse,
    PerfumeSummaryRead,
    PerfumeVariantCreate,
    PerfumeVariantRead,
    StoreRead,
)
from app.seeds.br_catalog import build_perfume_slug


async def _get_latest_snapshots_by_listing(
    session: AsyncSession,
    listing_ids: list[uuid.UUID],
) -> dict[uuid.UUID, PriceSnapshot]:
    if not listing_ids:
        return {}
    stmt = (
        select(PriceSnapshot)
        .where(PriceSnapshot.store_listing_id.in_(listing_ids))
        .distinct(PriceSnapshot.store_listing_id)
        .order_by(PriceSnapshot.store_listing_id, desc(PriceSnapshot.captured_at))
    )
    rows = (await session.scalars(stmt)).all()
    return {snap.store_listing_id: snap for snap in rows}


async def _get_variant_counts_and_best_prices(
    session: AsyncSession,
    perfume_ids: list[uuid.UUID],
) -> tuple[dict[uuid.UUID, int], dict[uuid.UUID, int]]:
    if not perfume_ids:
        return {}, {}

    count_stmt = (
        select(PerfumeVariant.perfume_id, func.count(PerfumeVariant.id))
        .where(PerfumeVariant.perfume_id.in_(perfume_ids))
        .group_by(PerfumeVariant.perfume_id)
    )
    variant_counts = {pid: int(cnt) for pid, cnt in (await session.execute(count_stmt)).all()}

    latest_snap_subq = (
        select(
            PriceSnapshot.store_listing_id.label("listing_id"),
            PriceSnapshot.price_cash_cents.label("price_cash_cents"),
            PriceSnapshot.in_stock.label("in_stock"),
        )
        .distinct(PriceSnapshot.store_listing_id)
        .order_by(PriceSnapshot.store_listing_id, desc(PriceSnapshot.captured_at))
        .subquery()
    )

    best_stmt = (
        select(
            PerfumeVariant.perfume_id,
            func.min(latest_snap_subq.c.price_cash_cents),
        )
        .join(StoreListing, StoreListing.variant_id == PerfumeVariant.id)
        .join(latest_snap_subq, latest_snap_subq.c.listing_id == StoreListing.id)
        .where(
            PerfumeVariant.perfume_id.in_(perfume_ids),
            StoreListing.is_active.is_(True),
            latest_snap_subq.c.in_stock.is_(True),
        )
        .group_by(PerfumeVariant.perfume_id)
    )
    best_prices = {
        pid: int(price)
        for pid, price in (await session.execute(best_stmt)).all()
        if price is not None
    }
    return variant_counts, best_prices


async def search_perfumes(
    session: AsyncSession,
    q: str | None = None,
    brand_slug: str | None = None,
    gender: str | None = None,
    concentration: str | None = None,
    note: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> PerfumeSearchResponse:
    conditions = []
    norm_q = normalize_search_text(q) if q else ""

    if norm_q:
        sim_expr = func.similarity(Perfume.search_text, norm_q)
        tokens = [token for token in norm_q.split() if token]
        search_clauses = [
            Perfume.search_text.ilike(f"%{norm_q}%"),
            sim_expr >= 0.2,
        ]
        if len(tokens) >= 2:
            search_clauses.append(and_(*[Perfume.search_text.ilike(f"%{tok}%") for tok in tokens]))
        conditions.append(or_(*search_clauses))
    else:
        sim_expr = None

    if brand_slug:
        conditions.append(Brand.slug == brand_slug.strip().lower())

    if gender:
        conditions.append(func.lower(Perfume.gender) == gender.strip().lower())

    if concentration:
        conditions.append(func.lower(Perfume.concentration) == concentration.strip().lower())

    bind_params: dict[str, str] = {}
    if note:
        norm_note = normalize_search_text(note)
        if norm_note:
            conditions.append(
                text(
                    "EXISTS ("
                    "SELECT 1 FROM jsonb_each(perfumes.notes) AS l(k, arr), "
                    "jsonb_array_elements_text(arr) AS n "
                    "WHERE unaccent(lower(n)) LIKE :note_pattern"
                    ")"
                )
            )
            bind_params["note_pattern"] = f"%{norm_note}%"

    count_stmt = select(func.count(Perfume.id)).join(Brand, Perfume.brand_id == Brand.id)
    if conditions:
        count_stmt = count_stmt.where(*conditions)
    total = int(await session.scalar(count_stmt, bind_params) or 0)

    if sim_expr is not None:
        query_stmt = (
            select(Perfume, sim_expr.label("sim_score"))
            .join(Brand, Perfume.brand_id == Brand.id)
            .options(selectinload(Perfume.brand))
            .order_by(desc("sim_score"), asc(Perfume.name))
        )
    else:
        query_stmt = (
            select(Perfume)
            .join(Brand, Perfume.brand_id == Brand.id)
            .options(selectinload(Perfume.brand))
            .order_by(asc(Brand.name), asc(Perfume.name))
        )

    if conditions:
        query_stmt = query_stmt.where(*conditions)
    query_stmt = query_stmt.limit(limit).offset(offset)

    if sim_expr is not None:
        rows = (await session.execute(query_stmt, bind_params)).all()
        perfumes = [row[0] for row in rows]
        scores = {row[0].id: round(float(row[1]), 4) for row in rows}
    else:
        perfumes = list((await session.scalars(query_stmt, bind_params)).all())
        scores = {}

    perfume_ids = [p.id for p in perfumes]
    variant_counts, best_prices = await _get_variant_counts_and_best_prices(session, perfume_ids)

    items = [
        PerfumeSummaryRead(
            id=p.id,
            name=p.name,
            slug=p.slug,
            brand=BrandRead.model_validate(p.brand),
            concentration=p.concentration,
            release_year=p.release_year,
            gender=p.gender,
            accords=list(p.accords or []),
            image_url=p.image_url,
            variants_count=variant_counts.get(p.id, 0),
            best_price_cash_cents=best_prices.get(p.id),
            similarity_score=scores.get(p.id),
        )
        for p in perfumes
    ]

    return PerfumeSearchResponse(items=items, total=total, limit=limit, offset=offset)


async def get_perfume_detail(
    session: AsyncSession,
    perfume_id: uuid.UUID,
) -> PerfumeDetailRead:
    stmt = (
        select(Perfume)
        .where(Perfume.id == perfume_id)
        .options(
            selectinload(Perfume.brand),
            selectinload(Perfume.variants)
            .selectinload(PerfumeVariant.listings)
            .selectinload(StoreListing.store),
            selectinload(Perfume.outgoing_relations)
            .selectinload(PerfumeRelation.target_perfume)
            .selectinload(Perfume.brand),
            selectinload(Perfume.incoming_relations)
            .selectinload(PerfumeRelation.source_perfume)
            .selectinload(Perfume.brand),
        )
    )
    perfume = await session.scalar(stmt)
    if perfume is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Perfume não encontrado.",
        )

    all_listing_ids = [
        listing.id
        for variant in perfume.variants
        for listing in variant.listings
        if listing.is_active
    ]
    latest_by_listing = await _get_latest_snapshots_by_listing(session, all_listing_ids)

    variant_reads: list[PerfumeVariantRead] = []
    overall_best: int | None = None

    for variant in sorted(perfume.variants, key=lambda v: (v.packaging_type, v.volume_ml)):
        offers: list[ListingOfferSummary] = []
        variant_best: int | None = None
        for listing in variant.listings:
            if not listing.is_active:
                continue
            snap = latest_by_listing.get(listing.id)
            if snap and snap.in_stock and (
                variant_best is None or snap.price_cash_cents < variant_best
            ):
                variant_best = snap.price_cash_cents
            offers.append(
                ListingOfferSummary(
                    listing_id=listing.id,
                    store_slug=listing.store.slug,
                    store_name=listing.store.name,
                    url=listing.url,
                    raw_title=listing.raw_title,
                    is_verified=listing.is_verified,
                    latest_price_cash_cents=snap.price_cash_cents if snap else None,
                    latest_price_installment_cents=snap.price_installment_cents if snap else None,
                    max_installments=snap.max_installments if snap else None,
                    in_stock=snap.in_stock if snap else None,
                    captured_at=snap.captured_at if snap else None,
                )
            )

        offers.sort(
            key=lambda o: (
                o.in_stock is not True,
                o.latest_price_cash_cents if o.latest_price_cash_cents is not None else 10**12,
            )
        )
        if variant_best is not None and (overall_best is None or variant_best < overall_best):
            overall_best = variant_best

        variant_reads.append(
            PerfumeVariantRead(
                id=variant.id,
                volume_ml=variant.volume_ml,
                packaging_type=variant.packaging_type,
                ean_gtin=variant.ean_gtin,
                best_price_cash_cents=variant_best,
                offers=offers,
            )
        )

    relations: list[PerfumeRelationRead] = []
    for rel in perfume.outgoing_relations:
        relations.append(
            PerfumeRelationRead(
                relation_type=rel.relation_type,
                direction="outgoing",
                related_perfume_id=rel.target_perfume.id,
                related_perfume_name=rel.target_perfume.name,
                related_perfume_slug=rel.target_perfume.slug,
                related_brand_name=rel.target_perfume.brand.name,
                notes=rel.notes,
            )
        )
    for rel in perfume.incoming_relations:
        relations.append(
            PerfumeRelationRead(
                relation_type=rel.relation_type,
                direction="incoming",
                related_perfume_id=rel.source_perfume.id,
                related_perfume_name=rel.source_perfume.name,
                related_perfume_slug=rel.source_perfume.slug,
                related_brand_name=rel.source_perfume.brand.name,
                notes=rel.notes,
            )
        )

    raw_notes = perfume.notes or {}
    return PerfumeDetailRead(
        id=perfume.id,
        name=perfume.name,
        slug=perfume.slug,
        brand=BrandRead.model_validate(perfume.brand),
        concentration=perfume.concentration,
        release_year=perfume.release_year,
        gender=perfume.gender,
        accords=list(perfume.accords or []),
        image_url=perfume.image_url,
        variants_count=len(variant_reads),
        best_price_cash_cents=overall_best,
        notes=NotesSchema(
            top=list(raw_notes.get("top", [])),
            heart=list(raw_notes.get("heart", [])),
            base=list(raw_notes.get("base", [])),
        ),
        source=perfume.source,
        external_url=perfume.external_url,
        variants=variant_reads,
        relations=relations,
    )


async def create_perfume(
    session: AsyncSession,
    payload: PerfumeCreate,
) -> PerfumeDetailRead:
    brand_name = payload.brand_name.strip()
    brand_slug = slugify(brand_name)

    brand_stmt = (
        insert(Brand)
        .values(name=brand_name, slug=brand_slug, country=payload.brand_country)
        .on_conflict_do_nothing(index_elements=["slug"])
    )
    await session.execute(brand_stmt)
    brand = await session.scalar(select(Brand).where(Brand.slug == brand_slug))
    assert brand is not None

    perfume_slug = build_perfume_slug(brand.slug, payload.name.strip(), payload.concentration)
    existing = await session.scalar(select(Perfume.id).where(Perfume.slug == perfume_slug))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Já existe um perfume cadastrado com esta marca, nome e concentração.",
        )

    perfume = Perfume(
        brand_id=brand.id,
        name=payload.name.strip(),
        slug=perfume_slug,
        search_text=normalize_search_text(brand.name, payload.name, payload.concentration),
        concentration=payload.concentration,
        release_year=payload.release_year,
        gender=payload.gender,
        notes=payload.notes.model_dump(),
        accords=payload.accords,
        source="manual",
        image_url=payload.image_url,
    )
    session.add(perfume)
    await session.flush()

    seen_variants: set[tuple[int, str]] = set()
    for var in payload.variants:
        key = (var.volume_ml, var.packaging_type)
        if key in seen_variants:
            continue
        seen_variants.add(key)
        session.add(
            PerfumeVariant(
                perfume_id=perfume.id,
                volume_ml=var.volume_ml,
                packaging_type=var.packaging_type,
                ean_gtin=var.ean_gtin,
            )
        )

    await session.commit()
    return await get_perfume_detail(session, perfume.id)


async def create_variant(
    session: AsyncSession,
    perfume_id: uuid.UUID,
    payload: PerfumeVariantCreate,
) -> PerfumeVariantRead:
    perfume_exists = await session.scalar(select(Perfume.id).where(Perfume.id == perfume_id))
    if perfume_exists is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Perfume não encontrado.",
        )

    dup = await session.scalar(
        select(PerfumeVariant.id).where(
            PerfumeVariant.perfume_id == perfume_id,
            PerfumeVariant.volume_ml == payload.volume_ml,
            PerfumeVariant.packaging_type == payload.packaging_type,
        )
    )
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Esta variante (volume e tipo) já está cadastrada para o perfume.",
        )

    variant = PerfumeVariant(
        perfume_id=perfume_id,
        volume_ml=payload.volume_ml,
        packaging_type=payload.packaging_type,
        ean_gtin=payload.ean_gtin,
    )
    session.add(variant)
    await session.commit()
    await session.refresh(variant)

    return PerfumeVariantRead(
        id=variant.id,
        volume_ml=variant.volume_ml,
        packaging_type=variant.packaging_type,
        ean_gtin=variant.ean_gtin,
        best_price_cash_cents=None,
        offers=[],
    )


async def list_brands(session: AsyncSession) -> list[BrandRead]:
    rows = (await session.scalars(select(Brand).order_by(asc(Brand.name)))).all()
    return [BrandRead.model_validate(b) for b in rows]


async def list_stores(session: AsyncSession, active_only: bool = True) -> list[StoreRead]:
    stmt = select(Store).order_by(asc(Store.name))
    if active_only:
        stmt = stmt.where(Store.is_active.is_(True))
    rows = (await session.scalars(stmt)).all()
    return [StoreRead.model_validate(s) for s in rows]
