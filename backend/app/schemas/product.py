"""Pydantic schemas and DTOs for Products, Variants, and Images."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.schemas.limits import MAX_PAISA, MAX_STOCK


# ---------------------------------------------------------------------------
# ProductVariant Schemas
# ---------------------------------------------------------------------------


class ProductVariantCreate(BaseModel):
    """Payload for creating a product variant."""

    sku: str = Field(..., min_length=2, max_length=100)
    title: str = Field(..., min_length=1, max_length=150)
    price_paisa: int = Field(..., le=MAX_PAISA, ge=0)
    stock_quantity: int = Field(default=0, le=MAX_STOCK, ge=0)
    is_active: bool = True
    min_bargain_price_paisa: Optional[int] = Field(
        default=None,
        le=MAX_PAISA, ge=1,
        description="Lowest offer the seller accepts when bargaining (private; never shown to buyers). "
        "Must be below price_paisa. Omit for no minimum.",
    )
    auto_bargain_allowance_paisa: Optional[int] = Field(
        default=None,
        le=MAX_PAISA, ge=0,
        description="Maximum automatic discount off price_paisa (private). Offers within this allowance "
        "above min_bargain_price_paisa are auto-approved.",
    )

    @model_validator(mode="after")
    def _floor_below_price(self) -> "ProductVariantCreate":
        if self.min_bargain_price_paisa is not None and self.min_bargain_price_paisa >= self.price_paisa:
            raise ValueError("min_bargain_price_paisa must be lower than price_paisa")
        if self.auto_bargain_allowance_paisa is not None and self.auto_bargain_allowance_paisa >= self.price_paisa:
            raise ValueError("auto_bargain_allowance_paisa must be lower than price_paisa")
        return self


class ProductVariantResponse(BaseModel):
    """Product variant response representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    sku: str
    title: str
    price_paisa: int
    stock_quantity: int
    is_active: bool
    is_default: bool = False
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# ProductImage Schemas
# ---------------------------------------------------------------------------


class ProductImageCreate(BaseModel):
    """Payload for creating a product image."""

    image_url: str = Field(..., min_length=1, max_length=500)
    alt_text: Optional[str] = Field(None, max_length=255)
    display_order: int = Field(default=0, ge=0)
    is_primary: bool = False

    @field_validator("image_url")
    @classmethod
    def _https_image_url(cls, v: str) -> str:
        """Absolute https URLs (audit M-14): no javascript:, data:, http: or relative paths.

        One exception (Batch 11): a photo uploaded to PakFind, "/api/v1/media/<uuid>".
        """
        import re
        from urllib.parse import urlsplit

        v = v.strip()
        if any(ch.isspace() or ord(ch) < 32 for ch in v):
            raise ValueError("image_url must not contain whitespace or control characters")
        if re.fullmatch(r"/api/v1/media/[0-9a-fA-F-]{36}", v):
            return v
        parts = urlsplit(v)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            raise ValueError("image_url must be an absolute https URL")
        return v


class ProductImageResponse(BaseModel):
    """Product image response representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    image_url: str
    alt_text: Optional[str] = None
    display_order: int
    is_primary: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Product Schemas
# ---------------------------------------------------------------------------


class ProductCreateRequest(BaseModel):
    """Request payload for creating a new product."""

    category_id: uuid.UUID
    brand_id: Optional[uuid.UUID] = None
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=1)
    base_price_paisa: int = Field(..., le=MAX_PAISA, ge=0)
    is_published: bool = True
    stock_quantity: Optional[int] = Field(
        default=None,
        le=MAX_STOCK, ge=0,
        description="Stock for a product WITHOUT variants (tracked on its default variant). "
        "Defaults to 0; not allowed together with 'variants'.",
    )
    bargaining_enabled: bool = True
    min_bargain_price_paisa: Optional[int] = Field(
        default=None,
        le=MAX_PAISA, ge=1,
        description="Private bargaining minimum for a product WITHOUT variants (must be below base_price_paisa).",
    )
    auto_bargain_allowance_paisa: Optional[int] = Field(
        default=None,
        le=MAX_PAISA, ge=0,
        description="Private automatic discount allowance for a product WITHOUT variants.",
    )
    variants: List[ProductVariantCreate] = Field(default_factory=list)
    images: List[ProductImageCreate] = Field(default_factory=list)


class ProductUpdateRequest(BaseModel):
    """Request payload for updating an existing product."""

    category_id: Optional[uuid.UUID] = None
    brand_id: Optional[uuid.UUID] = None
    title: Optional[str] = Field(None, min_length=3, max_length=200)
    description: Optional[str] = Field(None, min_length=1)
    base_price_paisa: Optional[int] = Field(None, le=MAX_PAISA, ge=0)
    is_published: Optional[bool] = None
    is_active: Optional[bool] = None
    stock_quantity: Optional[int] = Field(
        default=None,
        le=MAX_STOCK, ge=0,
        description="Stock for a product without variants (its default variant).",
    )
    bargaining_enabled: Optional[bool] = None
    min_bargain_price_paisa: Optional[int] = Field(
        default=None,
        le=MAX_PAISA, ge=0,
        description="Private bargaining minimum for a product without variants; 0 removes the minimum.",
    )
    auto_bargain_allowance_paisa: Optional[int] = Field(
        default=None,
        le=MAX_PAISA, ge=0,
        description="Private automatic discount allowance for a product without variants; 0 removes it.",
    )
    variants: Optional[List[ProductVariantCreate]] = Field(
        default=None,
        description="Full variant list, matched by SKU: existing SKUs are updated, new SKUs created, "
        "missing SKUs removed (or deactivated if they appear in past orders). [] reverts to a single default variant.",
    )
    images: Optional[List[ProductImageCreate]] = None


class ProductSellerIdentity(BaseModel):
    """The shop that actually sells the product (D-Brand: always shown)."""

    id: uuid.UUID
    business_name: str
    slug: str
    city: str
    verification_status: str


class ProductBrandTag(BaseModel):
    """A brand tag on a local-shop product. Never an official-store claim (D-Brand)."""

    brand_id: uuid.UUID
    brand_name: str
    relationship: Literal["independent_reseller"] = "independent_reseller"
    disclaimer: str


def _loaded(obj: Any, attr: str) -> Any:
    """Return a relationship only if already loaded (never trigger async lazy loads)."""
    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy.exc import NoInspectionAvailable

    try:
        state = sa_inspect(obj)
    except NoInspectionAvailable:
        return getattr(obj, attr, None)
    if attr in state.unloaded:
        return None
    return getattr(obj, attr, None)


def brand_disclaimer(seller_name: str, brand_name: str) -> str:
    return (
        f"Sold by {seller_name}, an independent seller. Not an official {brand_name} store and not "
        f"authorised by {brand_name} unless stated by the brand. The seller is responsible for authenticity."
    )


class ProductResponse(BaseModel):
    """Full detailed response representation for a product."""

    model_config = ConfigDict(from_attributes=True)

    seller: Optional[ProductSellerIdentity] = None
    brand_tag: Optional[ProductBrandTag] = None

    id: uuid.UUID
    seller_id: uuid.UUID
    category_id: uuid.UUID
    brand_id: Optional[uuid.UUID] = None
    title: str
    slug: str
    description: str
    base_price_paisa: int
    has_variants: bool
    is_published: bool
    is_active: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    bargaining_enabled: bool = True
    # Published review aggregate; filled on the public product detail endpoint.
    rating_average: Optional[float] = None
    rating_count: int = 0
    variants: List[ProductVariantResponse] = []
    images: List[ProductImageResponse] = []

    @model_validator(mode="before")
    @classmethod
    def _identity_and_tag(cls, data: Any) -> Any:
        if isinstance(data, dict) or not hasattr(data, "seller_id"):
            return data
        seller = _loaded(data, "seller_profile")
        brand = _loaded(data, "brand") if getattr(data, "brand_id", None) else None
        computed = ("seller", "brand_tag", "rating_average", "rating_count")
        values = {name: getattr(data, name) for name in cls.model_fields if name not in computed}
        if seller is not None:
            values["seller"] = ProductSellerIdentity(
                id=seller.id,
                business_name=seller.business_name,
                slug=seller.slug,
                city=seller.city,
                verification_status=seller.verification_status,
            )
        if brand is not None:
            name = seller.business_name if seller is not None else "this seller"
            values["brand_tag"] = ProductBrandTag(
                brand_id=brand.id, brand_name=brand.name, disclaimer=brand_disclaimer(name, brand.name)
            )
        return values


class SellerVariantResponse(ProductVariantResponse):
    """Variant as seen by its own seller: includes the private bargaining minimum."""

    min_bargain_price_paisa: Optional[int] = None
    auto_bargain_allowance_paisa: Optional[int] = None


class SellerProductResponse(ProductResponse):
    """Product as seen by its own seller (never used for public endpoints)."""

    variants: List[SellerVariantResponse] = []
