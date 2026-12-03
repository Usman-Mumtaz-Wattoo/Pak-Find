"""Platform Commission and Seller Settlement ORM Models."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, List, Optional
from sqlalchemy import BigInteger, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.order import Order
    from app.models.seller import SellerProfile


class PlatformCommission(Base, TimestampMixin):
    """Platform commission ledger record per customer order."""

    __tablename__ = "platform_commissions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    seller_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seller_profiles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    gross_amount_paisa: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    commission_rate: Mapped[str] = mapped_column(
        String(20),
        default="0.05",
        nullable=False,
    )
    commission_amount_paisa: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    net_seller_amount_paisa: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        nullable=False,
    )
    settlement_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seller_settlements.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # COD commissions owed by the seller are paid to PakFind manually; the payment
    # record that claims to cover this commission (decision D-1).
    commission_payment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("commission_payments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Relationships
    order: Mapped["Order"] = relationship("Order", foreign_keys=[order_id], lazy="selectin")
    seller: Mapped["SellerProfile"] = relationship("SellerProfile", foreign_keys=[seller_id], lazy="selectin")
    settlement: Mapped[Optional["SellerSettlement"]] = relationship(
        "SellerSettlement",
        back_populates="commissions",
        foreign_keys=[settlement_id],
        lazy="selectin",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "commission_rate" not in kwargs:
            kwargs["commission_rate"] = "0.05"
        if "status" not in kwargs:
            kwargs["status"] = "pending"
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return f"<PlatformCommission(id={self.id}, order_id={self.order_id}, net={self.net_seller_amount_paisa}, status='{self.status}')>"


class SellerSettlement(Base, TimestampMixin):
    """Aggregated payout batch for a verified seller."""

    __tablename__ = "seller_settlements"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    seller_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seller_profiles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    settlement_number: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        nullable=False,
        index=True,
    )
    total_payout_paisa: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        nullable=False,
    )
    payout_channel: Mapped[str] = mapped_column(
        String(50),
        default="bank_transfer",
        nullable=False,
    )
    processed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Relationships
    seller: Mapped["SellerProfile"] = relationship("SellerProfile", foreign_keys=[seller_id], lazy="selectin")
    commissions: Mapped[List["PlatformCommission"]] = relationship(
        "PlatformCommission",
        back_populates="settlement",
        lazy="selectin",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "status" not in kwargs:
            kwargs["status"] = "pending"
        if "payout_channel" not in kwargs:
            kwargs["payout_channel"] = "bank_transfer"
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return f"<SellerSettlement(id={self.id}, number='{self.settlement_number}', total={self.total_payout_paisa}, status='{self.status}')>"


class CommissionPayment(Base, TimestampMixin):
    """A seller's payment of COD commission to PakFind, made outside the platform.

    Recorded by the seller or an admin with a reference (e.g. bank transaction ID).
    It settles the listed commissions only when an admin verifies the evidence
    (status submitted -> verified | rejected). Nothing is marked paid automatically.
    ``payment_method``/``reference`` are generic so a future gateway can fill them.
    """

    __tablename__ = "commission_payments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    seller_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("seller_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    amount_paisa: Mapped[int] = mapped_column(BigInteger, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(30), nullable=False)
    reference: Mapped[str] = mapped_column(String(120), nullable=False)
    paid_on: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    evidence_note: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    # The commissions this payment claims to cover, kept even if it is rejected (audit trail).
    claimed_commission_ids: Mapped[List[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list
    )
    status: Mapped[str] = mapped_column(String(20), default="submitted", nullable=False)
    submitted_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    submitted_by_role: Mapped[str] = mapped_column(String(20), nullable=False)
    reviewed_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)

    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("id", uuid.uuid4())
        kwargs.setdefault("status", "submitted")
        super().__init__(**kwargs)
