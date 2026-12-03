"""Part 2: AI image vectors, courier tracking columns, video reels, and payment protection foundation.

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e2f3a4b5c6d7"
down_revision: str = "d1e2f3a4b5c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("product_embeddings", sa.Column("image_vector_json", sa.Text(), nullable=True))

    op.add_column("orders", sa.Column("courier_code", sa.String(40), nullable=True))
    op.add_column("orders", sa.Column("tracking_number", sa.String(120), nullable=True))
    op.add_column("orders", sa.Column("tracking_status", sa.String(60), nullable=True))
    op.add_column("orders", sa.Column("tracking_updated_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "video_reels",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("seller_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("seller_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("caption", sa.Text(), nullable=True),
        sa.Column("video_url", sa.String(500), nullable=False),
        sa.Column("thumbnail_url", sa.String(500), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("moderation_status", sa.String(30), server_default="approved", nullable=False),
        sa.Column("moderation_reason", sa.String(300), nullable=True),
        sa.Column("view_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_video_reels_seller_id", "video_reels", ["seller_id"])
    op.create_index("ix_video_reels_product_id", "video_reels", ["product_id"])
    op.create_index("ix_video_reels_moderation_status", "video_reels", ["moderation_status"])

    op.create_table(
        "payment_protection_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("payment_transaction_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("payment_transactions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("protection_status", sa.String(30), server_default="not_applicable_cod", nullable=False),
        sa.Column("protected_amount_paisa", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("custody_mode", sa.String(40), server_default="foundation_ledger_only", nullable=False),
        sa.Column("provider_reference", sa.String(120), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("refunded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_payment_protection_records_order_id", "payment_protection_records", ["order_id"], unique=True)
    op.create_index("ix_payment_protection_records_protection_status", "payment_protection_records", ["protection_status"])

    op.create_table(
        "payment_protection_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("record_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("payment_protection_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_status", sa.String(30), nullable=True),
        sa.Column("to_status", sa.String(30), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_payment_protection_events_record_id", "payment_protection_events", ["record_id"])


def downgrade() -> None:
    op.drop_index("ix_payment_protection_events_record_id", table_name="payment_protection_events")
    op.drop_table("payment_protection_events")
    op.drop_index("ix_payment_protection_records_protection_status", table_name="payment_protection_records")
    op.drop_index("ix_payment_protection_records_order_id", table_name="payment_protection_records")
    op.drop_table("payment_protection_records")
    op.drop_index("ix_video_reels_moderation_status", table_name="video_reels")
    op.drop_index("ix_video_reels_product_id", table_name="video_reels")
    op.drop_index("ix_video_reels_seller_id", table_name="video_reels")
    op.drop_table("video_reels")
    op.drop_column("orders", "tracking_updated_at")
    op.drop_column("orders", "tracking_status")
    op.drop_column("orders", "tracking_number")
    op.drop_column("orders", "courier_code")
    op.drop_column("product_embeddings", "image_vector_json")
