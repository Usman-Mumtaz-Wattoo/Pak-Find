"""Remove duplicate unique constraints (audit M-8: migration drift).

Early migrations created both a named UNIQUE constraint and, through the models'
``unique=True, index=True``, a unique index ``ix_<table>_<column>`` on the same
column. Each column was therefore enforced twice and ``alembic check`` reported
drift. This migration drops only the redundant constraint, and only after
verifying that the matching unique index exists, so uniqueness is never lost.
Downgrade recreates the constraints.

Revision ID: a9c1d2e3f4a5
Revises: f8b9c1d2e3f4
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "a9c1d2e3f4a5"
down_revision: str = "f8b9c1d2e3f4"
branch_labels = None
depends_on = None

# (table, redundant constraint, column, unique index that keeps enforcing it)
DUPLICATES = [
    ("brands", "uq_brands_slug", "slug", "ix_brands_slug"),
    ("categories", "uq_categories_slug", "slug", "ix_categories_slug"),
    ("order_disputes", "order_disputes_order_id_key", "order_id", "ix_order_disputes_order_id"),
    ("orders", "uq_orders_order_number", "order_number", "ix_orders_order_number"),
    ("platform_commissions", "platform_commissions_order_id_key", "order_id", "ix_platform_commissions_order_id"),
    ("product_embeddings", "uq_product_embeddings_product_id", "product_id", "ix_product_embeddings_product_id"),
    ("product_variants", "uq_product_variants_sku", "sku", "ix_product_variants_sku"),
    ("products", "uq_products_slug", "slug", "ix_products_slug"),
    ("roles", "roles_name_key", "name", "ix_roles_name"),
    ("seller_profiles", "seller_profiles_slug_key", "slug", "ix_seller_profiles_slug"),
    ("seller_profiles", "seller_profiles_user_id_key", "user_id", "ix_seller_profiles_user_id"),
    ("seller_settlements", "seller_settlements_settlement_number_key", "settlement_number", "ix_seller_settlements_settlement_number"),
    ("users", "users_email_key", "email", "ix_users_email"),
]


def upgrade() -> None:
    bind = op.get_bind()
    for table, constraint, column, index in DUPLICATES:
        has_constraint = bind.execute(
            sa.text("SELECT 1 FROM pg_constraint WHERE conname = :c AND conrelid = CAST(:t AS regclass)"),
            {"c": constraint, "t": table},
        ).scalar()
        if not has_constraint:
            continue  # already absent (e.g. database created from the models)
        index_ok = bind.execute(
            sa.text(
                "SELECT 1 FROM pg_index ix JOIN pg_class i ON i.oid = ix.indexrelid "
                "WHERE i.relname = :i AND ix.indrelid = CAST(:t AS regclass) AND ix.indisunique "
                "AND ix.indnatts = 1 "
                "AND (SELECT attname FROM pg_attribute WHERE attrelid = ix.indrelid AND attnum = ix.indkey[0]) = :col"
            ),
            {"i": index, "t": table, "col": column},
        ).scalar()
        if not index_ok:
            raise RuntimeError(
                f"Refusing to drop {constraint}: unique index {index} on {table}.{column} is missing"
            )
        op.drop_constraint(constraint, table, type_="unique")


def downgrade() -> None:
    for table, constraint, column, _ in DUPLICATES:
        op.create_unique_constraint(constraint, table, [column])
