import argparse
import asyncio
from collections.abc import Awaitable, Callable

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.broker import publish_scrape_job
from app.core.config import get_settings
from app.core.database import async_session_factory, dispose_engine
from app.core.logging import configure_logging
from app.models.catalog import PerfumeVariant
from app.models.pricing import StoreListing
from app.models.user import WatchlistItem
from app.schemas.events import ScrapeListingJob

logger = structlog.get_logger(__name__)
JobPublisher = Callable[[ScrapeListingJob], Awaitable[None]]


async def enqueue_active_watchlist_jobs(
    session: AsyncSession,
    job_publisher: JobPublisher,
) -> int:
    stmt = (
        select(WatchlistItem)
        .where(WatchlistItem.is_active.is_(True))
        .options(
            selectinload(WatchlistItem.variant)
            .selectinload(PerfumeVariant.listings)
            .selectinload(StoreListing.store)
        )
    )
    items = list((await session.scalars(stmt)).all())
    published = 0

    for item in items:
        for listing in item.variant.listings:
            if not listing.is_active or not listing.store.is_active:
                continue
            job = ScrapeListingJob(
                watchlist_item_id=item.id,
                store_listing_id=listing.id,
                store_slug=listing.store.slug,
                url=listing.url,
            )
            await job_publisher(job)
            published += 1

    return published


async def _run_cycle() -> None:
    async with async_session_factory() as session:
        count = await enqueue_active_watchlist_jobs(session, publish_scrape_job)
    logger.info("scheduler_cycle_completed", jobs_published=count)


async def _async_main(*, once: bool, run_immediately: bool) -> None:
    settings = get_settings()
    configure_logging(
        log_level=settings.log_level,
        json_logs=settings.app_env == "production",
    )

    try:
        if once:
            await _run_cycle()
            return

        if run_immediately:
            await _run_cycle()

        scheduler = AsyncIOScheduler()
        scheduler.add_job(
            _run_cycle,
            "interval",
            minutes=settings.scheduler_interval_minutes,
            id="watchlist_scrape_cycle",
            replace_existing=True,
        )
        scheduler.start()
        logger.info(
            "scheduler_started",
            interval_minutes=settings.scheduler_interval_minutes,
        )
        stop_event = asyncio.Event()
        await stop_event.wait()
    finally:
        await dispose_engine()


def main() -> None:
    parser = argparse.ArgumentParser(description="Scheduler de coleta periódica da watchlist")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Publica uma rodada de jobs no RabbitMQ e encerra",
    )
    parser.add_argument(
        "--run-immediately",
        action="store_true",
        help="Executa uma rodada imediata antes de iniciar o loop periódico",
    )
    args = parser.parse_args()
    asyncio.run(_async_main(once=args.once, run_immediately=args.run_immediately))


if __name__ == "__main__":
    main()
