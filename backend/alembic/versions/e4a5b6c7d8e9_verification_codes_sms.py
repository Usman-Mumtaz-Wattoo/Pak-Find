"""Verification codes, SMS log and users.is_phone_verified (Batch 9).

New tables and one new column with default false; no existing data is changed.
Existing users keep their e-mail verification state; their phone numbers count as
unverified until they enter an SMS code.

Revision ID: e4a5b6c7d8e9
Revises: d3f4a5b6c7d8
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "e4a5b6c7d8e9"
down_revision: str = "d3f4a5b6c7d8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("is_phone_verified", sa.Boolean(), server_default=sa.text("false"), nullable=False)
    )
    op.create_table(
        "verification_codes",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("target", sa.String(320), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_verification_codes_user_purpose", "verification_codes", ["user_id", "purpose", "created_at"]
    )
    op.create_table(
        "sms_messages",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("to_masked", sa.String(32), nullable=False),
        sa.Column("purpose", sa.String(40), nullable=False),
        sa.Column("backend", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("provider_message_id", sa.String(64), nullable=True),
        sa.Column("provider_status", sa.String(30), nullable=True),
        sa.Column("error", sa.String(300), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_sms_messages_user_id", "sms_messages", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_sms_messages_user_id", table_name="sms_messages")
    op.drop_table("sms_messages")
    op.drop_index("ix_verification_codes_user_purpose", table_name="verification_codes")
    op.drop_table("verification_codes")
    op.drop_column("users", "is_phone_verified")
