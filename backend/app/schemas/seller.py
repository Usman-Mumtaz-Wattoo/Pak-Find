"""Pydantic DTOs for Seller Storefront and Delivery Zone operations."""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from app.schemas.document import SellerDocumentResponse
from app.schemas.limits import MAX_PAISA


def whatsapp_link(phone: Optional[str]) -> Optional[str]:
    """https://wa.me/<international number> for Pakistani numbers (03xx..., 92..., +92...)."""
    if not phone:
        return None
    digits = "".join(ch for ch in phone if ch.isdigit())
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 11:
        digits = "92" + digits[1:]
    if not (digits.startswith("92") and len(digits) == 12):
        return None  # not a recognisable Pakistani mobile number; no link rather than a wrong one
    return f"https://wa.me/{digits}"


class DeliveryZoneCreate(BaseModel):
    """Payload for creating a delivery zone entry."""

    city: str = Field(..., min_length=1, max_length=100, description="Delivery city name")
    area_name: str = Field(..., min_length=1, max_length=100, description="Specific area or neighborhood name")
    delivery_fee_paisa: int = Field(default=0, le=MAX_PAISA, ge=0, description="Delivery fee in Paisa (100 Paisa = 1 PKR)")
    estimated_delivery_days: int = Field(default=1, ge=1, description="Estimated delivery days")
    is_pickup_available: bool = Field(
        default=False,
        description="Deprecated and ignored: pickup is configured on the storefront (pickup_enabled).",
    )


class DeliveryZoneResponse(BaseModel):
    """Serialized response for a seller delivery zone."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    seller_id: UUID
    city: str
    area_name: str
    delivery_fee_paisa: int
    estimated_delivery_days: int
    is_pickup_available: bool
    created_at: Optional[datetime] = None


def _check_pickup(enabled: Optional[bool], address: Optional[str]) -> None:
    if enabled and (not address or len(address.strip()) < 10):
        raise ValueError("pickup_address (at least 10 characters) is required when pickup is enabled")


def _check_unique_zones(zones: List["DeliveryZoneCreate"]) -> None:
    keys = [(z.city.strip().lower(), z.area_name.strip().lower()) for z in zones]
    if len(keys) != len(set(keys)):
        raise ValueError("Each city/area delivery zone may appear only once")


class SellerOnboardRequest(BaseModel):
    """Payload for seller onboarding / storefront creation."""

    business_name: str = Field(..., min_length=2, max_length=150, description="Business or store display name")
    description: Optional[str] = Field(default=None, description="Short business description")
    city: str = Field(..., min_length=1, max_length=100, description="Seller's primary city")
    primary_area: str = Field(..., min_length=1, max_length=100, description="Seller's primary delivery neighborhood")
    address: Optional[str] = Field(default=None, description="Physical business address")
    business_phone: Optional[str] = Field(default=None, max_length=20, description="Business contact phone number")
    pickup_enabled: bool = Field(default=False, description="Offer customer pickup from the shop")
    pickup_address: Optional[str] = Field(default=None, max_length=500, description="Required when pickup is enabled")
    pickup_instructions: Optional[str] = Field(default=None, max_length=255, description="e.g. opening hours")
    delivery_zones: List[DeliveryZoneCreate] = Field(
        default_factory=list,
        description="Initial list of delivery coverage zones",
    )

    @model_validator(mode="after")
    def _validate(self) -> "SellerOnboardRequest":
        _check_pickup(self.pickup_enabled, self.pickup_address)
        _check_unique_zones(self.delivery_zones)
        return self


class SellerProfileUpdateRequest(BaseModel):
    """Payload for partial PATCH update to an existing seller profile."""

    business_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    description: Optional[str] = Field(default=None)
    city: Optional[str] = Field(default=None, min_length=1, max_length=100)
    primary_area: Optional[str] = Field(default=None, min_length=1, max_length=100)
    address: Optional[str] = Field(default=None)
    business_phone: Optional[str] = Field(default=None, max_length=20)
    pickup_enabled: Optional[bool] = Field(default=None)
    pickup_address: Optional[str] = Field(default=None, max_length=500)
    pickup_instructions: Optional[str] = Field(default=None, max_length=255)
    delivery_zones: Optional[List[DeliveryZoneCreate]] = Field(
        default=None,
        description="Replacement list of delivery zones (replaces all existing zones)",
    )

    @model_validator(mode="after")
    def _validate(self) -> "SellerProfileUpdateRequest":
        if self.delivery_zones:
            _check_unique_zones(self.delivery_zones)
        return self


class SellerProfileResponse(BaseModel):
    """Serialized response for an owned seller storefront profile (includes private status)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    business_name: str
    slug: str
    description: Optional[str] = None
    city: str
    primary_area: str
    address: Optional[str] = None
    business_phone: Optional[str] = None
    pickup_enabled: bool = False
    pickup_address: Optional[str] = None
    pickup_instructions: Optional[str] = None
    verification_status: str
    rejection_reason: Optional[str] = None
    delivery_zones: List[DeliveryZoneResponse] = Field(default_factory=list)
    documents: List[SellerDocumentResponse] = Field(default_factory=list)
    created_at: Optional[datetime] = None


class SellerDirectoryEntry(BaseModel):
    """One verified store in the public directory: name and location only (no phone, address or documents)."""

    model_config = ConfigDict(from_attributes=True)

    business_name: str
    slug: str
    city: str
    primary_area: str
    pickup_enabled: bool = False


class SellerPublicProfileResponse(BaseModel):
    """Sanitized public profile for anonymous guest browsing (omits user_id and rejection_reason)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    business_name: str
    slug: str
    description: Optional[str] = None
    city: str
    primary_area: str
    address: Optional[str] = None
    business_phone: Optional[str] = None
    pickup_enabled: bool = False
    pickup_address: Optional[str] = None
    pickup_instructions: Optional[str] = None
    delivery_zones: List[DeliveryZoneResponse] = Field(default_factory=list)
    created_at: Optional[datetime] = None
    # Aggregate of published reviews (Batch 5).
    rating_average: Optional[float] = None
    rating_count: int = 0

    @computed_field  # type: ignore[prop-decorator]
    @property
    def whatsapp_url(self) -> Optional[str]:
        """WhatsApp click-to-chat link from the business phone (roadmap section G)."""
        return whatsapp_link(self.business_phone)


class SellerDashboardMetrics(BaseModel):
    """Real-time aggregated storefront metrics for the authenticated seller."""

    seller_id: UUID
    business_name: str
    verification_status: str
    generated_at: datetime
    products_total: int
    products_active: int
    products_out_of_stock: int
    orders_total: int
    orders_by_status: dict[str, int]
    revenue_delivered_paisa: int
    cod_collected_paisa: int
    open_enquiries_count: int
    active_bargains_count: int
    open_disputes_count: int
