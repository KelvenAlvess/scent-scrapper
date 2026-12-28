"""initial schema with pgvector, pg_trgm and unaccent

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-28 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")

    op.create_table(
        "brands",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=180), nullable=False),
        sa.Column("country", sa.String(length=80), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_brands")),
        sa.UniqueConstraint("name", name=op.f("uq_brands_name")),
        sa.UniqueConstraint("slug", name=op.f("uq_brands_slug")),
    )
    op.create_index(op.f("ix_brands_slug"), "brands", ["slug"], unique=True)

    op.create_table(
        "stores",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("base_url", sa.String(length=300), nullable=False),
        sa.Column("connector_type", sa.String(length=64), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default="true",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stores")),
        sa.UniqueConstraint("slug", name=op.f("uq_stores_slug")),
    )

    op.create_table(
        "user_note_preferences",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("note_name", sa.String(length=120), nullable=False),
        sa.Column("preference", sa.String(length=24), nullable=False),
        sa.Column("weight", sa.Float(), server_default="1.0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_note_preferences")),
        sa.UniqueConstraint("note_name", name=op.f("uq_user_note_preferences_note_name")),
    )

    op.create_table(
        "perfumes",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("brand_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=220), nullable=False),
        sa.Column("slug", sa.String(length=260), nullable=False),
        sa.Column("search_text", sa.String(length=500), nullable=False),
        sa.Column("concentration", sa.String(length=40), nullable=True),
        sa.Column("release_year", sa.Integer(), nullable=True),
        sa.Column("gender", sa.String(length=32), nullable=True),
        sa.Column(
            "notes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text('\'{"top": [], "heart": [], "base": []}\'::jsonb'),
            nullable=False,
        ),
        sa.Column(
            "accords",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("olfactory_embedding", Vector(384), nullable=True),
        sa.Column("source", sa.String(length=64), server_default="manual", nullable=False),
        sa.Column("external_url", sa.String(length=500), nullable=True),
        sa.Column("image_url", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["brand_id"],
            ["brands.id"],
            name=op.f("fk_perfumes_brand_id_brands"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_perfumes")),
        sa.UniqueConstraint("slug", name=op.f("uq_perfumes_slug")),
    )
    op.create_index(op.f("ix_perfumes_brand_id"), "perfumes", ["brand_id"], unique=False)
    op.create_index("ix_perfumes_brand_name", "perfumes", ["brand_id", "name"], unique=False)
    op.execute(
        "CREATE INDEX ix_perfumes_search_text_trgm "
        "ON perfumes USING gin (search_text gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX ix_perfumes_olfactory_embedding_hnsw "
        "ON perfumes USING hnsw (olfactory_embedding vector_cosine_ops)"
    )

    op.create_table(
        "perfume_relations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_perfume_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_perfume_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("relation_type", sa.String(length=32), nullable=False),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["source_perfume_id"],
            ["perfumes.id"],
            name=op.f("fk_perfume_relations_source_perfume_id_perfumes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["target_perfume_id"],
            ["perfumes.id"],
            name=op.f("fk_perfume_relations_target_perfume_id_perfumes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_perfume_relations")),
        sa.UniqueConstraint(
            "source_perfume_id",
            "target_perfume_id",
            "relation_type",
            name="uq_perfume_relations_src_tgt_type",
        ),
    )
    op.create_index(
        op.f("ix_perfume_relations_source_perfume_id"),
        "perfume_relations",
        ["source_perfume_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_perfume_relations_target_perfume_id"),
        "perfume_relations",
        ["target_perfume_id"],
        unique=False,
    )

    op.create_table(
        "perfume_variants",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("perfume_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("volume_ml", sa.Integer(), nullable=False),
        sa.Column(
            "packaging_type",
            sa.String(length=32),
            server_default="regular",
            nullable=False,
        ),
        sa.Column("ean_gtin", sa.String(length=32), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["perfume_id"],
            ["perfumes.id"],
            name=op.f("fk_perfume_variants_perfume_id_perfumes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_perfume_variants")),
        sa.UniqueConstraint(
            "perfume_id",
            "volume_ml",
            "packaging_type",
            name="uq_perfume_variants_perfume_vol_pkg",
        ),
    )
    op.create_index(
        op.f("ix_perfume_variants_perfume_id"),
        "perfume_variants",
        ["perfume_id"],
        unique=False,
    )

    op.create_table(
        "user_perfumes",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("perfume_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=True),
        sa.Column("personal_notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["perfume_id"],
            ["perfumes.id"],
            name=op.f("fk_user_perfumes_perfume_id_perfumes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_perfumes")),
        sa.UniqueConstraint("perfume_id", name=op.f("uq_user_perfumes_perfume_id")),
    )

    op.create_table(
        "store_listings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("variant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("url", sa.String(length=1000), nullable=False),
        sa.Column("external_sku", sa.String(length=120), nullable=True),
        sa.Column("raw_title", sa.String(length=400), nullable=False),
        sa.Column(
            "match_confidence",
            sa.Float(),
            server_default="1.0",
            nullable=False,
        ),
        sa.Column(
            "is_verified",
            sa.Boolean(),
            server_default="false",
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default="true",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name=op.f("fk_store_listings_store_id_stores"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["variant_id"],
            ["perfume_variants.id"],
            name=op.f("fk_store_listings_variant_id_perfume_variants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_store_listings")),
        sa.UniqueConstraint("url", name=op.f("uq_store_listings_url")),
    )
    op.create_index(
        op.f("ix_store_listings_store_id"),
        "store_listings",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_store_listings_variant_active",
        "store_listings",
        ["variant_id", "is_active"],
        unique=False,
    )

    op.create_table(
        "watchlist_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("variant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_price_cents", sa.Integer(), nullable=True),
        sa.Column(
            "notify_all_time_low",
            sa.Boolean(),
            server_default="true",
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default="true",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["variant_id"],
            ["perfume_variants.id"],
            name=op.f("fk_watchlist_items_variant_id_perfume_variants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_watchlist_items")),
        sa.UniqueConstraint("variant_id", name=op.f("uq_watchlist_items_variant_id")),
    )

    op.create_table(
        "price_snapshots",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("store_listing_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("price_cash_cents", sa.Integer(), nullable=False),
        sa.Column("price_installment_cents", sa.Integer(), nullable=True),
        sa.Column("max_installments", sa.Integer(), nullable=True),
        sa.Column(
            "in_stock",
            sa.Boolean(),
            server_default="true",
            nullable=False,
        ),
        sa.Column(
            "captured_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["store_listing_id"],
            ["store_listings.id"],
            name=op.f("fk_price_snapshots_store_listing_id_store_listings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_price_snapshots")),
    )
    op.execute(
        "CREATE INDEX ix_price_snapshots_listing_captured_desc "
        "ON price_snapshots (store_listing_id, captured_at DESC)"
    )

    op.create_table(
        "notification_logs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("watchlist_item_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("store_listing_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("price_cents", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "sent_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["store_listing_id"],
            ["store_listings.id"],
            name=op.f("fk_notification_logs_store_listing_id_store_listings"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["watchlist_item_id"],
            ["watchlist_items.id"],
            name=op.f("fk_notification_logs_watchlist_item_id_watchlist_items"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notification_logs")),
    )
    op.execute(
        "CREATE INDEX ix_notification_logs_cooldown "
        "ON notification_logs (watchlist_item_id, store_listing_id, event_type, sent_at DESC)"
    )


def downgrade() -> None:
    op.drop_index("ix_notification_logs_cooldown", table_name="notification_logs")
    op.drop_table("notification_logs")

    op.drop_index("ix_price_snapshots_listing_captured_desc", table_name="price_snapshots")
    op.drop_table("price_snapshots")

    op.drop_table("watchlist_items")

    op.drop_index("ix_store_listings_variant_active", table_name="store_listings")
    op.drop_index(op.f("ix_store_listings_store_id"), table_name="store_listings")
    op.drop_table("store_listings")

    op.drop_table("user_perfumes")

    op.drop_index(op.f("ix_perfume_variants_perfume_id"), table_name="perfume_variants")
    op.drop_table("perfume_variants")

    op.drop_index(op.f("ix_perfume_relations_target_perfume_id"), table_name="perfume_relations")
    op.drop_index(op.f("ix_perfume_relations_source_perfume_id"), table_name="perfume_relations")
    op.drop_table("perfume_relations")

    op.drop_index("ix_perfumes_olfactory_embedding_hnsw", table_name="perfumes")
    op.drop_index("ix_perfumes_search_text_trgm", table_name="perfumes")
    op.drop_index("ix_perfumes_brand_name", table_name="perfumes")
    op.drop_index(op.f("ix_perfumes_brand_id"), table_name="perfumes")
    op.drop_table("perfumes")

    op.drop_table("user_note_preferences")
    op.drop_table("stores")

    op.drop_index(op.f("ix_brands_slug"), table_name="brands")
    op.drop_table("brands")
