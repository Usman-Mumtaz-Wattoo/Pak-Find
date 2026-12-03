"""Seller Settlements and Platform Commission REST API Endpoints."""

from __future__ import annotations

import uuid
from typing import List

from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page, pagination, get_current_active_user, require_roles
from app.core.database import get_db
from app.models.user import User
from app.core.config import settings
from app.schemas.settlement import (
    CommissionAttachmentInfo,
    CommissionCreditEntry,
    CommissionLedger,
    CommissionPaymentCreate,
    CommissionPaymentResponse,
    CommissionStatement,
    PlatformCommissionResponse,
    SellerBalanceSummary,
    SellerSettlementResponse,
)
from app.services import commission_service, seller_service, settlement_service, storage_service

router = APIRouter()


@router.get(
    "/me",
    response_model=SellerBalanceSummary,
    summary="Get current seller balance summary",
    description="Protected endpoint for authenticated sellers to retrieve their pending, settled, and total earnings balance.",
)
async def get_seller_balance(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> SellerBalanceSummary:
    """Retrieve financial summary and payout eligibility for logged-in seller."""
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Seller profile not found for this user.",
        )
    return await settlement_service.get_seller_balance_summary(db, seller.id)


@router.get(
    "/admin/pending",
    response_model=List[PlatformCommissionResponse],
    summary="List pending settlement commissions (Admin Only)",
    description="Admin endpoint to review escrow commissions pending payout settlement.",
)
async def list_pending_settlements_alias(
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[PlatformCommissionResponse]:
    """Admin-only: Retrieve all commissions awaiting settlement."""
    commissions = await settlement_service.list_pending_settlements(db, limit=page.limit, offset=page.offset)
    return list(commissions)


@router.post(
    "/admin/process/{seller_id}",
    response_model=SellerSettlementResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create seller payout batch (Admin Only) — deprecated alias",
    description="Deprecated alias of POST /admin/settlements/process/{seller_id} (audit L-4). Creates a "
    "'pending_transfer' batch only; no money is moved by PakFind.",
    deprecated=True,
)
async def process_seller_payout_alias(
    seller_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> SellerSettlementResponse:
    """Admin-only: Execute payout batch for eligible seller funds."""
    from app.api.v1.endpoints import admin as admin_endpoints

    return await admin_endpoints.process_seller_payout(seller_id, request, current_user, db)


# ---------------------------------------------------------------------------
# COD commission receivables (decision D-1) — seller views
# ---------------------------------------------------------------------------
async def _my_seller_id(db: AsyncSession, user: User) -> uuid.UUID:
    seller = await seller_service.get_seller_by_user_id(db, user.id)
    if not seller:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Seller profile not found for this user.")
    return seller.id


@router.get("/commission/ledger", response_model=CommissionLedger, summary="My COD commission ledger")
async def my_commission_ledger(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> CommissionLedger:
    """Commissions owed to PakFind on COD orders, verified payments and the running balance."""
    return await commission_service.get_ledger(db, await _my_seller_id(db, current_user))


@router.get("/commission/statement", response_model=CommissionStatement, summary="My commission statement for a period")
async def my_commission_statement(
    period_start: datetime = Query(..., description="Start of the period (inclusive), e.g. Monday 00:00"),
    period_end: datetime = Query(..., description="End of the period (exclusive)"),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> CommissionStatement:
    return await commission_service.get_statement(db, await _my_seller_id(db, current_user), period_start, period_end)


@router.post(
    "/commission/payments",
    response_model=CommissionPaymentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a commission payment made to PakFind",
    description="Records the payment reference for admin verification. It does NOT mark anything as paid.",
)
async def record_my_commission_payment(
    payload: CommissionPaymentCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> CommissionPaymentResponse:
    seller_id = await _my_seller_id(db, current_user)
    return await commission_service.record_payment(db, current_user, seller_id, payload, role="seller")


@router.get("/commission/payments", response_model=List[CommissionPaymentResponse], summary="My commission payments")
async def my_commission_payments(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> List[CommissionPaymentResponse]:
    return await commission_service.list_payments(db, seller_id=await _my_seller_id(db, current_user))


@router.post(
    "/commission/payments/{payment_id}/attachments",
    response_model=CommissionAttachmentInfo,
    status_code=status.HTTP_201_CREATED,
    summary="Attach a receipt/screenshot to my commission payment",
    description="Optional evidence. JPEG, PNG or PDF (checked by file content), at most 5 MB, up to 3 per payment, "
    "only while the payment awaits review. Stored privately: there is no public URL, and only PakFind admins can "
    "download it.",
)
async def attach_my_commission_evidence(
    payment_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> CommissionAttachmentInfo:
    seller_id = await _my_seller_id(db, current_user)
    data = await storage_service.read_upload_limited(file, settings.MAX_EVIDENCE_FILE_BYTES)
    return await commission_service.add_attachment(
        db, current_user, payment_id, file_bytes=data, filename=file.filename or "receipt",
        declared_type=file.content_type or "", seller_id=seller_id,
    )


@router.get("/commission/credits", response_model=List[CommissionCreditEntry], summary="My commission credits")
async def my_commission_credits(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> List[CommissionCreditEntry]:
    """Credits added after refunds (D-Refund) and how much of each is still available."""
    return await commission_service.list_credits(db, await _my_seller_id(db, current_user))
