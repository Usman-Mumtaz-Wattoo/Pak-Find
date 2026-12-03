"""Refunds, commission credit adjustments, credit applications, payment evidence.

Owner decisions D-Refund and D-Commission Evidence (2026-11-10). New tables only;
no existing row changes. Orders already in payment_status 'refund_due' (from
earlier full-refund disputes) get no Refund row automatically: the amount owed
was never recorded with an approval, so an admin must review them (listed by the
check script). Downgrade drops the new tables; evidence files on disk are not
deleted by the migration.

Revision ID: f8b9c1d2e3f4
Revises: e7a8b9c1d2e3
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "f8b9c1d2e3f4"
down_revision: str = "e7a8b9c1d2e3"
branch_labels = None
depends_on = None


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "refunds",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("order_id", sa.UUID(), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("dispute_id", sa.UUID(), sa.ForeignKey("order_disputes.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("approved_by_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("paid_method", sa.String(30), nullable=True),
        sa.Column("paid_reference", sa.String(120), nullable=True),
        sa.Column("paid_on", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("paid_recorded_by_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("paid_recorded_at", sa.TIMESTAMP(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("amount_paisa > 0", name="ck_refunds_amount_positive"),
        sa.CheckConstraint("kind IN ('full', 'partial')", name="ck_refunds_kind"),
        sa.CheckConstraint("status IN ('due', 'paid')", name="ck_refunds_status"),
    )
    op.create_index("ix_refunds_order_id", "refunds", ["order_id"])
    op.create_index("ix_refunds_dispute_id", "refunds", ["dispute_id"])

    op.create_table(
        "commission_adjustments",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("seller_id", sa.UUID(), sa.ForeignKey("seller_profiles.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("commission_id", sa.UUID(), sa.ForeignKey("platform_commissions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("refund_id", sa.UUID(), sa.ForeignKey("refunds.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_by_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("amount_paisa > 0", name="ck_commission_adjustments_amount_positive"),
    )
    for col in ("seller_id", "commission_id", "refund_id"):
        op.create_index(f"ix_commission_adjustments_{col}", "commission_adjustments", [col])

    op.create_table(
        "commission_credit_applications",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("adjustment_id", sa.UUID(), sa.ForeignKey("commission_adjustments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("payment_id", sa.UUID(), sa.ForeignKey("commission_payments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("amount_paisa > 0", name="ck_credit_applications_amount_positive"),
    )
    op.create_index("ix_commission_credit_applications_adjustment_id", "commission_credit_applications", ["adjustment_id"])
    op.create_index("ix_commission_credit_applications_payment_id", "commission_credit_applications", ["payment_id"])

    op.create_table(
        "commission_payment_attachments",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("payment_id", sa.UUID(), sa.ForeignKey("commission_payments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("storage_key", sa.String(255), nullable=False, unique=True),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(50), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("uploaded_by_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_timestamps(),
    )
    op.create_index("ix_commission_payment_attachments_payment_id", "commission_payment_attachments", ["payment_id"])


def downgrade() -> None:
    op.drop_table("commission_payment_attachments")
    op.drop_table("commission_credit_applications")
    op.drop_table("commission_adjustments")
    op.drop_table("refunds")
    # The previous code knows no partial-refund or refunded payment states. A partial
    # refund left the sale standing (cash collected); a full refund was "refund_due".
    op.execute("UPDATE orders SET payment_status = 'collected' WHERE payment_status IN ('partial_refund_due', 'partially_refunded')")
    op.execute("UPDATE orders SET payment_status = 'refund_due' WHERE payment_status = 'refunded'")
