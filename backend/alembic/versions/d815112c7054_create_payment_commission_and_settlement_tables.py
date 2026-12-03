"""Alembic migration: create payment_transactions, seller_settlements, and platform_commissions tables.

Revision ID: d815112c7054
Revises: af37cb13dac7
Create Date: 2026-11-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision: str = "d815112c7054"
down_revision: str = "af37cb13dac7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create seller_settlements, payment_transactions, and platform_commissions tables."""

    # -----------------------------------------------------------------
    # 1. seller_settlements
    # -----------------------------------------------------------------
    op.create_table(
        "seller_settlements",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "seller_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("seller_profiles.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "settlement_number",
            sa.String(length=50),
            unique=True,
            nullable=False,
        ),
        sa.Column(
            "total_payout_paisa",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "payout_channel",
            sa.String(length=50),
            server_default="bank_transfer",
            nullable=False,
        ),
        sa.Column(
            "processed_at",
            sa.DateTime(timezone=True),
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
        "ix_seller_settlements_seller_id",
        "seller_settlements",
        ["seller_id"],
        unique=False,
    )
    op.create_index(
        "ix_seller_settlements_settlement_number",
        "seller_settlements",
        ["settlement_number"],
        unique=True,
    )

    # -----------------------------------------------------------------
    # 2. payment_transactions
    # -----------------------------------------------------------------
    op.create_table(
        "payment_transactions",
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
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "payment_gateway",
            sa.String(length=50),
            nullable=False,
        ),
        sa.Column(
            "gateway_transaction_id",
            sa.String(length=150),
            nullable=True,
        ),
        sa.Column(
            "amount_paisa",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "payment_metadata",
            sa.Text(),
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
        "ix_payment_transactions_order_id",
        "payment_transactions",
        ["order_id"],
        unique=False,
    )
    op.create_index(
        "ix_payment_transactions_user_id",
        "payment_transactions",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_payment_transactions_gateway_transaction_id",
        "payment_transactions",
        ["gateway_transaction_id"],
        unique=False,
    )

    # -----------------------------------------------------------------
    # 3. platform_commissions
    # -----------------------------------------------------------------
    op.create_table(
        "platform_commissions",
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
            "seller_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("seller_profiles.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "gross_amount_paisa",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "commission_rate",
            sa.String(length=20),
            server_default="0.05",
            nullable=False,
        ),
        sa.Column(
            "commission_amount_paisa",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "net_seller_amount_paisa",
            sa.BigInteger(),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "settlement_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("seller_settlements.id", ondelete="SET NULL"),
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
        "ix_platform_commissions_order_id",
        "platform_commissions",
        ["order_id"],
        unique=True,
    )
    op.create_index(
        "ix_platform_commissions_seller_id",
        "platform_commissions",
        ["seller_id"],
        unique=False,
    )
    op.create_index(
        "ix_platform_commissions_settlement_id",
        "platform_commissions",
        ["settlement_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop platform_commissions, payment_transactions, and seller_settlements tables."""
    op.drop_table("platform_commissions")
    op.drop_table("payment_transactions")
    op.drop_table("seller_settlements")
