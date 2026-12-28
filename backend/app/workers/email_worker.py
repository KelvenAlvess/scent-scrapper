import structlog

from app.core.broker import broker, email_queue, scent_exchange
from app.core.database import async_session_factory
from app.models.user import NotificationLog
from app.notifications.email import EmailNotifier
from app.schemas.events import PriceAlertEvent

logger = structlog.get_logger(__name__)


@broker.subscriber(email_queue, exchange=scent_exchange)
async def handle_email_alert(event: PriceAlertEvent) -> None:
    notifier = EmailNotifier()
    status_value = "sent"
    error_message: str | None = None

    try:
        await notifier.send_price_alert(event)
        logger.info("email_alert_sent", event_type=event.event_type, perfume=event.perfume_name)
    except Exception as exc:
        status_value = "failed"
        error_message = str(exc)
        logger.error(
            "email_alert_failed",
            event_type=event.event_type,
            perfume=event.perfume_name,
            error=error_message,
        )

    async with async_session_factory() as session:
        session.add(
            NotificationLog(
                watchlist_item_id=event.watchlist_item_id,
                store_listing_id=event.store_listing_id,
                channel="email",
                event_type=event.event_type,
                price_cents=event.price_cash_cents,
                status=status_value,
                error_message=error_message,
            )
        )
        await session.commit()
