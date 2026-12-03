"""Buyer-confirmed delivery: one-time delivery codes and confirmations.

Additive: delivery_otps (code HMAC only), delivery_confirmations (one per order),
cod_collections.delivery_confirmation_id. Existing delivered orders get no
confirmation row (no evidence exists); an admin can attach an audited one.

Revision ID: f2b3c4d5e6f7
Revises: e1a2b3c4d5e6
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f2b3c4d5e6f7"
down_revision: str = "e1a2b3c4d5e6"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def _ts():
    return [
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "delivery_otps",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("order_id", UUID, sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("used_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("issued_to_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_ts(),
    )
    op.create_index("ix_delivery_otps_order_id", "delivery_otps", ["order_id"])
    op.create_table(
        "delivery_confirmations",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("order_id", UUID, sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("otp_id", UUID, sa.ForeignKey("delivery_otps.id", ondelete="SET NULL"), nullable=True),
        sa.Column("confirmed_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("confirmed_at", sa.TIMESTAMP(timezone=True), nullable=False),
        *_ts(),
    )
    op.add_column(
        "cod_collections",
        sa.Column(
            "delivery_confirmation_id",
            UUID,
            sa.ForeignKey("delivery_confirmations.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("cod_collections", "delivery_confirmation_id")
    op.drop_table("delivery_confirmations")
    op.drop_index("ix_delivery_otps_order_id", table_name="delivery_otps")
    op.drop_table("delivery_otps")
