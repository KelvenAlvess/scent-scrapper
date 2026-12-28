import structlog

from app.core.broker import broker, push_queue, scent_exchange
from app.core.database import async_session_factory
from app.models.user import NotificationLog
from app.notifications.push import NtfyPushProvider
from app.schemas.events import PriceAlertEvent

logger = structlog.get_logger(__name__)


@broker.subscriber(push_queue, exchange=scent_exchange)
async def handle_push_alert(event: PriceAlertEvent) -> None:
    provider = NtfyPushProvider()
    status_value = "sent"
    error_message: str | None = None

    try:
        await provider.send_price_alert(event)
        logger.info("push_alert_sent", event_type=event.event_type, perfume=event.perfume_name)
    except Exception as exc:
        status_value = "failed"
        error_message = str(exc)
        logger.error(
            "push_alert_failed",
            event_type=event.event_type,
            perfume=event.perfume_name,
            error=error_message,
        )

    async with async_session_factory() as session:
        session.add(
            NotificationLog(
                watchlist_item_id=event.watchlist_item_id,
                store_listing_id=event.store_listing_id,
                channel="push",
                event_type=event.event_type,
                price_cents=event.price_cash_cents,
                status=status_value,
                error_message=error_message,
            )
        )
        await session.commit()
