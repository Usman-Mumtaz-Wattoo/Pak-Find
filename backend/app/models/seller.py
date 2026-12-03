"""Seller Storefront and Delivery Coverage ORM Models."""

import uuid
from typing import TYPE_CHECKING, Any, List, Optional
from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, String, Text, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.document import SellerDocument
    from app.models.product import Product
    from app.models.user import User


class SellerProfile(Base, TimestampMixin):
    """Seller storefront profile model for platform vendors."""

    __tablename__ = "seller_profiles"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    business_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )
    slug: Mapped[str] = mapped_column(
        String(150),
        unique=True,
        nullable=False,
        index=True,
    )
    description: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    city: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )
    primary_area: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )
    address: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    # Pickup is a storefront-level option (decision D-8): only when the seller turns
    # it on and gives a pickup address. Off by default.
    pickup_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        nullable=False,
    )
    pickup_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pickup_instructions: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    business_phone: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
    )
    verification_status: Mapped[str] = mapped_column(
        String(20),
        default="draft",
        nullable=False,
    )
    rejection_reason: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )

    # User entity relationship
    user: Mapped["User"] = relationship(
        "User",
        back_populates="seller_profile",
    )

    # Local fulfillment delivery zones
    delivery_zones: Mapped[List["SellerDeliveryZone"]] = relationship(
        "SellerDeliveryZone",
        back_populates="seller_profile",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    # Private verification documents
    documents: Mapped[List["SellerDocument"]] = relationship(
        "SellerDocument",
        back_populates="seller_profile",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    # Storefront products
    products: Mapped[List["Product"]] = relationship(
        "Product",
        back_populates="seller_profile",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "verification_status" not in kwargs:
            kwargs["verification_status"] = "draft"
        if "pickup_enabled" not in kwargs:
            kwargs["pickup_enabled"] = False
        if "slug" in kwargs and kwargs["slug"]:
            kwargs["slug"] = kwargs["slug"].strip().lower()
        super().__init__(**kwargs)

    @validates("slug")
    def validate_slug(self, key: str, slug: str) -> str:
        """Ensure slug is trimmed and normalized to lowercase."""
        if slug:
            return slug.strip().lower()
        return slug

    def __repr__(self) -> str:
        return f"<SellerProfile(id={self.id}, business_name='{self.business_name}', slug='{self.slug}')>"


class SellerDeliveryZone(Base, TimestampMixin):
    """Local geographic delivery coverage and fee schedule for a seller."""

    __tablename__ = "seller_delivery_zones"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    seller_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seller_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    city: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    area_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    delivery_fee_paisa: Mapped[int] = mapped_column(
        BigInteger,
        default=0,
        nullable=False,
    )
    estimated_delivery_days: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
    )
    is_pickup_available: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    # Seller relationship
    seller_profile: Mapped["SellerProfile"] = relationship(
        "SellerProfile",
        back_populates="delivery_zones",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "delivery_fee_paisa" not in kwargs:
            kwargs["delivery_fee_paisa"] = 0
        if "estimated_delivery_days" not in kwargs:
            kwargs["estimated_delivery_days"] = 1
        if "is_pickup_available" not in kwargs:
            kwargs["is_pickup_available"] = True
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return (
            f"<SellerDeliveryZone(id={self.id}, city='{self.city}', "
            f"area_name='{self.area_name}', fee_paisa={self.delivery_fee_paisa})>"
        )
