"""Shopping Cart and Multi-Vendor Order Management ORM Models."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, List, Optional
from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.bargain import BargainSession
    from app.models.product import Product, ProductVariant
    from app.models.seller import SellerProfile
    from app.models.user import User


class CartItem(Base, TimestampMixin):
    """Customer shopping cart item with optional variant and bargain session link."""

    __tablename__ = "cart_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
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
        index=True,
        nullable=True,
    )
    bargain_session_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bargain_sessions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    quantity: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
    )

    # Relationships
    product: Mapped["Product"] = relationship("Product", lazy="selectin")
    variant: Mapped[Optional["ProductVariant"]] = relationship("ProductVariant", lazy="selectin")
    bargain_session: Mapped[Optional["BargainSession"]] = relationship("BargainSession", lazy="selectin")

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "quantity" not in kwargs:
            kwargs["quantity"] = 1
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return f"<CartItem(id={self.id}, user_id={self.user_id}, qty={self.quantity})>"


class Order(Base, TimestampMixin):
    """Multi-vendor customer order scoped to a specific seller storefront."""

    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    order_number: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        nullable=False,
        index=True,
    )
    buyer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    seller_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seller_profiles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending_payment",
        nullable=False,
    )
    subtotal_paisa: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    delivery_fee_paisa: Mapped[int] = mapped_column(
        BigInteger,
        default=0,
        nullable=False,
    )
    total_amount_paisa: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    shipping_city: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
    )
    shipping_area: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
    )
    shipping_address: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    # "delivery" (to the buyer's address within a delivery zone) or "pickup"
    # (from the seller's pickup address). Shipping fields are empty for pickup.
    fulfilment_method: Mapped[str] = mapped_column(
        String(20),
        default="delivery",
        server_default="delivery",
        nullable=False,
    )
    contact_phone: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    delivered_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # Payment is tracked separately from fulfilment (owner decision on COD, 2026-11-10).
    # payment_status: pending | collected | voided | refund_due | unverified
    payment_method: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    payment_status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        server_default="pending",
        nullable=False,
    )
    payment_collected_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    courier_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    tracking_number: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    tracking_status: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    tracking_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    buyer: Mapped["User"] = relationship("User", foreign_keys=[buyer_id], lazy="selectin")
    seller: Mapped["SellerProfile"] = relationship("SellerProfile", foreign_keys=[seller_id], lazy="selectin")
    items: Mapped[List["OrderItem"]] = relationship(
        "OrderItem",
        back_populates="order",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "status" not in kwargs:
            kwargs["status"] = "pending_payment"
        if "delivery_fee_paisa" not in kwargs:
            kwargs["delivery_fee_paisa"] = 0
        if "payment_status" not in kwargs:
            kwargs["payment_status"] = "pending"
        if "fulfilment_method" not in kwargs:
            kwargs["fulfilment_method"] = "delivery"
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return f"<Order(id={self.id}, number='{self.order_number}', status='{self.status}')>"


class OrderItem(Base, TimestampMixin):
    """Line item in an order."""

    __tablename__ = "order_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    variant_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("product_variants.id", ondelete="RESTRICT"),
        index=True,
        nullable=True,
    )
    unit_price_paisa: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    total_price_paisa: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    product_title_snapshot: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    variant_title_snapshot: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    product_slug_snapshot: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    seller_name_snapshot: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    agreed_unit_price_paisa: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)

    # Relationships
    order: Mapped["Order"] = relationship("Order", back_populates="items")
    product: Mapped["Product"] = relationship("Product", lazy="selectin")
    variant: Mapped[Optional["ProductVariant"]] = relationship("ProductVariant", lazy="selectin")

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        super().__init__(**kwargs)

    def _loaded(self, name: str) -> Any:
        """A relationship's value if it is already loaded (never triggers lazy I/O in async code)."""
        state = sa_inspect(self, raiseerr=False)
        if state is None or name in state.unloaded:
            return None
        return getattr(self, name)

    @property
    def product_title(self) -> Optional[str]:
        """Prefer snapshot so historical orders stay readable even if a listing is edited or deleted."""
        if self.product_title_snapshot:
            return self.product_title_snapshot
        product = self._loaded("product")
        return product.title if product is not None else None

    @property
    def variant_title(self) -> Optional[str]:
        if self.variant_title_snapshot:
            return self.variant_title_snapshot
        variant = self._loaded("variant")
        return variant.title if variant is not None else None

    def __repr__(self) -> str:
        return f"<OrderItem(id={self.id}, order_id={self.order_id}, total={self.total_price_paisa})>"


class OrderStatusHistory(Base, TimestampMixin):
    """Append-only record of every order status change and who made it (audit C-4)."""

    __tablename__ = "order_status_history"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    changed_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    note: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        super().__init__(**kwargs)


class CodCollection(Base, TimestampMixin):
    """Record that cash was collected from the buyer for a Cash-on-Delivery order.

    This is the only evidence the system has that money changed hands. It records
    who reported the collection; it is separate from any later remittance of that
    cash (courier to seller, or seller commission to PakFind), which is not modelled yet.
    """

    __tablename__ = "cod_collections"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    amount_paisa: Mapped[int] = mapped_column(BigInteger, nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    recorded_by_role: Mapped[str] = mapped_column(String(20), nullable=False)
    delivery_confirmation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("delivery_confirmations.id", ondelete="RESTRICT"),
        nullable=True,
    )
    note: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        super().__init__(**kwargs)
