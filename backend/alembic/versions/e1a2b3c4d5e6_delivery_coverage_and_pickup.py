"""Delivery coverage and storefront pickup (decision D-8).

Additive: seller_profiles.pickup_enabled/pickup_address/pickup_instructions,
orders.fulfilment_method; orders.shipping_* become nullable (empty for pickup).
No seller gets pickup enabled automatically. The per-zone is_pickup_available
column is kept but no longer used.

Downgrade: pickup orders get '' in the shipping columns so NOT NULL can be restored.

Revision ID: e1a2b3c4d5e6
Revises: d5e6f7a8b9c0
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "e1a2b3c4d5e6"
down_revision: str = "d5e6f7a8b9c0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("seller_profiles", sa.Column("pickup_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("seller_profiles", sa.Column("pickup_address", sa.Text(), nullable=True))
    op.add_column("seller_profiles", sa.Column("pickup_instructions", sa.String(length=255), nullable=True))
    op.add_column("orders", sa.Column("fulfilment_method", sa.String(length=20), server_default="delivery", nullable=False))
    for col in ("shipping_city", "shipping_area", "shipping_address"):
        op.alter_column("orders", col, nullable=True)


def downgrade() -> None:
    op.execute("UPDATE orders SET shipping_city = '' WHERE shipping_city IS NULL")
    op.execute("UPDATE orders SET shipping_area = '' WHERE shipping_area IS NULL")
    op.execute("UPDATE orders SET shipping_address = '' WHERE shipping_address IS NULL")
    for col in ("shipping_city", "shipping_area", "shipping_address"):
        op.alter_column("orders", col, nullable=False)
    op.drop_column("orders", "fulfilment_method")
    op.drop_column("seller_profiles", "pickup_instructions")
    op.drop_column("seller_profiles", "pickup_address")
    op.drop_column("seller_profiles", "pickup_enabled")
