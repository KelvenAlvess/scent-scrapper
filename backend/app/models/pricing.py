from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    desc,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.catalog import PerfumeVariant
    from app.models.user import NotificationLog


class Store(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "stores"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    base_url: Mapped[str] = mapped_column(String(300), nullable=False)
    connector_type: Mapped[str] = mapped_column(String(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    listings: Mapped[list[StoreListing]] = relationship(
        back_populates="store",
        cascade="all, delete-orphan",
    )


class StoreListing(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "store_listings"
    __table_args__ = (
        Index("ix_store_listings_variant_active", "variant_id", "is_active"),
    )

    variant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("perfume_variants.id", ondelete="CASCADE"),
        nullable=False,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    url: Mapped[str] = mapped_column(String(1000), unique=True, nullable=False)
    external_sku: Mapped[str | None] = mapped_column(String(120), nullable=True)
    raw_title: Mapped[str] = mapped_column(String(400), nullable=False)
    match_confidence: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=1.0,
        server_default="1.0",
    )
    is_verified: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    variant: Mapped[PerfumeVariant] = relationship(back_populates="listings")
    store: Mapped[Store] = relationship(back_populates="listings")
    snapshots: Mapped[list[PriceSnapshot]] = relationship(
        back_populates="listing",
        cascade="all, delete-orphan",
    )
    notification_logs: Mapped[list[NotificationLog]] = relationship(
        back_populates="listing",
    )


class PriceSnapshot(Base):
    __tablename__ = "price_snapshots"
    __table_args__ = (
        Index(
            "ix_price_snapshots_listing_captured_desc",
            "store_listing_id",
            desc("captured_at"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    store_listing_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("store_listings.id", ondelete="CASCADE"),
        nullable=False,
    )
    price_cash_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    price_installment_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_installments: Mapped[int | None] = mapped_column(Integer, nullable=True)
    in_stock: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    listing: Mapped[StoreListing] = relationship(back_populates="snapshots")
