import uuid

from fastapi import HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.catalog import Perfume, PerfumeVariant
from app.models.pricing import PriceSnapshot, StoreListing
from app.models.user import WatchlistItem
from app.schemas.watchlist import (
    WatchlistCreate,
    WatchlistItemRead,
    WatchlistRefreshError,
    WatchlistRefreshResponse,
    WatchlistUpdate,
)
from app.scrapers.registry import ConnectorRegistry, build_default_registry
from app.services.history import compute_variant_price_stats


def _build_item_read(item: WatchlistItem, snapshots: list[PriceSnapshot]) -> WatchlistItemRead:
    variant = item.variant
    perfume = variant.perfume
    active_listings = [listing for listing in variant.listings if listing.is_active]
    stats = compute_variant_price_stats(snapshots)

    target_reached = (
        item.target_price_cents is not None
        and stats.current_best_price_cents is not None
        and stats.current_best_price_cents <= item.target_price_cents
    )

    return WatchlistItemRead(
        id=item.id,
        variant_id=variant.id,
        perfume_id=perfume.id,
        perfume_name=perfume.name,
        brand_name=perfume.brand.name,
        concentration=perfume.concentration,
        volume_ml=variant.volume_ml,
        packaging_type=variant.packaging_type,
        target_price_cents=item.target_price_cents,
        notify_all_time_low=item.notify_all_time_low,
        is_active=item.is_active,
        listings_count=len(active_listings),
        current_best_price_cents=stats.current_best_price_cents,
        all_time_low_cents=stats.all_time_low_cents,
        is_all_time_low=stats.is_all_time_low,
        target_reached=target_reached,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


async def _load_watchlist_item(session: AsyncSession, item_id: uuid.UUID) -> WatchlistItem:
    item = await session.scalar(
        select(WatchlistItem)
        .where(WatchlistItem.id == item_id)
        .options(
            selectinload(WatchlistItem.variant)
            .selectinload(PerfumeVariant.perfume)
            .selectinload(Perfume.brand),
            selectinload(WatchlistItem.variant)
            .selectinload(PerfumeVariant.listings)
            .selectinload(StoreListing.store),
        )
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Item de watchlist não encontrado.",
        )
    return item


async def _load_snapshots_for_listings(
    session: AsyncSession,
    listing_ids: list[uuid.UUID],
) -> dict[uuid.UUID, list[PriceSnapshot]]:
    if not listing_ids:
        return {}
    rows = (
        await session.scalars(
            select(PriceSnapshot).where(PriceSnapshot.store_listing_id.in_(listing_ids))
        )
    ).all()
    grouped: dict[uuid.UUID, list[PriceSnapshot]] = {}
    for snap in rows:
        grouped.setdefault(snap.store_listing_id, []).append(snap)
    return grouped


async def list_watchlist(
    session: AsyncSession,
    *,
    active_only: bool = False,
) -> list[WatchlistItemRead]:
    stmt = (
        select(WatchlistItem)
        .options(
            selectinload(WatchlistItem.variant)
            .selectinload(PerfumeVariant.perfume)
            .selectinload(Perfume.brand),
            selectinload(WatchlistItem.variant)
            .selectinload(PerfumeVariant.listings)
            .selectinload(StoreListing.store),
        )
        .order_by(desc(WatchlistItem.created_at))
    )
    if active_only:
        stmt = stmt.where(WatchlistItem.is_active.is_(True))

    items = list((await session.scalars(stmt)).all())
    all_listing_ids = [
        listing.id
        for item in items
        for listing in item.variant.listings
        if listing.is_active
    ]
    snaps_by_listing = await _load_snapshots_for_listings(session, all_listing_ids)

    result: list[WatchlistItemRead] = []
    for item in items:
        item_snaps = [
            snap
            for listing in item.variant.listings
            if listing.is_active
            for snap in snaps_by_listing.get(listing.id, [])
        ]
        result.append(_build_item_read(item, item_snaps))
    return result


async def create_watchlist_item(
    session: AsyncSession,
    payload: WatchlistCreate,
) -> WatchlistItemRead:
    variant_exists = await session.scalar(
        select(PerfumeVariant.id).where(PerfumeVariant.id == payload.variant_id)
    )
    if variant_exists is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Variante não encontrada.",
        )

    dup = await session.scalar(
        select(WatchlistItem.id).where(WatchlistItem.variant_id == payload.variant_id)
    )
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Esta variante já está na watchlist.",
        )

    item = WatchlistItem(
        variant_id=payload.variant_id,
        target_price_cents=payload.target_price_cents,
        notify_all_time_low=payload.notify_all_time_low,
        is_active=payload.is_active,
    )
    session.add(item)
    await session.commit()

    loaded = await _load_watchlist_item(session, item.id)
    listing_ids = [listing.id for listing in loaded.variant.listings if listing.is_active]
    snaps_by_listing = await _load_snapshots_for_listings(session, listing_ids)
    item_snaps = [snap for lid in listing_ids for snap in snaps_by_listing.get(lid, [])]
    return _build_item_read(loaded, item_snaps)


async def update_watchlist_item(
    session: AsyncSession,
    item_id: uuid.UUID,
    payload: WatchlistUpdate,
) -> WatchlistItemRead:
    item = await _load_watchlist_item(session, item_id)

    fields_set = payload.model_fields_set
    if "target_price_cents" in fields_set:
        item.target_price_cents = payload.target_price_cents
    if "notify_all_time_low" in fields_set and payload.notify_all_time_low is not None:
        item.notify_all_time_low = payload.notify_all_time_low
    if "is_active" in fields_set and payload.is_active is not None:
        item.is_active = payload.is_active

    await session.commit()
    await session.refresh(item)

    listing_ids = [listing.id for listing in item.variant.listings if listing.is_active]
    snaps_by_listing = await _load_snapshots_for_listings(session, listing_ids)
    item_snaps = [snap for lid in listing_ids for snap in snaps_by_listing.get(lid, [])]
    return _build_item_read(item, item_snaps)


async def delete_watchlist_item(session: AsyncSession, item_id: uuid.UUID) -> None:
    item = await session.scalar(select(WatchlistItem).where(WatchlistItem.id == item_id))
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Item de watchlist não encontrado.",
        )
    await session.delete(item)
    await session.commit()


async def refresh_watchlist_item(
    session: AsyncSession,
    item_id: uuid.UUID,
    *,
    registry: ConnectorRegistry | None = None,
) -> WatchlistRefreshResponse:
    active_registry = registry or build_default_registry()
    item = await _load_watchlist_item(session, item_id)
    active_listings = [listing for listing in item.variant.listings if listing.is_active]

    refreshed = 0
    errors: list[WatchlistRefreshError] = []

    for listing in active_listings:
        if active_registry.get(listing.store.slug) is None:
            errors.append(
                WatchlistRefreshError(
                    store_listing_id=listing.id,
                    store_slug=listing.store.slug,
                    url=listing.url,
                    error_type="ConnectorNotFound",
                    message=f"Conector não registrado para '{listing.store.slug}'.",
                )
            )
            continue
        try:
            connector = active_registry.create(listing.store.slug)
            quote = await connector.fetch_listing(listing.url)
            if quote.price_cash_cents is not None:
                session.add(
                    PriceSnapshot(
                        store_listing_id=listing.id,
                        price_cash_cents=quote.price_cash_cents,
                        price_installment_cents=quote.price_installment_cents,
                        max_installments=quote.max_installments,
                        in_stock=quote.in_stock,
                    )
                )
                refreshed += 1
        except Exception as exc:
            errors.append(
                WatchlistRefreshError(
                    store_listing_id=listing.id,
                    store_slug=listing.store.slug,
                    url=listing.url,
                    error_type=type(exc).__name__,
                    message=str(exc),
                )
            )

    if refreshed:
        await session.commit()

    return WatchlistRefreshResponse(
        watchlist_item_id=item.id,
        variant_id=item.variant_id,
        refreshed_count=refreshed,
        errors=errors,
    )
