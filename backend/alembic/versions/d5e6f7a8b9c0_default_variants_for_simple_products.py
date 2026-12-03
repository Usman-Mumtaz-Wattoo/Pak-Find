"""Default variants for products without seller-defined variants (audit H-5).

Schema: product_variants.is_default (boolean, default false).

Data: every existing product that has no variant gets one default variant
(SKU 'DEF-<first 16 hex of product id>', title 'Standard', price = base price,
stock 0 — the platform does not invent stock; sellers must set it). Cart items
and bargain sessions without a variant are pointed at that default variant.

Downgrade: cart items and bargain sessions are detached from default variants,
default variants never used by an order are deleted (ordered ones are kept so
order history stays intact), and the column is dropped.

Revision ID: d5e6f7a8b9c0
Revises: c3d4e5f6a7b8
Create Date: 2026-11-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "d5e6f7a8b9c0"
down_revision: str = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "product_variants",
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.execute(
        """
        INSERT INTO product_variants
            (id, product_id, sku, title, price_paisa, stock_quantity, is_active, is_default, created_at, updated_at)
        SELECT gen_random_uuid(), p.id,
               'DEF-' || upper(left(replace(p.id::text, '-', ''), 16)),
               'Standard', p.base_price_paisa, 0, p.is_active, true, now(), now()
        FROM products p
        WHERE NOT EXISTS (SELECT 1 FROM product_variants v WHERE v.product_id = p.id)
        """
    )
    op.execute(
        """
        UPDATE cart_items c SET variant_id = v.id
        FROM product_variants v
        WHERE c.variant_id IS NULL AND v.product_id = c.product_id AND v.is_default
        """
    )
    op.execute(
        """
        UPDATE bargain_sessions b SET variant_id = v.id
        FROM product_variants v
        WHERE b.variant_id IS NULL AND v.product_id = b.product_id AND v.is_default
        """
    )


def downgrade() -> None:
    op.execute(
        """
        UPDATE cart_items SET variant_id = NULL
        WHERE variant_id IN (SELECT id FROM product_variants WHERE is_default)
        """
    )
    op.execute(
        """
        UPDATE bargain_sessions SET variant_id = NULL
        WHERE variant_id IN (SELECT id FROM product_variants WHERE is_default)
        """
    )
    op.execute(
        """
        DELETE FROM product_variants v
        WHERE v.is_default
          AND NOT EXISTS (SELECT 1 FROM order_items oi WHERE oi.variant_id = v.id)
        """
    )
    op.drop_column("product_variants", "is_default")
