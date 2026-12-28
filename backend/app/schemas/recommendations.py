import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.catalog import NotesSchema

CollectionStatus = Literal["owned", "tested", "wishlist", "disliked"]
NotePreferenceType = Literal["preferred", "avoided"]


class RecommendedPerfumeRead(BaseModel):
    perfume_id: uuid.UUID
    name: str
    slug: str
    brand_name: str
    brand_slug: str
    concentration: str | None = None
    gender: str | None = None
    accords: list[str] = Field(default_factory=list)
    notes: NotesSchema = Field(default_factory=NotesSchema)
    image_url: str | None = None
    similarity_score: float
    final_score: float
    best_price_cash_cents: int | None = None
    avg_90d_cents: int | None = None
    delta_vs_avg_90d_pct: float | None = None
    is_all_time_low: bool = False
    is_clone_alternative: bool = False
    reasons: list[str] = Field(default_factory=list)


class SimilarPerfumesResponse(BaseModel):
    source_perfume_id: uuid.UUID
    source_perfume_name: str
    items: list[RecommendedPerfumeRead] = Field(default_factory=list)


class SemanticSearchResponse(BaseModel):
    query: str
    max_price_cents: int | None = None
    items: list[RecommendedPerfumeRead] = Field(default_factory=list)


class UserPerfumeUpsert(BaseModel):
    perfume_id: uuid.UUID
    status: CollectionStatus
    rating: int | None = Field(default=None, ge=1, le=5)
    personal_notes: str | None = Field(default=None, max_length=1000)


class UserPerfumeRead(BaseModel):
    id: uuid.UUID
    perfume_id: uuid.UUID
    perfume_name: str
    brand_name: str
    concentration: str | None = None
    status: CollectionStatus
    rating: int | None = None
    personal_notes: str | None = None
    updated_at: datetime


class UserNotePreferenceUpsert(BaseModel):
    note_name: str = Field(min_length=2, max_length=120)
    preference: NotePreferenceType
    weight: float = Field(default=1.0, gt=0.0, le=5.0)


class UserNotePreferenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    note_name: str
    preference: NotePreferenceType
    weight: float


class ForYouRecommendationsResponse(BaseModel):
    profile_perfumes_count: int
    avoided_notes: list[str] = Field(default_factory=list)
    preferred_notes: list[str] = Field(default_factory=list)
    items: list[RecommendedPerfumeRead] = Field(default_factory=list)
