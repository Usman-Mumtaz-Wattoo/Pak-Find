"""Pydantic schemas for Personal Shopping Advisor (AI Assistant B)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.limits import MAX_PAISA


class AdvisorSessionCreateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    initial_message: Optional[str] = Field(default=None, min_length=2, max_length=1500)
    budget_min_paisa: Optional[int] = Field(default=None, ge=0, le=MAX_PAISA)
    budget_max_paisa: Optional[int] = Field(default=None, ge=0, le=MAX_PAISA)
    preferred_city: Optional[str] = Field(default=None, max_length=100)


class AdvisorMessageRequest(BaseModel):
    message: str = Field(..., min_length=2, max_length=1500)
    budget_min_paisa: Optional[int] = Field(default=None, ge=0, le=MAX_PAISA)
    budget_max_paisa: Optional[int] = Field(default=None, ge=0, le=MAX_PAISA)
    preferred_city: Optional[str] = Field(default=None, max_length=100)


class AdvisorGuestTurnRequest(BaseModel):
    """A turn for a visitor without an account. Nothing is stored; ``preferences`` echoes the
    ``extracted_preferences`` of the previous turn so a conversation can continue."""

    message: str = Field(..., min_length=2, max_length=1500)
    budget_min_paisa: Optional[int] = Field(default=None, ge=0, le=MAX_PAISA)
    budget_max_paisa: Optional[int] = Field(default=None, ge=0, le=MAX_PAISA)
    preferred_city: Optional[str] = Field(default=None, max_length=100)
    preferences: Optional[dict[str, Any]] = Field(default=None, max_length=12)


class AdvisorRecommendationItem(BaseModel):
    product_id: uuid.UUID
    title: str
    slug: str
    price_paisa: Optional[int] = None
    seller_name: str
    seller_city: str
    in_stock: bool
    availability_status: str
    listing_type: str
    reason: str
    primary_image_url: Optional[str] = None
    external_url: Optional[str] = None


class AdvisorMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    recommended_product_ids: Optional[List[str]] = None
    created_at: datetime


class AdvisorTurnResponse(BaseModel):
    session_id: Optional[uuid.UUID] = None  # None for guest turns (not stored)
    reply: str
    provider_name: str
    ai_capability_status: str
    extracted_preferences: dict[str, Any] = Field(default_factory=dict)
    recommendations: List[AdvisorRecommendationItem] = Field(default_factory=list)
    follow_up_questions: List[str] = Field(default_factory=list)


class AdvisorSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    status: str
    budget_min_paisa: Optional[int] = None
    budget_max_paisa: Optional[int] = None
    preferred_city: Optional[str] = None
    extracted_preferences: Optional[dict[str, Any]] = None
    messages: List[AdvisorMessageResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class AdvisorCartDraftItem(BaseModel):
    product_id: uuid.UUID
    variant_id: Optional[uuid.UUID] = None
    quantity: int = Field(default=1, ge=1, le=20)


class AdvisorCartDraftRequest(BaseModel):
    items: List[AdvisorCartDraftItem] = Field(..., min_length=1, max_length=20)
    buyer_confirmed: bool = Field(
        default=False,
        description="Must be true to actually add items to the buyer's shopping cart.",
    )


class AdvisorCartDraftLine(BaseModel):
    product_id: uuid.UUID
    variant_id: Optional[uuid.UUID] = None
    title: str
    unit_price_paisa: int
    quantity: int
    line_total_paisa: int
    in_stock: bool
    added_to_cart: bool


class AdvisorCartDraftResponse(BaseModel):
    session_id: uuid.UUID
    buyer_confirmed: bool
    lines: List[AdvisorCartDraftLine]
    estimated_subtotal_paisa: int
    message: str
