import uuid
from typing import Literal

from pydantic import BaseModel

AlertEventType = Literal["price.target_reached", "price.all_time_low", "price.test"]


class ScrapeListingJob(BaseModel):
    watchlist_item_id: uuid.UUID
    store_listing_id: uuid.UUID
    store_slug: str
    url: str
    attempt: int = 1


class PriceAlertEvent(BaseModel):
    event_type: AlertEventType
    watchlist_item_id: uuid.UUID | None = None
    store_listing_id: uuid.UUID | None = None
    perfume_name: str
    brand_name: str
    volume_ml: int
    store_name: str
    url: str
    price_cash_cents: int
    target_price_cents: int | None = None
    all_time_low_cents: int | None = None
    avg_90d_cents: int | None = None
