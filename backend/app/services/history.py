import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import asc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.catalog import Perfume, PerfumeVariant
from app.models.pricing import PriceSnapshot, StoreListing
from app.schemas.watchlist import (
    HistoryRange,
    PriceHistoryStatsRead,
    PricePointRead,
    StorePriceSeriesRead,
    VariantPriceHistoryRead,
)

_RANGE_DELTAS: dict[HistoryRange, timedelta | None] = {
    "30d": timedelta(days=30),
    "90d": timedelta(days=90),
    "1y": timedelta(days=365),
    "all": None,
}


def compute_variant_price_stats(
    snapshots: list[PriceSnapshot],
    *,
    now: datetime | None = None,
) -> PriceHistoryStatsRead:
    if not snapshots:
        return PriceHistoryStatsRead()

    ref_now = now or datetime.now(UTC)
    cutoff_90d = ref_now - timedelta(days=90)

    latest_by_listing: dict[uuid.UUID, PriceSnapshot] = {}
    in_stock_prices: list[int] = []
    in_stock_90d_prices: list[int] = []

    for snap in snapshots:
        prev = latest_by_listing.get(snap.store_listing_id)
        if prev is None or snap.captured_at >= prev.captured_at:
            latest_by_listing[snap.store_listing_id] = snap
        if snap.in_stock:
            in_stock_prices.append(snap.price_cash_cents)
            if snap.captured_at >= cutoff_90d:
                in_stock_90d_prices.append(snap.price_cash_cents)

    latest_in_stock = [s.price_cash_cents for s in latest_by_listing.values() if s.in_stock]
    current_best = min(latest_in_stock) if latest_in_stock else None
    all_time_low = min(in_stock_prices) if in_stock_prices else None
    all_time_high = max(in_stock_prices) if in_stock_prices else None
    avg_90d = (
        round(sum(in_stock_90d_prices) / len(in_stock_90d_prices))
        if in_stock_90d_prices
        else None
    )

    delta_pct: float | None = None
    if current_best is not None and avg_90d and avg_90d > 0:
        delta_pct = round(((current_best - avg_90d) / avg_90d) * 100.0, 2)

    is_atl = (
        current_best is not None
        and all_time_low is not None
        and current_best <= all_time_low
    )

    return PriceHistoryStatsRead(
        current_best_price_cents=current_best,
        all_time_low_cents=all_time_low,
        all_time_high_cents=all_time_high,
        avg_90d_cents=avg_90d,
        delta_vs_avg_90d_pct=delta_pct,
        is_all_time_low=is_atl,
        snapshots_count=len(snapshots),
    )


async def get_variant_price_history(
    session: AsyncSession,
    variant_id: uuid.UUID,
    *,
    range_key: HistoryRange = "90d",
) -> VariantPriceHistoryRead:
    variant = await session.scalar(
        select(PerfumeVariant)
        .where(PerfumeVariant.id == variant_id)
        .options(
            selectinload(PerfumeVariant.perfume).selectinload(Perfume.brand),
            selectinload(PerfumeVariant.watchlist_item),
            selectinload(PerfumeVariant.listings).selectinload(StoreListing.store),
        )
    )
    if variant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Variante não encontrada.",
        )

    active_listings = [listing for listing in variant.listings if listing.is_active]
    listing_ids = [listing.id for listing in active_listings]

    all_snapshots: list[PriceSnapshot] = []
    if listing_ids:
        all_snapshots = list(
            (
                await session.scalars(
                    select(PriceSnapshot)
                    .where(PriceSnapshot.store_listing_id.in_(listing_ids))
                    .order_by(asc(PriceSnapshot.captured_at))
                )
            ).all()
        )

    now = datetime.now(UTC)
    stats = compute_variant_price_stats(all_snapshots, now=now)

    delta = _RANGE_DELTAS[range_key]
    cutoff = (now - delta) if delta is not None else None

    points_by_listing: dict[uuid.UUID, list[PricePointRead]] = {lid: [] for lid in listing_ids}
    for snap in all_snapshots:
        if cutoff is not None and snap.captured_at < cutoff:
            continue
        points_by_listing[snap.store_listing_id].append(
            PricePointRead(
                captured_at=snap.captured_at,
                price_cash_cents=snap.price_cash_cents,
                price_installment_cents=snap.price_installment_cents,
                max_installments=snap.max_installments,
                in_stock=snap.in_stock,
            )
        )

    series = [
        StorePriceSeriesRead(
            store_listing_id=listing.id,
            store_slug=listing.store.slug,
            store_name=listing.store.name,
            url=listing.url,
            points=points_by_listing.get(listing.id, []),
        )
        for listing in sorted(active_listings, key=lambda item: item.store.name)
    ]

    return VariantPriceHistoryRead(
        variant_id=variant.id,
        perfume_id=variant.perfume.id,
        perfume_name=variant.perfume.name,
        brand_name=variant.perfume.brand.name,
        concentration=variant.perfume.concentration,
        volume_ml=variant.volume_ml,
        packaging_type=variant.packaging_type,
        range=range_key,
        target_price_cents=(
            variant.watchlist_item.target_price_cents if variant.watchlist_item else None
        ),
        stats=stats,
        series=series,
    )
