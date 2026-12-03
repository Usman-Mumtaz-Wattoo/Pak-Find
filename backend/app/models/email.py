"""Transactional e-mail outbox (D-9 boundary, Batch 6).

E-mails are written in the same transaction as the event that causes them, then
delivered after commit. Failed deliveries are retried with back-off. Bodies can
contain one-time links, so they are wiped once delivered.
"""

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import TIMESTAMP, Index, Integer, String, Text, UUID, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

EMAIL_STATUSES = ("pending", "sent", "logged", "failed", "skipped")


class EmailOutbox(Base):
    __tablename__ = "email_outbox"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    to_address: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    body_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # encrypted ("enc1:…"), wiped after delivery
    body_html: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # encrypted, wiped after delivery
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    last_error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    next_attempt_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), server_default=func.now(), nullable=False)
    sent_at: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ix_email_outbox_status_next_attempt", "status", "next_attempt_at"),)
