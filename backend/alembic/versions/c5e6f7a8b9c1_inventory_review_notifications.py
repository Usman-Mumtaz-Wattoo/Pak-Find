"""Ask sellers to review zero-stock products (owner decision, 2026-11-10).

Data only: one in-app notification per seller who has active products with no
purchasable stock (e.g. simple products migrated with stock 0). No stock is set.
Downgrade deletes exactly these notifications.

Revision ID: c5e6f7a8b9c1
Revises: b4d5e6f7a8b9
"""

from __future__ import annotations

from alembic import op

revision: str = "c5e6f7a8b9c1"
down_revision: str = "b4d5e6f7a8b9"
branch_labels = None
depends_on = None

TITLE = "Review your inventory"


def upgrade() -> None:
    op.execute(
        f"""
        INSERT INTO notifications (id, user_id, title, message, notification_type, reference_id, is_read, created_at, updated_at)
        SELECT gen_random_uuid(), sp.user_id, '{TITLE}',
               'Some of your products show 0 stock and cannot be bought. Please review and set real stock levels '
               || '(see GET /api/v1/products/me/inventory-review).',
               'inventory_review', sp.id::text, false, now(), now()
        FROM seller_profiles sp
        WHERE EXISTS (
            SELECT 1 FROM products p
            WHERE p.seller_id = sp.id AND p.is_active
              AND NOT EXISTS (
                  SELECT 1 FROM product_variants v
                  WHERE v.product_id = p.id AND v.is_active AND v.stock_quantity > 0
              )
        )
        """
    )


def downgrade() -> None:
    op.execute(f"DELETE FROM notifications WHERE notification_type = 'inventory_review' AND title = '{TITLE}'")
