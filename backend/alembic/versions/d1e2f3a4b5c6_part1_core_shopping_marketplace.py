"""Part 1 core shopping & marketplace tables and columns.

Adds:
- saved_addresses
- recent_searches
- recently_viewed_products
- product_variants.auto_bargain_allowance_paisa
- order_items snapshot columns
- media_files S3/R2 storage provider metadata columns & nullable data

Revision ID: d1e2f3a4b5c6
Revises: c4d5e6f7a8b9
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d1e2f3a4b5c6"
down_revision: str = "c4d5e6f7a8b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "saved_addresses",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("label", sa.String(60), nullable=False),
        sa.Column("recipient_name", sa.String(120), nullable=False),
        sa.Column("phone_number", sa.String(25), nullable=False),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("area", sa.String(120), nullable=False),
        sa.Column("address_line", sa.String(500), nullable=False),
        sa.Column("postal_code", sa.String(20), nullable=True),
        sa.Column("delivery_notes", sa.String(300), nullable=True),
        sa.Column("is_default", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_saved_addresses_user_id", "saved_addresses", ["user_id"])

    op.create_table(
        "recent_searches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("query_text", sa.String(200), nullable=False),
        sa.Column("normalized_query", sa.String(200), nullable=False),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("category_slug", sa.String(120), nullable=True),
        sa.Column("result_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("searched_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("user_id", "normalized_query", name="uq_recent_searches_user_query"),
    )
    op.create_index("ix_recent_searches_user_id", "recent_searches", ["user_id"])
    op.create_index("ix_recent_searches_normalized_query", "recent_searches", ["normalized_query"])

    op.create_table(
        "recently_viewed_products",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("viewed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("user_id", "product_id", name="uq_recently_viewed_user_product"),
    )
    op.create_index("ix_recently_viewed_products_user_id", "recently_viewed_products", ["user_id"])
    op.create_index("ix_recently_viewed_products_product_id", "recently_viewed_products", ["product_id"])

    op.add_column("product_variants", sa.Column("auto_bargain_allowance_paisa", sa.BigInteger(), nullable=True))
    op.create_check_constraint(
        "ck_product_variants_auto_bargain_non_negative",
        "product_variants",
        "auto_bargain_allowance_paisa IS NULL OR auto_bargain_allowance_paisa >= 0",
    )

    op.add_column("order_items", sa.Column("product_title_snapshot", sa.String(255), nullable=True))
    op.add_column("order_items", sa.Column("variant_title_snapshot", sa.String(255), nullable=True))
    op.add_column("order_items", sa.Column("product_slug_snapshot", sa.String(255), nullable=True))
    op.add_column("order_items", sa.Column("seller_name_snapshot", sa.String(255), nullable=True))
    op.add_column("order_items", sa.Column("agreed_unit_price_paisa", sa.BigInteger(), nullable=True))

    op.add_column("media_files", sa.Column("storage_provider", sa.String(30), server_default="postgres", nullable=False))
    op.add_column("media_files", sa.Column("object_key", sa.String(500), nullable=True))
    op.add_column("media_files", sa.Column("original_filename", sa.String(255), nullable=True))
    op.alter_column("media_files", "data", existing_type=sa.LargeBinary(), nullable=True)


def downgrade() -> None:
    op.alter_column("media_files", "data", existing_type=sa.LargeBinary(), nullable=False)
    op.drop_column("media_files", "original_filename")
    op.drop_column("media_files", "object_key")
    op.drop_column("media_files", "storage_provider")

    op.drop_column("order_items", "agreed_unit_price_paisa")
    op.drop_column("order_items", "seller_name_snapshot")
    op.drop_column("order_items", "product_slug_snapshot")
    op.drop_column("order_items", "variant_title_snapshot")
    op.drop_column("order_items", "product_title_snapshot")

    op.drop_constraint("ck_product_variants_auto_bargain_non_negative", "product_variants", type_="check")
    op.drop_column("product_variants", "auto_bargain_allowance_paisa")

    op.drop_index("ix_recently_viewed_products_product_id", table_name="recently_viewed_products")
    op.drop_index("ix_recently_viewed_products_user_id", table_name="recently_viewed_products")
    op.drop_table("recently_viewed_products")

    op.drop_index("ix_recent_searches_normalized_query", table_name="recent_searches")
    op.drop_index("ix_recent_searches_user_id", table_name="recent_searches")
    op.drop_table("recent_searches")

    op.drop_index("ix_saved_addresses_user_id", table_name="saved_addresses")
    op.drop_table("saved_addresses")
