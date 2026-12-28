import structlog
from faststream.exceptions import RejectMessage

from app.core.broker import broker, publish_price_alert, scent_exchange, scraping_queue
from app.core.database import async_session_factory
from app.schemas.events import ScrapeListingJob
from app.services.alerts import process_scrape_listing_job

logger = structlog.get_logger(__name__)


@broker.subscriber(scraping_queue, exchange=scent_exchange)
async def handle_scrape_listing_job(job: ScrapeListingJob) -> None:
    logger.info(
        "scrape_job_received",
        store_slug=job.store_slug,
        listing_id=str(job.store_listing_id),
        url=job.url,
    )
    try:
        async with async_session_factory() as session:
            events = await process_scrape_listing_job(
                session,
                job,
                alert_publisher=lambda evt: publish_price_alert(evt, active_broker=broker),
            )
        logger.info(
            "scrape_job_completed",
            listing_id=str(job.store_listing_id),
            alerts_emitted=len(events),
        )
    except Exception as exc:
        logger.error(
            "scrape_job_failed_sending_to_dlq",
            store_slug=job.store_slug,
            listing_id=str(job.store_listing_id),
            error=str(exc),
        )
        raise RejectMessage() from exc
