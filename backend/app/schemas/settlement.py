"""Pydantic schemas for Platform Commission & Seller Settlements."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field
from app.schemas.limits import MAX_PAISA


class PlatformCommissionResponse(BaseModel):
    """Schema representing commission breakdown for an order."""

    id: uuid.UUID
    order_id: uuid.UUID
    seller_id: uuid.UUID
    gross_amount_paisa: int
    commission_rate: str
    commission_amount_paisa: int
    net_seller_amount_paisa: int
    status: str
    settlement_id: Optional[uuid.UUID] = None
    commission_payment_id: Optional[uuid.UUID] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class SellerSettlementResponse(BaseModel):
    """Schema representing processed payout batch to a seller."""

    id: uuid.UUID
    seller_id: uuid.UUID
    settlement_number: str
    total_payout_paisa: int
    status: str
    payout_channel: str
    processed_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class SellerBalanceSummary(BaseModel):
    """Financial balance summary for a seller."""

    seller_id: uuid.UUID
    pending_balance_paisa: int
    settled_balance_paisa: int
    total_earned_paisa: int
    total_commission_paid_paisa: int
    eligible_for_payout_paisa: int


# ---------------------------------------------------------------------------
# COD commission receivables (decision D-1)
# ---------------------------------------------------------------------------
PAYMENT_METHODS = Literal["bank_transfer", "mobile_wallet", "cash_deposit", "other"]


class CommissionPaymentCreate(BaseModel):
    """Record a commission payment made to PakFind outside the platform."""

    commission_ids: List[uuid.UUID] = Field(..., min_length=1, description="Receivable commissions this payment covers")
    amount_paisa: int = Field(
        ..., le=MAX_PAISA, ge=0, description="Cash paid. amount_paisa + apply_credit_paisa must equal the listed commissions' total"
    )
    apply_credit_paisa: int = Field(
        default=0, le=MAX_PAISA, ge=0, description="Available commission credit (e.g. from refunds) to use against these commissions"
    )
    payment_method: PAYMENT_METHODS
    # D-Commission Evidence: a transaction reference is always required.
    reference: str = Field(..., min_length=3, max_length=120, description="Bank/wallet transaction ID or receipt number")
    paid_on: datetime
    evidence_note: Optional[str] = Field(default=None, max_length=1000)


class AdminCommissionPaymentCreate(CommissionPaymentCreate):
    seller_id: uuid.UUID


class CommissionPaymentReview(BaseModel):
    decision: Literal["verified", "rejected"]
    note: str = Field(..., min_length=5, max_length=1000, description="What evidence was checked, or why it was rejected")


class CommissionPaymentResponse(BaseModel):
    id: uuid.UUID
    seller_id: uuid.UUID
    amount_paisa: int
    payment_method: str
    reference: str
    paid_on: datetime
    evidence_note: Optional[str] = None
    status: str
    submitted_by_role: str
    reviewed_by_id: Optional[uuid.UUID] = None
    reviewed_at: Optional[datetime] = None
    review_note: Optional[str] = None
    created_at: Optional[datetime] = None
    commission_ids: List[uuid.UUID] = Field(default_factory=list)
    credit_applied_paisa: int = 0
    attachments: List["CommissionAttachmentInfo"] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class CommissionAttachmentInfo(BaseModel):
    """Attachment metadata only; the file itself is downloadable by admins only."""

    id: uuid.UUID
    original_filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class CommissionCreditEntry(BaseModel):
    id: uuid.UUID
    commission_id: uuid.UUID
    refund_id: Optional[uuid.UUID] = None
    kind: str
    amount_paisa: int
    available_paisa: int
    reason: str
    created_at: datetime


class RefundPaymentRecord(BaseModel):
    method: PAYMENT_METHODS
    reference: str = Field(..., min_length=3, max_length=120)
    paid_on: datetime


class RefundResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    dispute_id: Optional[uuid.UUID] = None
    kind: str
    amount_paisa: int
    status: str
    reason: str
    approved_by_id: Optional[uuid.UUID] = None
    paid_method: Optional[str] = None
    paid_reference: Optional[str] = None
    paid_on: Optional[datetime] = None
    paid_recorded_at: Optional[datetime] = None
    created_at: Optional[datetime] = None


class CommissionLine(BaseModel):
    commission_id: uuid.UUID
    order_id: uuid.UUID
    order_number: str
    accrued_at: datetime
    gross_amount_paisa: int
    commission_amount_paisa: int
    status: str
    commission_payment_id: Optional[uuid.UUID] = None


class LedgerEntry(BaseModel):
    date: datetime
    kind: Literal["commission_accrued", "payment_verified", "commission_credit"]
    reference: str
    debit_paisa: int = 0
    credit_paisa: int = 0
    balance_paisa: int


class CommissionLedger(BaseModel):
    seller_id: uuid.UUID
    outstanding_paisa: int
    awaiting_verification_paisa: int
    on_hold_paisa: int
    available_credit_paisa: int = 0
    entries: List[LedgerEntry]


class CommissionStatement(BaseModel):
    seller_id: uuid.UUID
    period_start: datetime
    period_end: datetime
    accrued_in_period_paisa: int
    verified_payments_in_period_paisa: int
    credits_in_period_paisa: int = 0
    outstanding_at_period_end_paisa: int
    outstanding_lines: List[CommissionLine]
    accrued_lines: List[CommissionLine]
    generated_at: datetime


CommissionPaymentResponse.model_rebuild()
