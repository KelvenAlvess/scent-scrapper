import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    watchlist_item_id: uuid.UUID | None = None
    store_listing_id: uuid.UUID | None = None
    channel: str
    event_type: str
    price_cents: int
    status: str
    error_message: str | None = None
    sent_at: datetime


class NotificationTestRequest(BaseModel):
    perfume_name: str = "Sauvage"
    brand_name: str = "Dior"
    volume_ml: int = 100
    store_name: str = "Mercado Livre"
    url: str = "https://www.mercadolivre.com.br/"
    price_cash_cents: int = 49990
    target_price_cents: int | None = 52000


class NotificationTestResponse(BaseModel):
    published: bool
    event_type: str
    exchange: str
    routing_key: str
    message: str
