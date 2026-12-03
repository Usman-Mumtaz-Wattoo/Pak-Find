"""Alembic migration: create order_disputes, dispute_messages, and notifications tables.

Revision ID: a15d29f02e4b
Revises: d815112c7054
Create Date: 2026-11-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision: str = "a15d29f02e4b"
down_revision: str = "d815112c7054"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create order_disputes, dispute_messages, and notifications tables."""

    # -----------------------------------------------------------------
    # 1. order_disputes
    # -----------------------------------------------------------------
    op.create_table(
        "order_disputes",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("orders.id", ondelete="CASCADE"),
            unique=True,
            nullable=False,
        ),
        sa.Column(
            "buyer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "seller_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("seller_profiles.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "reason",
            sa.String(length=100),
            nullable=False,
        ),
        sa.Column(
            "description",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default="open",
            nullable=False,
        ),
        sa.Column(
            "resolution_notes",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "resolved_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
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
    )
    op.create_index(
        "ix_order_disputes_order_id",
        "order_disputes",
        ["order_id"],
        unique=True,
    )
    op.create_index(
        "ix_order_disputes_buyer_id",
        "order_disputes",
        ["buyer_id"],
        unique=False,
    )
    op.create_index(
        "ix_order_disputes_seller_id",
        "order_disputes",
        ["seller_id"],
        unique=False,
    )

    # -----------------------------------------------------------------
    # 2. dispute_messages
    # -----------------------------------------------------------------
    op.create_table(
        "dispute_messages",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "dispute_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("order_disputes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "sender_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "message_body",
            sa.Text(),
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
    )
    op.create_index(
        "ix_dispute_messages_dispute_id",
        "dispute_messages",
        ["dispute_id"],
        unique=False,
    )
    op.create_index(
        "ix_dispute_messages_sender_id",
        "dispute_messages",
        ["sender_id"],
        unique=False,
    )

    # -----------------------------------------------------------------
    # 3. notifications
    # -----------------------------------------------------------------
    op.create_table(
        "notifications",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "title",
            sa.String(length=200),
            nullable=False,
        ),
        sa.Column(
            "message",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "notification_type",
            sa.String(length=50),
            nullable=False,
        ),
        sa.Column(
            "reference_id",
            sa.String(length=150),
            nullable=True,
        ),
        sa.Column(
            "is_read",
            sa.Boolean(),
            server_default=sa.text("false"),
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
    )
    op.create_index(
        "ix_notifications_user_id",
        "notifications",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop notifications, dispute_messages, and order_disputes tables."""
    op.drop_table("notifications")
    op.drop_table("dispute_messages")
    op.drop_table("order_disputes")
