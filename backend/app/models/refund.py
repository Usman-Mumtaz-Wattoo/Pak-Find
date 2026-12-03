"""Refunds and commission credit adjustments (owner decision D-Refund, 2026-11-10).

Nothing here moves money. A Refund records what is owed to a buyer after an
approved dispute (status ``due``) and becomes ``paid`` only when an admin
records the payment evidence (method, reference, date). Commission credits are
separate, append-only ledger entries: original commissions and payments are
never edited or deleted.
"""

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import TIMESTAMP, BigInteger, CheckConstraint, ForeignKey, String, Text, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Refund(Base, TimestampMixin):
    __tablename__ = "refunds"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    dispute_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("order_disputes.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # full | partial
    amount_paisa: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="due")  # due | paid
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    approved_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    paid_method: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    paid_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    paid_on: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    paid_recorded_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    paid_recorded_at: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("amount_paisa > 0", name="ck_refunds_amount_positive"),
        CheckConstraint("kind IN ('full', 'partial')", name="ck_refunds_kind"),
        CheckConstraint("status IN ('due', 'paid')", name="ck_refunds_status"),
    )


class CommissionAdjustment(Base, TimestampMixin):
    """A credit owed to the seller against commission (e.g. after a refund). Append-only."""

    __tablename__ = "commission_adjustments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    seller_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("seller_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    commission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("platform_commissions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    refund_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("refunds.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(30), nullable=False)  # refund_credit
    amount_paisa: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (CheckConstraint("amount_paisa > 0", name="ck_commission_adjustments_amount_positive"),)


class CommissionCreditApplication(Base, TimestampMixin):
    """Use of (part of) a credit to cover commissions in a commission payment.

    ``pending`` while the payment awaits verification, ``applied`` once verified,
    ``released`` if the payment is rejected (the credit becomes available again).
    """

    __tablename__ = "commission_credit_applications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    adjustment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("commission_adjustments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("commission_payments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    amount_paisa: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")

    __table_args__ = (CheckConstraint("amount_paisa > 0", name="ck_credit_applications_amount_positive"),)


class CommissionPaymentAttachment(Base, TimestampMixin):
    """Receipt/screenshot for a commission payment. Stored privately; admin download only."""

    __tablename__ = "commission_payment_attachments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    payment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("commission_payments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(50), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
