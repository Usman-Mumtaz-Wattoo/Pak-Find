"""Alembic migration: create product_embeddings, product_enquiries, and enquiry_messages tables with full-text search GIN index.

Revision ID: 759ce36a6b25
Revises: 46630a39b288
Create Date: 2026-11-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision: str = "759ce36a6b25"
down_revision: str = "46630a39b288"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create product_embeddings, product_enquiries, enquiry_messages, and GIN index."""

    # -----------------------------------------------------------------
    # 1. product_embeddings
    # -----------------------------------------------------------------
    op.create_table(
        "product_embeddings",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "product_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("embedding_text", sa.Text(), nullable=False),
        sa.Column("vector_data", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("product_id", name="uq_product_embeddings_product_id"),
    )
    op.create_index(
        "ix_product_embeddings_product_id",
        "product_embeddings",
        ["product_id"],
        unique=True,
    )

    # -----------------------------------------------------------------
    # 2. product_enquiries
    # -----------------------------------------------------------------
    op.create_table(
        "product_enquiries",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "product_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "buyer_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "seller_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["buyer_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["seller_id"],
            ["seller_profiles.id"],
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_product_enquiries_product_id", "product_enquiries", ["product_id"])
    op.create_index("ix_product_enquiries_buyer_id", "product_enquiries", ["buyer_id"])
    op.create_index("ix_product_enquiries_seller_id", "product_enquiries", ["seller_id"])

    # -----------------------------------------------------------------
    # 3. enquiry_messages
    # -----------------------------------------------------------------
    op.create_table(
        "enquiry_messages",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "enquiry_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "sender_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("message_body", sa.Text(), nullable=False),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["enquiry_id"],
            ["product_enquiries.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sender_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_enquiry_messages_enquiry_id", "enquiry_messages", ["enquiry_id"])
    op.create_index("ix_enquiry_messages_sender_id", "enquiry_messages", ["sender_id"])

    # -----------------------------------------------------------------
    # 4. GIN Full-Text Search Index on products(title, description)
    # -----------------------------------------------------------------
    op.execute(
        sa.text(
            """
            CREATE INDEX IF NOT EXISTS ix_products_fts_gin
            ON products
            USING gin (to_tsvector('english', title || ' ' || description));
            """
        )
    )


def downgrade() -> None:
    """Drop GIN index and tables."""
    op.execute(sa.text("DROP INDEX IF EXISTS ix_products_fts_gin;"))

    op.drop_index("ix_enquiry_messages_sender_id", table_name="enquiry_messages")
    op.drop_index("ix_enquiry_messages_enquiry_id", table_name="enquiry_messages")
    op.drop_table("enquiry_messages")

    op.drop_index("ix_product_enquiries_seller_id", table_name="product_enquiries")
    op.drop_index("ix_product_enquiries_buyer_id", table_name="product_enquiries")
    op.drop_index("ix_product_enquiries_product_id", table_name="product_enquiries")
    op.drop_table("product_enquiries")

    op.drop_index("ix_product_embeddings_product_id", table_name="product_embeddings")
    op.drop_table("product_embeddings")
