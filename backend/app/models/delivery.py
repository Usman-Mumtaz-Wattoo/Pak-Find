"""Buyer-confirmed delivery: one-time delivery codes and delivery confirmations.

Owner decision (2026-11-10): an order becomes "delivered" only when the seller
enters the code the buyer shares at handover, or through an audited admin
override. Only a hash of the code is stored.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class DeliveryOtp(Base, TimestampMixin):
    """A one-time delivery code issued to the buyer. Only its HMAC is stored."""

    __tablename__ = "delivery_otps"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    issued_to_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Why this code was created: initial | buyer_resend | after_admin_reissue
    issue_reason: Mapped[str] = mapped_column(String(30), default="initial", server_default="initial", nullable=False)
    # Why it stopped working: resend | max_attempts | expired | admin_override | admin_reissue | trigger_changed
    revoked_reason: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    # After max_attempts the buyer may not self-issue a new code until an admin authorises it.
    reissue_authorized_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reissue_authorized_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reissue_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("id", uuid.uuid4())
        kwargs.setdefault("failed_attempts", 0)
        kwargs.setdefault("issue_reason", "initial")
        super().__init__(**kwargs)


class DeliveryConfirmation(Base, TimestampMixin):
    """Evidence that an order was handed over: buyer OTP or an audited admin override."""

    __tablename__ = "delivery_confirmations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    method: Mapped[str] = mapped_column(String(20), nullable=False)  # buyer_otp | admin_override
    otp_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("delivery_otps.id", ondelete="SET NULL"), nullable=True
    )
    confirmed_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("id", uuid.uuid4())
        super().__init__(**kwargs)
