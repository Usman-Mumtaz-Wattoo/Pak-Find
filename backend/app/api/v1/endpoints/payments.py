"""Payment Gateway Integration and Verification REST API Endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.payment import (
    PaymentInitiateRequest,
    PaymentTransactionResponse,
    PaymentVerifyRequest,
)
from app.services import payment_service

router = APIRouter()


@router.post(
    "/initiate",
    response_model=PaymentTransactionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Initiate payment transaction",
    description="Protected endpoint for buyers to initiate an authorized transaction via Card, JazzCash, EasyPaisa, or Cash on Delivery (COD).",
)
async def initiate_payment(
    payload: PaymentInitiateRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> PaymentTransactionResponse:
    """Initiate payment for an existing order in pending_payment state."""
    return await payment_service.initiate_payment(db, current_user, payload)


@router.post(
    "/verify",
    response_model=PaymentTransactionResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify payment callback / webhook",
    description="Provider webhook endpoint. No online payment provider is integrated yet, so every callback is refused with 501 rather than trusted without a signature.",
)
async def verify_payment(
    payload: PaymentVerifyRequest,
    db: AsyncSession = Depends(get_db),
) -> PaymentTransactionResponse:
    """Process incoming payment webhook callback."""
    return await payment_service.verify_and_process_payment(db, payload)
