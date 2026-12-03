"""Pydantic schemas and DTOs for Shopping Cart and Orders."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.schemas.limits import MAX_PAISA, MAX_CART_QUANTITY


# ---------------------------------------------------------------------------
# Cart Schemas
# ---------------------------------------------------------------------------


class CartItemCreate(BaseModel):
    """Payload to add an item to the shopping cart."""

    product_id: uuid.UUID
    variant_id: Optional[uuid.UUID] = None
    quantity: int = Field(default=1, ge=1, le=MAX_CART_QUANTITY)


class CartItemQuantityUpdate(BaseModel):
    quantity: int = Field(..., ge=1, le=MAX_CART_QUANTITY)


class CartItemResponse(BaseModel):
    """Serialized shopping cart item with resolved unit price and subtotal."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    product_id: uuid.UUID
    variant_id: Optional[uuid.UUID] = None
    bargain_session_id: Optional[uuid.UUID] = None
    quantity: int
    product_title: str
    variant_title: Optional[str] = None
    seller_id: uuid.UUID
    seller_name: str
    unit_price_paisa: int
    total_price_paisa: int
    image_url: Optional[str] = None
    created_at: Optional[datetime] = None
    # Added in Batch 11 for the cart page (all additive and optional for older clients).
    product_slug: Optional[str] = None
    seller_slug: Optional[str] = None
    seller_city: Optional[str] = None
    available_stock: Optional[int] = None  # current stock of the chosen variant
    bargain_applied: bool = False  # the unit price is an accepted offer
    list_price_paisa: Optional[int] = None  # price before an accepted offer


class CartResponse(BaseModel):
    """Complete cart summary representation."""

    items: List[CartItemResponse]
    total_items: int
    total_amount_paisa: int


# ---------------------------------------------------------------------------
# Guest cart (kept in the visitor's browser; the server only prices and checks it)
# ---------------------------------------------------------------------------

MAX_GUEST_CART_LINES = 50


class GuestCartLine(BaseModel):
    """One line of a guest cart as the browser stores it: ids and a quantity, never a price."""

    product_id: uuid.UUID
    variant_id: Optional[uuid.UUID] = None
    quantity: int = Field(default=1, ge=1, le=MAX_CART_QUANTITY)


class GuestCartRequest(BaseModel):
    items: List[GuestCartLine] = Field(default_factory=list, max_length=MAX_GUEST_CART_LINES)


class GuestCartItemResponse(BaseModel):
    """A guest cart line priced by the server from current product data."""

    product_id: uuid.UUID
    variant_id: uuid.UUID
    quantity: int
    product_title: str
    product_slug: str
    variant_title: Optional[str] = None
    seller_id: uuid.UUID
    seller_name: str
    seller_slug: Optional[str] = None
    seller_city: Optional[str] = None
    unit_price_paisa: int
    list_price_paisa: int
    total_price_paisa: int
    image_url: Optional[str] = None
    available_stock: int


class GuestCartIssue(BaseModel):
    """Why a line was dropped or changed: unavailable, choose_variant, out_of_stock or quantity_reduced."""

    product_id: uuid.UUID
    variant_id: Optional[uuid.UUID] = None
    reason: str
    detail: str


class GuestCartResponse(BaseModel):
    items: List[GuestCartItemResponse]
    total_items: int
    total_amount_paisa: int
    issues: List[GuestCartIssue] = Field(default_factory=list)


class CartMergeResponse(BaseModel):
    """The signed-in cart after the guest lines were added, and what had to change."""

    cart: CartResponse
    issues: List[GuestCartIssue] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Order Schemas
# ---------------------------------------------------------------------------


class CheckoutRequest(BaseModel):
    """Payload to checkout items in cart into seller orders.

    ``delivery`` needs a city, area and address inside each seller's delivery zones.
    ``pickup`` is allowed only from sellers who enabled pickup; no address is needed.
    """

    fulfilment_method: Literal["delivery", "pickup"] = "delivery"
    shipping_city: Optional[str] = Field(default=None, min_length=2, max_length=100)
    shipping_area: Optional[str] = Field(default=None, min_length=2, max_length=100)
    shipping_address: Optional[str] = Field(default=None, min_length=5)
    contact_phone: str = Field(..., min_length=5, max_length=20)

    @model_validator(mode="after")
    def _require_address_for_delivery(self) -> "CheckoutRequest":
        if self.fulfilment_method == "delivery" and not (
            self.shipping_city and self.shipping_area and self.shipping_address
        ):
            raise ValueError("shipping_city, shipping_area and shipping_address are required for delivery")
        return self


class OrderItemResponse(BaseModel):
    """Serialized line item of an order."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    product_id: uuid.UUID
    variant_id: Optional[uuid.UUID] = None
    product_title: Optional[str] = None
    variant_title: Optional[str] = None
    product_slug_snapshot: Optional[str] = None
    seller_name_snapshot: Optional[str] = None
    agreed_unit_price_paisa: Optional[int] = None
    unit_price_paisa: int
    quantity: int
    total_price_paisa: int


class OrderResponse(BaseModel):
    """Serialized order representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_number: str
    buyer_id: uuid.UUID
    seller_id: uuid.UUID
    status: str
    subtotal_paisa: int
    delivery_fee_paisa: int
    total_amount_paisa: int
    fulfilment_method: str = "delivery"
    shipping_city: Optional[str] = None
    shipping_area: Optional[str] = None
    shipping_address: Optional[str] = None
    contact_phone: str
    created_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    payment_method: Optional[str] = None
    payment_status: str = "pending"
    payment_collected_at: Optional[datetime] = None
    courier_code: Optional[str] = None
    tracking_number: Optional[str] = None
    tracking_status: Optional[str] = None
    tracking_updated_at: Optional[datetime] = None
    # True when the seller is shown a masked phone and no address (privacy, M-10).
    buyer_contact_hidden: bool = False
    items: List[OrderItemResponse] = []


class OrderStatusUpdateRequest(BaseModel):
    """Payload for updating order status."""

    status: Literal["processing", "shipped", "out_for_delivery", "ready_for_pickup", "delivered", "cancelled"]


class CodCollectionRequest(BaseModel):
    """Payload recording that the buyer paid cash on delivery."""

    amount_paisa: int = Field(..., le=MAX_PAISA, gt=0, description="Cash collected in paisa; must equal the order total")
    collected_at: Optional[datetime] = Field(default=None, description="When the cash was collected (defaults to now)")
    note: Optional[str] = Field(default=None, max_length=255)


class DeliveryOtpResponse(BaseModel):
    """The delivery code, shown to the buyer only. Share it with the seller at handover."""

    otp: str
    expires_at: datetime


class DeliveryOtpReissueRequest(BaseModel):
    reason: str = Field(..., min_length=10, max_length=1000, description="Why a new code is being allowed")


class DeliveryOtpAdminView(BaseModel):
    """Issuance record for support/audit. Never contains the code or its hash."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    issued_to_id: Optional[uuid.UUID] = None
    issue_reason: str
    created_at: datetime
    expires_at: datetime
    failed_attempts: int
    used_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    revoked_reason: Optional[str] = None
    reissue_authorized_by_id: Optional[uuid.UUID] = None
    reissue_authorized_at: Optional[datetime] = None
    reissue_reason: Optional[str] = None


class ConfirmDeliveryRequest(BaseModel):
    otp: str = Field(..., pattern=r"^\s*\d{6}\s*$", description="6-digit code the buyer shares at handover")


class DeliveryOverrideRequest(BaseModel):
    reason: str = Field(..., min_length=10, max_length=1000, description="Why delivery is confirmed without the buyer's code")
