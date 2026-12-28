import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

HistoryRange = Literal["30d", "90d", "1y", "all"]


class WatchlistCreate(BaseModel):
    variant_id: uuid.UUID
    target_price_cents: int | None = Field(default=None, gt=0)
    notify_all_time_low: bool = True
    is_active: bool = True


class WatchlistUpdate(BaseModel):
    target_price_cents: int | None = Field(default=None, gt=0)
    notify_all_time_low: bool | None = None
    is_active: bool | None = None


class WatchlistItemRead(BaseModel):
    id: uuid.UUID
    variant_id: uuid.UUID
    perfume_id: uuid.UUID
    perfume_name: str
    brand_name: str
    concentration: str | None = None
    volume_ml: int
    packaging_type: str
    target_price_cents: int | None = None
    notify_all_time_low: bool
    is_active: bool
    listings_count: int = 0
    current_best_price_cents: int | None = None
    all_time_low_cents: int | None = None
    is_all_time_low: bool = False
    target_reached: bool = False
    created_at: datetime
    updated_at: datetime


class PricePointRead(BaseModel):
    captured_at: datetime
    price_cash_cents: int
    price_installment_cents: int | None = None
    max_installments: int | None = None
    in_stock: bool


class StorePriceSeriesRead(BaseModel):
    store_listing_id: uuid.UUID
    store_slug: str
    store_name: str
    url: str
    points: list[PricePointRead] = Field(default_factory=list)


class PriceHistoryStatsRead(BaseModel):
    current_best_price_cents: int | None = None
    all_time_low_cents: int | None = None
    all_time_high_cents: int | None = None
    avg_90d_cents: int | None = None
    delta_vs_avg_90d_pct: float | None = None
    is_all_time_low: bool = False
    snapshots_count: int = 0


class VariantPriceHistoryRead(BaseModel):
    variant_id: uuid.UUID
    perfume_id: uuid.UUID
    perfume_name: str
    brand_name: str
    concentration: str | None = None
    volume_ml: int
    packaging_type: str
    range: HistoryRange
    target_price_cents: int | None = None
    stats: PriceHistoryStatsRead
    series: list[StorePriceSeriesRead] = Field(default_factory=list)


class WatchlistRefreshError(BaseModel):
    store_listing_id: uuid.UUID
    store_slug: str
    url: str
    error_type: str
    message: str


class WatchlistRefreshResponse(BaseModel):
    watchlist_item_id: uuid.UUID
    variant_id: uuid.UUID
    refreshed_count: int
    errors: list[WatchlistRefreshError] = Field(default_factory=list)
