"""Indexes on foreign keys used by lookups and deletes (Batch 8 audit).

order_items.product_id / variant_id (order-history checks before product/variant
deletion), cart_items.variant_id / bargain_session_id (cart clean-up), and
user_roles.role_id (admin user filter). Indexes only; no data change.

Revision ID: d3f4a5b6c7d8
Revises: c2e3f4a5b6c7
"""

from __future__ import annotations

from alembic import op

revision: str = "d3f4a5b6c7d8"
down_revision: str = "c2e3f4a5b6c7"
branch_labels = None
depends_on = None

INDEXES = [
    ("ix_order_items_product_id", "order_items", "product_id"),
    ("ix_order_items_variant_id", "order_items", "variant_id"),
    ("ix_cart_items_variant_id", "cart_items", "variant_id"),
    ("ix_cart_items_bargain_session_id", "cart_items", "bargain_session_id"),
    ("ix_user_roles_role_id", "user_roles", "role_id"),
]


def upgrade() -> None:
    for name, table, column in INDEXES:
        op.create_index(name, table, [column])


def downgrade() -> None:
    for name, table, _ in INDEXES:
        op.drop_index(name, table_name=table)
