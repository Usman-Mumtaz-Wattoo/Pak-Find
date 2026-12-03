"""Full-text search column, bargaining minimum price, open-session uniqueness, reviews.

Batch 5 (audit M-5, M-16; roadmap M11, M13; reviews and ratings).

* products.search_vector: generated tsvector ('simple' config, title weight A,
  description weight B) with a GIN index. Replaces the unused expression index
  ix_products_fts_gin ('english' config), which no query used.
* products.bargaining_enabled (default true) and
  product_variants.min_bargain_price_paisa (nullable, > 0).
* One open bargaining session per buyer and variant. Before the unique index is
  created, open sessions past their 24 h window are marked 'expired', and of any
  remaining duplicates only the newest stays open (older ones become 'expired').
  Downgrade drops the index but does not reopen those sessions.
* product_reviews and review_reports tables.

Revision ID: b1d2e3f4a5b6
Revises: a9c1d2e3f4a5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b1d2e3f4a5b6"
down_revision: str = "a9c1d2e3f4a5"
branch_labels = None
depends_on = None

SEARCH_EXPR = (
    "setweight(to_tsvector('simple'::regconfig, coalesce(title, '')), 'A') || "
    "setweight(to_tsvector('simple'::regconfig, coalesce(description, '')), 'B')"
)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.add_column("products", sa.Column("bargaining_enabled", sa.Boolean(), server_default="true", nullable=False))
    op.add_column(
        "products",
        sa.Column("search_vector", postgresql.TSVECTOR(), sa.Computed(SEARCH_EXPR, persisted=True), nullable=True),
    )
    op.create_index("ix_products_search_vector", "products", ["search_vector"], postgresql_using="gin")
    op.execute("DROP INDEX IF EXISTS ix_products_fts_gin")

    op.add_column("product_variants", sa.Column("min_bargain_price_paisa", sa.BigInteger(), nullable=True))
    op.create_check_constraint(
        "ck_product_variants_min_bargain_positive",
        "product_variants",
        "min_bargain_price_paisa IS NULL OR min_bargain_price_paisa > 0",
    )

    op.execute(
        "UPDATE bargain_sessions SET status = 'expired' "
        "WHERE status IN ('pending', 'countered') AND expires_at <= now()"
    )
    op.execute(
        """
        UPDATE bargain_sessions b SET status = 'expired'
        FROM (
            SELECT id, row_number() OVER (PARTITION BY buyer_id, variant_id ORDER BY created_at DESC, id DESC) AS rn
            FROM bargain_sessions WHERE status IN ('pending', 'countered')
        ) d
        WHERE b.id = d.id AND d.rn > 1
        """
    )
    op.create_index(
        "uq_bargain_sessions_open_per_buyer_variant",
        "bargain_sessions",
        ["buyer_id", "variant_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending', 'countered')"),
    )

    op.create_table(
        "product_reviews",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("order_item_id", sa.UUID(), sa.ForeignKey("order_items.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("order_id", sa.UUID(), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", sa.UUID(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("seller_id", sa.UUID(), sa.ForeignKey("seller_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("buyer_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), server_default="published", nullable=False),
        sa.Column("moderation_note", sa.Text(), nullable=True),
        sa.Column("seller_reply", sa.Text(), nullable=True),
        sa.Column("seller_replied_at", sa.TIMESTAMP(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="ck_product_reviews_rating_range"),
        sa.CheckConstraint("status IN ('published', 'hidden')", name="ck_product_reviews_status"),
    )
    for col in ("order_id", "product_id", "seller_id", "buyer_id"):
        op.create_index(f"ix_product_reviews_{col}", "product_reviews", [col])

    op.create_table(
        "review_reports",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("review_id", sa.UUID(), sa.ForeignKey("product_reviews.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reporter_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reason", sa.String(30), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column("review_action", sa.String(30), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        *_timestamps(),
    )
    op.create_index("ix_review_reports_review_id", "review_reports", ["review_id"])
    op.create_index("ix_review_reports_status", "review_reports", ["status"])
    op.create_index(
        "uq_review_reports_open_per_reporter",
        "review_reports",
        ["review_id", "reporter_id"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )


def downgrade() -> None:
    op.drop_table("review_reports")
    op.drop_table("product_reviews")
    op.drop_index("uq_bargain_sessions_open_per_buyer_variant", table_name="bargain_sessions")
    op.drop_constraint("ck_product_variants_min_bargain_positive", "product_variants", type_="check")
    op.drop_column("product_variants", "min_bargain_price_paisa")
    op.drop_index("ix_products_search_vector", table_name="products")
    op.drop_column("products", "search_vector")
    op.drop_column("products", "bargaining_enabled")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_products_fts_gin ON products "
        "USING gin (to_tsvector('english', title || ' ' || description))"
    )
