"""E-mail outbox: HTML body column and code-free subjects (Batch 10).

* Adds ``email_outbox.body_html`` (nullable). New bodies are stored encrypted and wiped
  after delivery (application code; no key is stored in the database).
* Older verification and reset e-mails had the 6-digit code in their subject line, and
  subjects are kept after delivery. Those subjects are replaced by the new code-free
  wording. The codes in them were single-use and expired after 10 minutes; nothing else
  in those rows changes.

Revision ID: f0a1b2c3d4e5
Revises: e4a5b6c7d8e9
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "f0a1b2c3d4e5"
down_revision: str = "e4a5b6c7d8e9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("email_outbox", sa.Column("body_html", sa.Text(), nullable=True))
    op.execute(
        "UPDATE email_outbox SET subject = 'Verify Your PakFind Account' "
        "WHERE subject ~ '^[0-9]{6} is your PakFind verification code'"
    )
    op.execute(
        "UPDATE email_outbox SET subject = 'Reset Your PakFind Password' "
        "WHERE subject ~ '^[0-9]{6} is your PakFind password reset code'"
    )


def downgrade() -> None:
    # Subjects are not restored: they contained one-time codes.
    op.drop_column("email_outbox", "body_html")
