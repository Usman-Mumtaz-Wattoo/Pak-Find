"""Smart Bargaining ORM Models for Price Negotiation."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone, timedelta
from typing import TYPE_CHECKING, Any, List, Optional
from sqlalchemy import TIMESTAMP, BigInteger, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.product import Product, ProductVariant
    from app.models.seller import SellerProfile
    from app.models.user import User


def default_bargain_expiry() -> datetime:
    """Return 24 hours from current UTC time."""
    return datetime.now(timezone.utc) + timedelta(hours=24)


class BargainSession(Base, TimestampMixin):
    """Bargaining session between buyer and seller for a product/variant."""

    __tablename__ = "bargain_sessions"
    __table_args__ = (
        # At most one open negotiation per buyer per item, even under concurrent requests.
        Index(
            "uq_bargain_sessions_open_per_buyer_variant",
            "buyer_id",
            "variant_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'countered')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    variant_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("product_variants.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    buyer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    seller_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seller_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        nullable=False,
    )
    original_price_paisa: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    final_agreed_price_paisa: Mapped[Optional[int]] = mapped_column(
        BigInteger,
        nullable=True,
    )
    expires_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        default=default_bargain_expiry,
        nullable=False,
    )

    # Relationships
    product: Mapped["Product"] = relationship("Product", lazy="selectin")
    variant: Mapped[Optional["ProductVariant"]] = relationship("ProductVariant", lazy="selectin")
    buyer: Mapped["User"] = relationship("User", foreign_keys=[buyer_id], lazy="selectin")
    seller: Mapped["SellerProfile"] = relationship("SellerProfile", foreign_keys=[seller_id], lazy="selectin")
    offers: Mapped[List["BargainOffer"]] = relationship(
        "BargainOffer",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="BargainOffer.created_at",
        lazy="selectin",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "status" not in kwargs:
            kwargs["status"] = "pending"
        if "expires_at" not in kwargs:
            kwargs["expires_at"] = default_bargain_expiry()
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return f"<BargainSession(id={self.id}, status='{self.status}', original={self.original_price_paisa})>"


class BargainOffer(Base, TimestampMixin):
    """Offer or counter-offer within an active bargaining session."""

    __tablename__ = "bargain_offers"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bargain_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sender_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    offered_price_paisa: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    note: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )

    # Relationship
    session: Mapped["BargainSession"] = relationship("BargainSession", back_populates="offers")

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return f"<BargainOffer(id={self.id}, price={self.offered_price_paisa})>"
