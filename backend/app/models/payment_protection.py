"""Payment Protection / Escrow Foundation ORM Models.

Tracks explicit protection states and append-only audit events linked to orders
and payment transactions. Does NOT simulate regulated money custody.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, List, Optional

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class PaymentProtectionRecord(Base, TimestampMixin):
    """Order-level payment protection state record."""

    __tablename__ = "payment_protection_records"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    payment_transaction_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payment_transactions.id", ondelete="SET NULL"),
        nullable=True,
    )
    protection_status: Mapped[str] = mapped_column(
        String(30),
        default="not_applicable_cod",
        server_default="not_applicable_cod",
        nullable=False,
        index=True,
    )
    protected_amount_paisa: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0", nullable=False)
    custody_mode: Mapped[str] = mapped_column(
        String(40),
        default="foundation_ledger_only",
        server_default="foundation_ledger_only",
        nullable=False,
    )
    provider_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    refunded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    events: Mapped[List["PaymentProtectionEvent"]] = relationship(
        "PaymentProtectionEvent",
        back_populates="record",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "protection_status" not in kwargs:
            kwargs["protection_status"] = "not_applicable_cod"
        if "custody_mode" not in kwargs:
            kwargs["custody_mode"] = "foundation_ledger_only"
        super().__init__(**kwargs)


class PaymentProtectionEvent(Base, TimestampMixin):
    """Append-only audit log of payment protection state transitions."""

    __tablename__ = "payment_protection_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payment_protection_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    to_status: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    record: Mapped["PaymentProtectionRecord"] = relationship("PaymentProtectionRecord", back_populates="events")

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        super().__init__(**kwargs)
