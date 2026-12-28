import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class NotesSchema(BaseModel):
    top: list[str] = Field(default_factory=list)
    heart: list[str] = Field(default_factory=list)
    base: list[str] = Field(default_factory=list)


class BrandRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    country: str | None = None


class StoreRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    base_url: str
    connector_type: str
    is_active: bool


class ListingOfferSummary(BaseModel):
    listing_id: uuid.UUID
    store_slug: str
    store_name: str
    url: str
    raw_title: str
    is_verified: bool
    latest_price_cash_cents: int | None = None
    latest_price_installment_cents: int | None = None
    max_installments: int | None = None
    in_stock: bool | None = None
    captured_at: datetime | None = None


class PerfumeVariantCreate(BaseModel):
    volume_ml: int = Field(ge=1, le=2000)
    packaging_type: Literal["regular", "tester", "decant", "refill", "coffret"] = "regular"
    ean_gtin: str | None = Field(default=None, max_length=32)


class PerfumeVariantRead(BaseModel):
    id: uuid.UUID
    volume_ml: int
    packaging_type: str
    ean_gtin: str | None = None
    best_price_cash_cents: int | None = None
    offers: list[ListingOfferSummary] = Field(default_factory=list)


class PerfumeRelationRead(BaseModel):
    relation_type: str
    direction: Literal["outgoing", "incoming"]
    related_perfume_id: uuid.UUID
    related_perfume_name: str
    related_perfume_slug: str
    related_brand_name: str
    notes: str | None = None


class PerfumeSummaryRead(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    brand: BrandRead
    concentration: str | None = None
    release_year: int | None = None
    gender: str | None = None
    accords: list[str] = Field(default_factory=list)
    image_url: str | None = None
    variants_count: int = 0
    best_price_cash_cents: int | None = None
    similarity_score: float | None = None


class PerfumeDetailRead(PerfumeSummaryRead):
    notes: NotesSchema = Field(default_factory=NotesSchema)
    source: str
    external_url: str | None = None
    variants: list[PerfumeVariantRead] = Field(default_factory=list)
    relations: list[PerfumeRelationRead] = Field(default_factory=list)


class PerfumeCreate(BaseModel):
    brand_name: str = Field(min_length=1, max_length=160)
    brand_country: str | None = Field(default=None, max_length=80)
    name: str = Field(min_length=1, max_length=220)
    concentration: str | None = Field(default=None, max_length=40)
    release_year: int | None = Field(default=None, ge=1700, le=2100)
    gender: str | None = Field(default=None, max_length=32)
    notes: NotesSchema = Field(default_factory=NotesSchema)
    accords: list[str] = Field(default_factory=list)
    image_url: str | None = Field(default=None, max_length=500)
    variants: list[PerfumeVariantCreate] = Field(default_factory=list)


class PerfumeSearchResponse(BaseModel):
    items: list[PerfumeSummaryRead]
    total: int
    limit: int
    offset: int
