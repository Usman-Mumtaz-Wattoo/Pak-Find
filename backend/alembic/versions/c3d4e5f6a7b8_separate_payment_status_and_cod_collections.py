"""Separate payment status from order status; record COD cash collections.

Owner decision (2026-11-10): a COD order stays unpaid until cash collection is
explicitly recorded. Order status tracks fulfilment only.

Schema (additive): orders.payment_method, orders.payment_status (default 'pending'),
orders.payment_collected_at, table cod_collections.

Data correction for rows written by the old code, which marked COD orders 'paid'
the moment COD was chosen and accrued commission on money never received:
  * orders paid via COD     -> status 'confirmed' (if still 'paid'), payment_method 'cod',
                               payment_status 'pending'; COD transactions 'completed' -> 'pending';
                               their 'pending' commissions -> 'voided'.
  * orders marked paid by the old unsigned webhook (non-COD gateway)
                            -> payment_status 'unverified' (no evidence money was received).
Downgrade reverses these mappings as closely as the old schema allows
('confirmed' -> 'paid', 'voided' commissions -> 'pending', COD transactions -> 'completed').

Revision ID: c3d4e5f6a7b8
Revises: b7c1e2f3a4d5
Create Date: 2026-11-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3d4e5f6a7b8"
down_revision: str = "b7c1e2f3a4d5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("payment_method", sa.String(length=20), nullable=True))
    op.add_column(
        "orders",
        sa.Column("payment_status", sa.String(length=20), server_default="pending", nullable=False),
    )
    op.add_column("orders", sa.Column("payment_collected_at", sa.TIMESTAMP(timezone=True), nullable=True))
    op.create_table(
        "cod_collections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("orders.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("collected_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column(
            "recorded_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("recorded_by_role", sa.String(length=20), nullable=False),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # --- data correction -------------------------------------------------
    op.execute(
        """
        UPDATE orders SET payment_method = 'cod', payment_status = 'pending',
               status = CASE WHEN status = 'paid' THEN 'confirmed' ELSE status END
        WHERE id IN (SELECT order_id FROM payment_transactions WHERE payment_gateway = 'cod')
        """
    )
    op.execute(
        "UPDATE payment_transactions SET status = 'pending' "
        "WHERE payment_gateway = 'cod' AND status = 'completed'"
    )
    op.execute(
        """
        UPDATE platform_commissions SET status = 'voided'
        WHERE status = 'pending'
          AND order_id IN (SELECT id FROM orders WHERE payment_method = 'cod')
        """
    )
    op.execute(
        """
        UPDATE orders o SET payment_status = 'unverified',
               payment_method = (SELECT t.payment_gateway FROM payment_transactions t
                                 WHERE t.order_id = o.id ORDER BY t.created_at DESC LIMIT 1)
        WHERE o.payment_method IS NULL
          AND o.id IN (SELECT order_id FROM payment_transactions WHERE status = 'completed')
        """
    )


def downgrade() -> None:
    op.execute(
        """
        UPDATE platform_commissions SET status = 'pending'
        WHERE status IN ('voided', 'receivable')
          AND order_id IN (SELECT id FROM orders WHERE payment_method = 'cod')
        """
    )
    op.execute(
        "UPDATE payment_transactions SET status = 'completed' "
        "WHERE payment_gateway = 'cod' AND status IN ('pending', 'collected')"
    )
    op.execute("UPDATE orders SET status = 'paid' WHERE status = 'confirmed'")
    op.drop_table("cod_collections")
    op.drop_column("orders", "payment_collected_at")
    op.drop_column("orders", "payment_status")
    op.drop_column("orders", "payment_method")
