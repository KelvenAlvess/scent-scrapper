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
    Text,
    desc,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.catalog import Perfume, PerfumeVariant
    from app.models.pricing import StoreListing


class WatchlistItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "watchlist_items"

    variant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("perfume_variants.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    target_price_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notify_all_time_low: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    variant: Mapped[PerfumeVariant] = relationship(back_populates="watchlist_item")
    notification_logs: Mapped[list[NotificationLog]] = relationship(
        back_populates="watchlist_item",
    )


class UserPerfume(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "user_perfumes"

    perfume_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("perfumes.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    personal_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    perfume: Mapped[Perfume] = relationship(back_populates="user_entry")


class UserNotePreference(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "user_note_preferences"

    note_name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    preference: Mapped[str] = mapped_column(String(24), nullable=False)
    weight: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=1.0,
        server_default="1.0",
    )


class NotificationLog(Base):
    __tablename__ = "notification_logs"
    __table_args__ = (
        Index(
            "ix_notification_logs_cooldown",
            "watchlist_item_id",
            "store_listing_id",
            "event_type",
            desc("sent_at"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    watchlist_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("watchlist_items.id", ondelete="SET NULL"),
        nullable=True,
    )
    store_listing_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("store_listings.id", ondelete="SET NULL"),
        nullable=True,
    )
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    watchlist_item: Mapped[WatchlistItem | None] = relationship(
        back_populates="notification_logs",
    )
    listing: Mapped[StoreListing | None] = relationship(
        back_populates="notification_logs",
    )
