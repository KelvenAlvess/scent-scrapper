import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models.catalog import Perfume, PerfumeVariant
from app.models.pricing import PriceSnapshot, StoreListing
from app.models.user import NotificationLog, WatchlistItem
from app.schemas.events import PriceAlertEvent, ScrapeListingJob
from app.scrapers.registry import ConnectorRegistry, build_default_registry
from app.services.history import compute_variant_price_stats

AlertPublisher = Callable[[PriceAlertEvent], Awaitable[None]]
CandidateEventType = Literal["price.target_reached", "price.all_time_low"]


async def _is_in_cooldown(
    session: AsyncSession,
    *,
    watchlist_item_id: uuid.UUID,
    store_listing_id: uuid.UUID,
    event_type: str,
    new_price_cents: int,
    cooldown_hours: int,
    now: datetime,
) -> bool:
    if cooldown_hours <= 0:
        return False
    cutoff = now - timedelta(hours=cooldown_hours)
    existing = await session.scalar(
        select(NotificationLog.id)
        .where(
            NotificationLog.watchlist_item_id == watchlist_item_id,
            NotificationLog.store_listing_id == store_listing_id,
            NotificationLog.event_type == event_type,
            NotificationLog.status == "sent",
            NotificationLog.sent_at >= cutoff,
            NotificationLog.price_cents <= new_price_cents,
        )
        .limit(1)
    )
    return existing is not None


async def evaluate_alert_events(
    session: AsyncSession,
    *,
    watchlist_item: WatchlistItem,
    store_listing_id: uuid.UUID,
    new_price_cents: int,
    in_stock: bool,
    previous_all_time_low_cents: int | None,
    cooldown_hours: int | None = None,
    now: datetime | None = None,
) -> list[CandidateEventType]:
    if not in_stock or not watchlist_item.is_active:
        return []

    ref_now = now or datetime.now(UTC)
    effective_cooldown = (
        get_settings().alert_cooldown_hours if cooldown_hours is None else cooldown_hours
    )

    candidates: list[CandidateEventType] = []
    if (
        watchlist_item.target_price_cents is not None
        and new_price_cents <= watchlist_item.target_price_cents
    ):
        candidates.append("price.target_reached")

    if (
        watchlist_item.notify_all_time_low
        and previous_all_time_low_cents is not None
        and new_price_cents < previous_all_time_low_cents
    ):
        candidates.append("price.all_time_low")

    triggered: list[CandidateEventType] = []
    for event_type in candidates:
        in_cooldown = await _is_in_cooldown(
            session,
            watchlist_item_id=watchlist_item.id,
            store_listing_id=store_listing_id,
            event_type=event_type,
            new_price_cents=new_price_cents,
            cooldown_hours=effective_cooldown,
            now=ref_now,
        )
        if not in_cooldown:
            triggered.append(event_type)

    return triggered


async def process_scrape_listing_job(
    session: AsyncSession,
    job: ScrapeListingJob,
    *,
    registry: ConnectorRegistry | None = None,
    alert_publisher: AlertPublisher | None = None,
    cooldown_hours: int | None = None,
) -> list[PriceAlertEvent]:
    listing = await session.scalar(
        select(StoreListing)
        .where(StoreListing.id == job.store_listing_id)
        .options(
            selectinload(StoreListing.store),
            selectinload(StoreListing.variant)
            .selectinload(PerfumeVariant.perfume)
            .selectinload(Perfume.brand),
            selectinload(StoreListing.variant).selectinload(PerfumeVariant.watchlist_item),
            selectinload(StoreListing.variant)
            .selectinload(PerfumeVariant.listings),
        )
    )
    if listing is None or not listing.is_active:
        return []

    variant_listing_ids = [item.id for item in listing.variant.listings if item.is_active]
    previous_snapshots = list(
        (
            await session.scalars(
                select(PriceSnapshot).where(
                    PriceSnapshot.store_listing_id.in_(variant_listing_ids)
                )
            )
        ).all()
    )
    prev_stats = compute_variant_price_stats(previous_snapshots)

    active_registry = registry or build_default_registry()
    connector = active_registry.create(listing.store.slug)
    quote = await connector.fetch_listing(job.url)

    if quote.price_cash_cents is None:
        return []

    new_snapshot = PriceSnapshot(
        store_listing_id=listing.id,
        price_cash_cents=quote.price_cash_cents,
        price_installment_cents=quote.price_installment_cents,
        max_installments=quote.max_installments,
        in_stock=quote.in_stock,
    )
    session.add(new_snapshot)
    await session.flush()

    events: list[PriceAlertEvent] = []
    watchlist_item = listing.variant.watchlist_item
    if watchlist_item is not None and watchlist_item.is_active:
        event_types = await evaluate_alert_events(
            session,
            watchlist_item=watchlist_item,
            store_listing_id=listing.id,
            new_price_cents=quote.price_cash_cents,
            in_stock=quote.in_stock,
            previous_all_time_low_cents=prev_stats.all_time_low_cents,
            cooldown_hours=cooldown_hours,
        )
        for event_type in event_types:
            event = PriceAlertEvent(
                event_type=event_type,
                watchlist_item_id=watchlist_item.id,
                store_listing_id=listing.id,
                perfume_name=listing.variant.perfume.name,
                brand_name=listing.variant.perfume.brand.name,
                volume_ml=listing.variant.volume_ml,
                store_name=listing.store.name,
                url=listing.url,
                price_cash_cents=quote.price_cash_cents,
                target_price_cents=watchlist_item.target_price_cents,
                all_time_low_cents=prev_stats.all_time_low_cents,
                avg_90d_cents=prev_stats.avg_90d_cents,
            )
            events.append(event)

    await session.commit()

    if alert_publisher is not None:
        for event in events:
            await alert_publisher(event)

    return events
