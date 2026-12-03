"""Product, Product Variant, and Product Image ORM Models."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, List, Optional
from sqlalchemy import BigInteger, Boolean, CheckConstraint, Computed, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.catalog import Brand, Category
    from app.models.seller import SellerProfile


class Product(Base, TimestampMixin):
    """Vendor product model."""

    __tablename__ = "products"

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
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    brand_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("brands.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )
    slug: Mapped[str] = mapped_column(
        String(220),
        unique=True,
        nullable=False,
        index=True,
    )
    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    base_price_paisa: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    has_variants: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    is_published: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    # Sellers may switch bargaining off for a product (Batch 5, M-16).
    bargaining_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default="true",
        nullable=False,
    )
    # Explicit seller/system confirmation metadata (Milestone A & E):
    # null means stock has not been explicitly confirmed yet ("unconfirmed").
    # deferred=True: columns added in migration b3c4d5e6f7a8 (postponed on pakfind_dev).
    # They are excluded from the main SELECT so the query works even if the
    # columns are absent; availability_service handles None gracefully.
    stock_confirmed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        deferred=True,
    )
    stock_confirmed_source: Mapped[Optional[str]] = mapped_column(
        String(40),
        nullable=True,
        deferred=True,
    )
    # Full-text search document (audit M-5): maintained by PostgreSQL itself.
    # 'simple' configuration: no English stemming, so Urdu and Roman Urdu words
    # are matched as written; prefix matching is used for partial words.
    search_vector: Mapped[Optional[str]] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('simple'::regconfig, coalesce(title, '')), 'A') || "
            "setweight(to_tsvector('simple'::regconfig, coalesce(description, '')), 'B')",
            persisted=True,
        ),
        nullable=True,
        deferred=True,
    )

    __table_args__ = (Index("ix_products_search_vector", "search_vector", postgresql_using="gin"),)

    # Relationships
    seller_profile: Mapped["SellerProfile"] = relationship(
        "SellerProfile",
        back_populates="products",
    )
    category: Mapped["Category"] = relationship(
        "Category",
    )
    brand: Mapped[Optional["Brand"]] = relationship(
        "Brand",
    )
    variants: Mapped[List["ProductVariant"]] = relationship(
        "ProductVariant",
        back_populates="product",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    images: Mapped[List["ProductImage"]] = relationship(
        "ProductImage",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="ProductImage.display_order",
        lazy="selectin",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "slug" in kwargs and kwargs["slug"]:
            kwargs["slug"] = kwargs["slug"].strip().lower()
        kwargs.setdefault("bargaining_enabled", True)
        super().__init__(**kwargs)

    @validates("slug")
    def validate_slug(self, key: str, slug: str) -> str:
        """Ensure slug is trimmed and normalized to lowercase."""
        if slug:
            return slug.strip().lower()
        return slug

    def __repr__(self) -> str:
        return f"<Product(id={self.id}, title='{self.title}', slug='{self.slug}')>"


class ProductVariant(Base, TimestampMixin):
    """Specific variant/SKU for a product (e.g. Size/Color combination)."""

    __tablename__ = "product_variants"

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
    sku: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )
    price_paisa: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    stock_quantity: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    # Lowest price the seller accepts in bargaining; never shown publicly. Buyer
    # offers below it are refused automatically (roadmap M13, audit M-16).
    min_bargain_price_paisa: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    # Seller-controlled automatic discount allowance (paisa off listed price).
    # Offers >= max(price - allowance, min_bargain_price_paisa) are auto-approved.
    auto_bargain_allowance_paisa: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    # A product without seller-defined variants gets exactly one default variant so
    # that its stock is tracked like any other SKU (audit H-5).
    is_default: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "min_bargain_price_paisa IS NULL OR min_bargain_price_paisa > 0",
            name="ck_product_variants_min_bargain_positive",
        ),
        CheckConstraint(
            "auto_bargain_allowance_paisa IS NULL OR auto_bargain_allowance_paisa >= 0",
            name="ck_product_variants_auto_bargain_non_negative",
        ),
    )

    # Relationship
    product: Mapped["Product"] = relationship(
        "Product",
        back_populates="variants",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "is_default" not in kwargs:
            kwargs["is_default"] = False
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return f"<ProductVariant(id={self.id}, sku='{self.sku}', title='{self.title}')>"


class ProductImage(Base, TimestampMixin):
    """Gallery and display images associated with a product."""

    __tablename__ = "product_images"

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
    image_url: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    alt_text: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )
    display_order: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    # Relationship
    product: Mapped["Product"] = relationship(
        "Product",
        back_populates="images",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return f"<ProductImage(id={self.id}, url='{self.image_url}', is_primary={self.is_primary})>"
