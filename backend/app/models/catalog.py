from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.pricing import StoreListing
    from app.models.user import UserPerfume, WatchlistItem


def _default_notes() -> dict[str, list[str]]:
    return {"top": [], "heart": [], "base": []}


class Brand(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "brands"

    name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(180), unique=True, index=True, nullable=False)
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)

    perfumes: Mapped[list[Perfume]] = relationship(
        back_populates="brand",
        cascade="all, delete-orphan",
    )


class Perfume(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "perfumes"
    __table_args__ = (
        Index("ix_perfumes_brand_name", "brand_id", "name"),
        Index(
            "ix_perfumes_search_text_trgm",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
        Index(
            "ix_perfumes_olfactory_embedding_hnsw",
            "olfactory_embedding",
            postgresql_using="hnsw",
            postgresql_ops={"olfactory_embedding": "vector_cosine_ops"},
        ),
    )

    brand_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("brands.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(220), nullable=False)
    slug: Mapped[str] = mapped_column(String(260), unique=True, nullable=False)
    search_text: Mapped[str] = mapped_column(String(500), nullable=False)
    concentration: Mapped[str | None] = mapped_column(String(40), nullable=True)
    release_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(32), nullable=True)
    notes: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=_default_notes,
        server_default='{"top": [], "heart": [], "base": []}',
    )
    accords: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default="[]",
    )
    olfactory_embedding: Mapped[list[float] | None] = mapped_column(
        Vector(384),
        nullable=True,
    )
    source: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="manual",
        server_default="manual",
    )
    external_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    brand: Mapped[Brand] = relationship(back_populates="perfumes")
    variants: Mapped[list[PerfumeVariant]] = relationship(
        back_populates="perfume",
        cascade="all, delete-orphan",
    )
    outgoing_relations: Mapped[list[PerfumeRelation]] = relationship(
        foreign_keys="PerfumeRelation.source_perfume_id",
        back_populates="source_perfume",
        cascade="all, delete-orphan",
    )
    incoming_relations: Mapped[list[PerfumeRelation]] = relationship(
        foreign_keys="PerfumeRelation.target_perfume_id",
        back_populates="target_perfume",
        cascade="all, delete-orphan",
    )
    user_entry: Mapped[UserPerfume | None] = relationship(
        back_populates="perfume",
        uselist=False,
        cascade="all, delete-orphan",
    )


class PerfumeRelation(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "perfume_relations"
    __table_args__ = (
        UniqueConstraint(
            "source_perfume_id",
            "target_perfume_id",
            "relation_type",
            name="uq_perfume_relations_src_tgt_type",
        ),
    )

    source_perfume_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("perfumes.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    target_perfume_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("perfumes.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    relation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    source_perfume: Mapped[Perfume] = relationship(
        foreign_keys=[source_perfume_id],
        back_populates="outgoing_relations",
    )
    target_perfume: Mapped[Perfume] = relationship(
        foreign_keys=[target_perfume_id],
        back_populates="incoming_relations",
    )


class PerfumeVariant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "perfume_variants"
    __table_args__ = (
        UniqueConstraint(
            "perfume_id",
            "volume_ml",
            "packaging_type",
            name="uq_perfume_variants_perfume_vol_pkg",
        ),
    )

    perfume_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("perfumes.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    volume_ml: Mapped[int] = mapped_column(Integer, nullable=False)
    packaging_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="regular",
        server_default="regular",
    )
    ean_gtin: Mapped[str | None] = mapped_column(String(32), nullable=True)

    perfume: Mapped[Perfume] = relationship(back_populates="variants")
    listings: Mapped[list[StoreListing]] = relationship(
        back_populates="variant",
        cascade="all, delete-orphan",
    )
    watchlist_item: Mapped[WatchlistItem | None] = relationship(
        back_populates="variant",
        uselist=False,
        cascade="all, delete-orphan",
    )
