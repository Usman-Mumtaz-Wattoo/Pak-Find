"""External brand listings, separate from local-shop products (decisions D-5, D-7).

Additive: brand_listings, brand_listing_clicks, brands.managed_by_user_id
(reserved for future brand self-management).

Revision ID: b4d5e6f7a8b9
Revises: a3c4d5e6f7a8
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b4d5e6f7a8b9"
down_revision: str = "a3c4d5e6f7a8"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.add_column("brands", sa.Column("managed_by_user_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.create_table(
        "brand_listings",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("brand_id", UUID, sa.ForeignKey("brands.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("category_id", UUID, sa.ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(220), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("price_paisa", sa.BigInteger(), nullable=True),
        sa.Column("image_url", sa.String(500), nullable=True),
        sa.Column("external_url", sa.String(1000), nullable=False),
        sa.Column("source_type", sa.String(30), nullable=False),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("last_verified_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("last_verified_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "source_type IN ('official_website','official_catalogue','brand_provided','authorized_feed')",
            name="ck_brand_listings_source_type",
        ),
        sa.CheckConstraint("external_url LIKE 'https://%'", name="ck_brand_listings_https"),
    )
    op.create_index("ix_brand_listings_slug", "brand_listings", ["slug"], unique=True)
    op.create_index("ix_brand_listings_brand_id", "brand_listings", ["brand_id"])
    op.create_index("ix_brand_listings_category_id", "brand_listings", ["category_id"])
    op.create_table(
        "brand_listing_clicks",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("listing_id", UUID, sa.ForeignKey("brand_listings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("clicked_at", sa.TIMESTAMP(timezone=True), nullable=False),
    )
    op.create_index("ix_brand_listing_clicks_listing_id", "brand_listing_clicks", ["listing_id"])


def downgrade() -> None:
    op.drop_index("ix_brand_listing_clicks_listing_id", table_name="brand_listing_clicks")
    op.drop_table("brand_listing_clicks")
    op.drop_index("ix_brand_listings_category_id", table_name="brand_listings")
    op.drop_index("ix_brand_listings_brand_id", table_name="brand_listings")
    op.drop_index("ix_brand_listings_slug", table_name="brand_listings")
    op.drop_table("brand_listings")
    op.drop_column("brands", "managed_by_user_id")
