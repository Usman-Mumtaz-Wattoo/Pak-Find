"""Add product stock confirmation metadata and enquiry confirmation columns.

Supports Milestone A (honest availability confirmation timestamps/sources) and
Milestone E (Buyer-Seller Communication Assistant confirmation workflow).
Reversible via downgrade(), dropping only the newly added columns.

Revision ID: b3c4d5e6f7a8
Revises: a2b3c4d5e6f7
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "b3c4d5e6f7a8"
down_revision: str = "a2b3c4d5e6f7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("stock_confirmed_at", sa.TIMESTAMP(timezone=True), nullable=True))
    op.add_column("products", sa.Column("stock_confirmed_source", sa.String(length=40), nullable=True))

    op.add_column(
        "product_enquiries",
        sa.Column("enquiry_type", sa.String(length=40), server_default="general", nullable=False),
    )
    op.add_column("product_enquiries", sa.Column("question_topic", sa.String(length=40), nullable=True))
    op.add_column("product_enquiries", sa.Column("requested_attribute", sa.String(length=120), nullable=True))
    op.add_column("product_enquiries", sa.Column("confirmed_available", sa.Boolean(), nullable=True))
    op.add_column("product_enquiries", sa.Column("confirmed_at", sa.TIMESTAMP(timezone=True), nullable=True))
    op.add_column("product_enquiries", sa.Column("confirmation_source", sa.String(length=40), nullable=True))


def downgrade() -> None:
    op.drop_column("product_enquiries", "confirmation_source")
    op.drop_column("product_enquiries", "confirmed_at")
    op.drop_column("product_enquiries", "confirmed_available")
    op.drop_column("product_enquiries", "requested_attribute")
    op.drop_column("product_enquiries", "question_topic")
    op.drop_column("product_enquiries", "enquiry_type")

    op.drop_column("products", "stock_confirmed_source")
    op.drop_column("products", "stock_confirmed_at")
