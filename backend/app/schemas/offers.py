import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class LiveOfferRead(BaseModel):
    store_slug: str
    store_name: str
    url: str
    raw_title: str
    price_cash_cents: int | None = None
    price_installment_cents: int | None = None
    max_installments: int | None = None
    in_stock: bool = True
    external_sku: str | None = None
    image_url: str | None = None
    detected_concentration: str | None = None
    detected_volume_ml: int | None = None
    detected_packaging_type: str = "regular"
    match_confidence: float
    from_cache: bool = False


class StoreSearchErrorRead(BaseModel):
    store_slug: str
    store_name: str
    error_type: str
    message: str


class LiveSearchResponse(BaseModel):
    perfume_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    query: str
    offers: list[LiveOfferRead] = Field(default_factory=list)
    store_errors: list[StoreSearchErrorRead] = Field(default_factory=list)


class StoreListingCreate(BaseModel):
    variant_id: uuid.UUID
    url: str = Field(min_length=8, max_length=1000)
    store_slug: str | None = None
    raw_title: str | None = Field(default=None, max_length=400)
    price_cash_cents: int | None = Field(default=None, gt=0)
    price_installment_cents: int | None = Field(default=None, gt=0)
    max_installments: int | None = Field(default=None, ge=1, le=36)
    in_stock: bool = True
    external_sku: str | None = Field(default=None, max_length=120)
    match_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    is_verified: bool = True


class StoreListingRead(BaseModel):
    id: uuid.UUID
    variant_id: uuid.UUID
    store_slug: str
    store_name: str
    url: str
    external_sku: str | None = None
    raw_title: str
    match_confidence: float
    is_verified: bool
    is_active: bool
    latest_price_cash_cents: int | None = None
    latest_price_installment_cents: int | None = None
    max_installments: int | None = None
    in_stock: bool | None = None
    captured_at: datetime | None = None
