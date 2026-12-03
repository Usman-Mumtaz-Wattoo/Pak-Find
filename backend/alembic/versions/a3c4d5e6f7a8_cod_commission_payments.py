"""Manual COD commission settlement (decision D-1).

Additive: commission_payments (recorded by seller/admin, verified by admin) and
platform_commissions.commission_payment_id. No existing commission changes status.

Revision ID: a3c4d5e6f7a8
Revises: f2b3c4d5e6f7
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a3c4d5e6f7a8"
down_revision: str = "f2b3c4d5e6f7"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "commission_payments",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("seller_id", UUID, sa.ForeignKey("seller_profiles.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("payment_method", sa.String(30), nullable=False),
        sa.Column("reference", sa.String(120), nullable=False),
        sa.Column("paid_on", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("evidence_note", sa.String(1000), nullable=True),
        sa.Column("claimed_commission_ids", postgresql.ARRAY(UUID), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("submitted_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("submitted_by_role", sa.String(20), nullable=False),
        sa.Column("reviewed_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("review_note", sa.String(1000), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_commission_payments_seller_id", "commission_payments", ["seller_id"])
    op.add_column(
        "platform_commissions",
        sa.Column("commission_payment_id", UUID, sa.ForeignKey("commission_payments.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_platform_commissions_commission_payment_id", "platform_commissions", ["commission_payment_id"])


def downgrade() -> None:
    op.execute("UPDATE platform_commissions SET status = 'receivable' WHERE status = 'paid_to_platform'")
    op.drop_index("ix_platform_commissions_commission_payment_id", table_name="platform_commissions")
    op.drop_column("platform_commissions", "commission_payment_id")
    op.drop_index("ix_commission_payments_seller_id", table_name="commission_payments")
    op.drop_table("commission_payments")
