"""Pydantic schemas for Payment Gateway Integration & Verification."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class PaymentInitiateRequest(BaseModel):
    """Schema for initiating an order payment."""

    order_id: uuid.UUID
    payment_gateway: str = Field(..., description="Payment gateway: 'card', 'jazzcash', 'easypaisa', or 'cod'")


class PaymentVerifyRequest(BaseModel):
    """Schema for webhook or client verification of payment transaction."""

    order_id: uuid.UUID
    payment_gateway: str
    gateway_transaction_id: str
    signature: Optional[str] = None
    status: str = Field(default="completed", description="Gateway status: 'completed' or 'failed'")


class PaymentTransactionResponse(BaseModel):
    """Schema representing payment transaction details."""

    id: uuid.UUID
    order_id: uuid.UUID
    user_id: uuid.UUID
    payment_gateway: str
    gateway_transaction_id: Optional[str] = None
    amount_paisa: int
    status: str
    payment_metadata: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)
