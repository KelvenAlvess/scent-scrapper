from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.broker import publish_price_alert, scent_exchange
from app.core.database import get_db_session
from app.models.user import NotificationLog
from app.schemas.events import PriceAlertEvent
from app.schemas.notifications import (
    NotificationLogRead,
    NotificationTestRequest,
    NotificationTestResponse,
)

router = APIRouter(tags=["notifications"])

AlertPublishFn = Callable[[PriceAlertEvent], Awaitable[None]]


def get_alert_publisher() -> AlertPublishFn:
    return publish_price_alert


@router.get(
    "/notifications",
    response_model=list[NotificationLogRead],
    summary="Lista o histórico recente de alertas enviados",
)
async def list_notifications_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> list[NotificationLogRead]:
    rows = (
        await session.scalars(
            select(NotificationLog).order_by(desc(NotificationLog.sent_at)).limit(limit)
        )
    ).all()
    return [NotificationLogRead.model_validate(row) for row in rows]


@router.post(
    "/notifications/test",
    response_model=NotificationTestResponse,
    summary="Publica um alerta de teste no RabbitMQ para validar e-mail (Mailpit) e push (ntfy)",
)
async def test_notification_endpoint(
    payload: NotificationTestRequest | None = None,
    publisher: AlertPublishFn = Depends(get_alert_publisher),  # noqa: B008
) -> NotificationTestResponse:
    req = payload or NotificationTestRequest()
    event = PriceAlertEvent(
        event_type="price.test",
        perfume_name=req.perfume_name,
        brand_name=req.brand_name,
        volume_ml=req.volume_ml,
        store_name=req.store_name,
        url=req.url,
        price_cash_cents=req.price_cash_cents,
        target_price_cents=req.target_price_cents,
    )
    await publisher(event)
    return NotificationTestResponse(
        published=True,
        event_type=event.event_type,
        exchange=scent_exchange.name,
        routing_key=event.event_type,
        message="Evento de teste publicado no RabbitMQ para as filas de e-mail e push (ntfy).",
    )
