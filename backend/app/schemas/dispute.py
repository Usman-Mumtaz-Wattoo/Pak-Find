"""Pydantic schemas for Order Dispute & Mediation Engine."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.schemas.limits import MAX_PAISA


class DisputeCreateRequest(BaseModel):
    """Schema for a buyer opening an order dispute."""

    order_id: uuid.UUID
    reason: str = Field(..., description="Reason: 'item_not_received', 'damaged_item', 'wrong_item', or 'not_as_described'")
    description: str = Field(..., min_length=10, description="Detailed explanation of the issue")


class DisputeMessageCreate(BaseModel):
    """Schema for appending a message to a dispute thread."""

    message_body: str = Field(..., min_length=1, description="Message content")


class DisputeResolveRequest(BaseModel):
    """Schema for an admin resolving an order dispute."""

    resolution_action: str = Field(..., description="Action: 'refund_buyer', 'partial_refund' or 'payout_seller'")
    resolution_notes: str = Field(..., min_length=5, max_length=2000, description="Administrative rationale for the resolution")
    refund_amount_paisa: Optional[int] = Field(
        default=None, le=MAX_PAISA, gt=0, description="Required for partial_refund only: amount owed back to the buyer"
    )

    @model_validator(mode="after")
    def _amount_only_for_partial(self) -> "DisputeResolveRequest":
        if self.resolution_action == "partial_refund" and self.refund_amount_paisa is None:
            raise ValueError("refund_amount_paisa is required for partial_refund")
        if self.resolution_action != "partial_refund" and self.refund_amount_paisa is not None:
            raise ValueError("refund_amount_paisa is only allowed for partial_refund")
        return self


class DisputeMessageResponse(BaseModel):
    """Schema representing a single message within a dispute discussion."""

    id: uuid.UUID
    dispute_id: uuid.UUID
    sender_id: uuid.UUID
    message_body: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class OrderDisputeResponse(BaseModel):
    """Schema representing an order dispute with message history."""

    id: uuid.UUID
    order_id: uuid.UUID
    buyer_id: uuid.UUID
    seller_id: uuid.UUID
    reason: str
    description: str
    status: str
    resolution_notes: Optional[str] = None
    resolved_by_id: Optional[uuid.UUID] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    messages: List[DisputeMessageResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)
