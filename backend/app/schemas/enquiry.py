"""Pydantic schemas and DTOs for buyer product enquiries and message threads."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


class EnquiryMessageCreate(BaseModel):
    """Payload for appending a message to an enquiry thread."""

    message_body: str = Field(..., min_length=1, max_length=2000)


class EnquiryMessageResponse(BaseModel):
    """Serialized enquiry message response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    enquiry_id: uuid.UUID
    sender_id: uuid.UUID
    message_body: str
    is_read: bool
    created_at: Optional[datetime] = None


class ProductEnquiryCreateRequest(BaseModel):
    """Payload for submitting a new product enquiry."""

    product_id: uuid.UUID
    subject: str = Field(..., min_length=3, max_length=200)
    initial_message: str = Field(..., min_length=1, max_length=2000)


class ProductEnquiryResponse(BaseModel):
    """Serialized enquiry thread response with nested messages."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    buyer_id: uuid.UUID
    seller_id: uuid.UUID
    subject: str
    status: str
    enquiry_type: str = "general"
    question_topic: Optional[str] = None
    requested_attribute: Optional[str] = None
    confirmed_available: Optional[bool] = None
    confirmed_at: Optional[datetime] = None
    confirmation_source: Optional[str] = None
    created_at: Optional[datetime] = None
    messages: List[EnquiryMessageResponse] = []

    @model_validator(mode="before")
    @classmethod
    def _skip_unloaded_deferred_columns(cls, data: Any) -> Any:
        """Avoid async lazy-load MissingGreenlet on deferred b3c4d5e6f7a8 columns."""
        if isinstance(data, dict):
            return data
        try:
            from sqlalchemy import inspect as sa_inspect

            state = sa_inspect(data, raiseerr=False)
            if state is None:
                return data
            unloaded = state.unloaded
            deferred_cols = {
                "enquiry_type": "general",
                "question_topic": None,
                "requested_attribute": None,
                "confirmed_available": None,
                "confirmed_at": None,
                "confirmation_source": None,
            }
            if not any(col in unloaded for col in deferred_cols):
                return data
            out = {
                "id": data.id,
                "product_id": data.product_id,
                "buyer_id": data.buyer_id,
                "seller_id": data.seller_id,
                "subject": data.subject,
                "status": data.status,
                "created_at": data.created_at,
                "messages": [] if "messages" in unloaded else data.messages,
            }
            for col, default in deferred_cols.items():
                out[col] = default if col in unloaded else getattr(data, col)
            return out
        except Exception:
            return data


class SellerEnquiryConfirmRequest(BaseModel):
    """Seller confirmation response to an enquiry or availability check."""

    confirmed_available: Optional[bool] = None
    message_body: str = Field(..., min_length=1, max_length=2000)


class ProductAvailabilityConfirmRequest(BaseModel):
    """Direct seller confirmation of a product's current stock availability."""

    in_stock: bool
    note: Optional[str] = Field(default=None, max_length=300)
