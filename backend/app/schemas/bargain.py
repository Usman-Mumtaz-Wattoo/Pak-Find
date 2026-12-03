"""Pydantic schemas and DTOs for Smart Bargaining Engine."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.limits import MAX_PAISA


class BargainOfferCreate(BaseModel):
    """Payload for submitting an offer or counter-offer."""

    offered_price_paisa: int = Field(..., le=MAX_PAISA, ge=1, description="Offered price in Paisa (100 Paisa = 1 PKR)")
    note: Optional[str] = Field(None, max_length=255)


class BargainOfferResponse(BaseModel):
    """Serialized offer entry."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    session_id: uuid.UUID
    sender_id: uuid.UUID
    offered_price_paisa: int
    note: Optional[str] = None
    created_at: Optional[datetime] = None


class BargainSessionCreateRequest(BaseModel):
    """Payload to initiate a new bargaining session."""

    product_id: uuid.UUID
    variant_id: Optional[uuid.UUID] = None
    quantity: int = Field(default=1, ge=1, le=20, description="Requested quantity (validated against stock)")
    offered_price_paisa: int = Field(..., le=MAX_PAISA, ge=1, description="Initial offer in Paisa")
    note: Optional[str] = Field(None, max_length=255)


class BargainSessionResponse(BaseModel):
    """Serialized bargaining session with offer history."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    variant_id: Optional[uuid.UUID] = None
    buyer_id: uuid.UUID
    seller_id: uuid.UUID
    status: str
    original_price_paisa: int
    final_agreed_price_paisa: Optional[int] = None
    expires_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    offers: List[BargainOfferResponse] = []


class BargainRespondRequest(BaseModel):
    """Payload for responding to an active bargain session."""

    action: Literal["accept", "counter", "reject", "cancel"]
    counter_price_paisa: Optional[int] = Field(None, le=MAX_PAISA, ge=1)
    note: Optional[str] = Field(None, max_length=255)
