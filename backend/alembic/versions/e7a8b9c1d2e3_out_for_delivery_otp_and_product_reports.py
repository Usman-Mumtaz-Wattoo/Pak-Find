"""Delivery codes from out_for_delivery; reissue log; product reports.

Owner decisions D-OTP and D-Brand (2026-11-10).

* delivery_otps gains issue_reason, revoked_reason and admin reissue columns.
  Codes already revoked get revoked_reason 'unknown_legacy'.
* Codes still active on orders that are not delivered were issued under the old
  trigger ("shipped"). They are revoked with reason 'trigger_changed'; the buyer
  gets a new one once the seller marks the order out_for_delivery. Downgrade
  restores exactly those codes.
* New table product_reports.

Order statuses are plain strings; no existing order changes status.

Revision ID: e7a8b9c1d2e3
Revises: d6f7a8b9c1d2
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "e7a8b9c1d2e3"
down_revision: str = "d6f7a8b9c1d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("delivery_otps", sa.Column("issue_reason", sa.String(30), server_default="initial", nullable=False))
    op.add_column("delivery_otps", sa.Column("revoked_reason", sa.String(30), nullable=True))
    op.add_column(
        "delivery_otps",
        sa.Column("reissue_authorized_by_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column("delivery_otps", sa.Column("reissue_authorized_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("delivery_otps", sa.Column("reissue_reason", sa.Text(), nullable=True))
    op.execute("UPDATE delivery_otps SET revoked_reason = 'unknown_legacy' WHERE revoked_at IS NOT NULL")
    op.execute(
        """
        UPDATE delivery_otps d SET revoked_at = now(), revoked_reason = 'trigger_changed'
        FROM orders o
        WHERE d.order_id = o.id AND d.used_at IS NULL AND d.revoked_at IS NULL AND o.status <> 'delivered'
        """
    )

    op.create_table(
        "product_reports",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("product_id", sa.UUID(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reporter_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reason", sa.String(30), nullable=False),
        sa.Column("details", sa.Text(), nullable=False),
        sa.Column("brand_id_at_report", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column("review_action", sa.String(30), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_product_reports_product_id", "product_reports", ["product_id"])
    op.create_index("ix_product_reports_status", "product_reports", ["status"])
    op.create_index(
        "uq_product_reports_open_per_reporter",
        "product_reports",
        ["product_id", "reporter_id"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )


def downgrade() -> None:
    op.drop_table("product_reports")
    op.execute("UPDATE delivery_otps SET revoked_at = NULL WHERE revoked_reason = 'trigger_changed'")
    # Orders moved to the new statuses cannot be represented by the old code.
    op.execute("UPDATE orders SET status = 'shipped' WHERE status IN ('out_for_delivery', 'ready_for_pickup')")
    op.drop_column("delivery_otps", "reissue_reason")
    op.drop_column("delivery_otps", "reissue_authorized_at")
    op.drop_column("delivery_otps", "reissue_authorized_by_id")
    op.drop_column("delivery_otps", "revoked_reason")
    op.drop_column("delivery_otps", "issue_reason")
