"""Buyer Product Enquiry and Message Thread ORM Models."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, List, Optional
from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.product import Product
    from app.models.seller import SellerProfile
    from app.models.user import User


class ProductEnquiry(Base, TimestampMixin):
    """Customer enquiry thread for a specific product."""

    __tablename__ = "product_enquiries"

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
    subject: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="open",
        nullable=False,
    )
    enquiry_type: Mapped[str] = mapped_column(
        String(40),
        default="general",
        server_default="general",
        nullable=False,
        deferred=True,
    )
    question_topic: Mapped[Optional[str]] = mapped_column(
        String(40),
        nullable=True,
        deferred=True,
    )
    requested_attribute: Mapped[Optional[str]] = mapped_column(
        String(120),
        nullable=True,
        deferred=True,
    )
    confirmed_available: Mapped[Optional[bool]] = mapped_column(
        Boolean,
        nullable=True,
        deferred=True,
    )
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        deferred=True,
    )
    confirmation_source: Mapped[Optional[str]] = mapped_column(
        String(40),
        nullable=True,
        deferred=True,
    )

    # Relationships
    product: Mapped["Product"] = relationship(
        "Product",
        lazy="selectin",
    )
    buyer: Mapped["User"] = relationship(
        "User",
        foreign_keys=[buyer_id],
        lazy="selectin",
    )
    seller: Mapped["SellerProfile"] = relationship(
        "SellerProfile",
        foreign_keys=[seller_id],
        lazy="selectin",
    )
    messages: Mapped[List["EnquiryMessage"]] = relationship(
        "EnquiryMessage",
        back_populates="enquiry",
        cascade="all, delete-orphan",
        order_by="EnquiryMessage.created_at",
        lazy="selectin",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "status" not in kwargs:
            kwargs["status"] = "open"
        if "enquiry_type" not in kwargs:
            kwargs["enquiry_type"] = "general"
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return f"<ProductEnquiry(id={self.id}, subject='{self.subject}', status='{self.status}')>"


class EnquiryMessage(Base, TimestampMixin):
    """Individual message within an enquiry thread."""

    __tablename__ = "enquiry_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    enquiry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("product_enquiries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sender_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    message_body: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    is_read: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    # Relationships
    enquiry: Mapped["ProductEnquiry"] = relationship(
        "ProductEnquiry",
        back_populates="messages",
    )
    sender: Mapped["User"] = relationship(
        "User",
        foreign_keys=[sender_id],
        lazy="selectin",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return f"<EnquiryMessage(id={self.id}, enquiry_id={self.enquiry_id}, sender_id={self.sender_id})>"
