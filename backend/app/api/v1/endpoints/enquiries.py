"""Product Enquiries and Buyer-Seller Communication API Endpoints."""

from __future__ import annotations

import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page, pagination, get_current_active_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.enquiry import (
    EnquiryMessageCreate,
    EnquiryMessageResponse,
    ProductEnquiryCreateRequest,
    ProductEnquiryResponse,
    SellerEnquiryConfirmRequest,
)
from app.core.config import settings
from app.services import assistant_service, rate_limit_service, enquiry_service, seller_service

router = APIRouter()


@router.post(
    "",
    response_model=ProductEnquiryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit product enquiry",
    description="Protected endpoint for authenticated buyers to send a question about a product. Phone numbers, "
    "e-mail addresses and links are replaced with '[contact removed]' to protect both parties.",
)
async def submit_enquiry(
    payload: ProductEnquiryCreateRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ProductEnquiryResponse:
    """Create a new enquiry thread regarding a specific product."""
    await rate_limit_service.hit(
        db, "enquiry_new", str(current_user.id), limit=settings.RATE_LIMIT_ENQUIRIES_PER_USER, window_seconds=86400
    )
    return await enquiry_service.create_enquiry(db, current_user, payload)


@router.get(
    "/buyer",
    response_model=List[ProductEnquiryResponse],
    summary="List buyer's enquiries",
    description="Protected endpoint returning all enquiries initiated by the current buyer.",
)
async def list_buyer_enquiries(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[ProductEnquiryResponse]:
    """Retrieve enquiries created by the authenticated buyer."""
    enquiries = await enquiry_service.list_buyer_enquiries(db, current_user.id, limit=page.limit, offset=page.offset)
    return list(enquiries)


@router.get(
    "/seller",
    response_model=List[ProductEnquiryResponse],
    summary="List seller's received enquiries",
    description="Protected endpoint returning all enquiries received for the authenticated seller's products.",
)
async def list_seller_enquiries(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[ProductEnquiryResponse]:
    """Retrieve enquiries directed to the authenticated seller storefront."""
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must have an onboarded seller storefront to view incoming enquiries.",
        )

    enquiries = await enquiry_service.list_seller_enquiries(db, seller.id, limit=page.limit, offset=page.offset)
    return list(enquiries)


@router.post(
    "/{enquiry_id}/reply",
    response_model=EnquiryMessageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Reply to an enquiry",
    description="Protected endpoint allowing either the buyer or the seller to append a message to the thread.",
)
async def reply_to_enquiry(
    enquiry_id: uuid.UUID,
    payload: EnquiryMessageCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> EnquiryMessageResponse:
    """Post a response message to an existing enquiry thread."""
    return await enquiry_service.reply_to_enquiry(
        db, current_user, enquiry_id, payload.message_body
    )


@router.get("/{enquiry_id}", response_model=ProductEnquiryResponse, summary="Enquiry thread (participants)")
async def get_enquiry(
    enquiry_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ProductEnquiryResponse:
    enquiry = await enquiry_service.get_enquiry_by_id(db, enquiry_id)
    is_seller = enquiry.seller is not None and enquiry.seller.user_id == current_user.id
    if enquiry.buyer_id != current_user.id and not is_seller:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Enquiry {enquiry_id} not found.")
    return enquiry


@router.post(
    "/{enquiry_id}/confirm",
    response_model=ProductEnquiryResponse,
    summary="Seller confirms product availability or answers an assistant request",
    description="Protected endpoint for the owning seller to confirm availability, record timestamp/source, and notify the buyer.",
)
async def confirm_enquiry(
    enquiry_id: uuid.UUID,
    payload: SellerEnquiryConfirmRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ProductEnquiryResponse:
    return await assistant_service.seller_confirm_enquiry(db, current_user, enquiry_id, payload)


@router.post(
    "/{enquiry_id}/read",
    summary="Mark enquiry messages as read",
    description="Protected endpoint for the buyer or owning seller to mark incoming messages in an enquiry as read.",
)
async def mark_enquiry_read(
    enquiry_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    updated = await enquiry_service.mark_enquiry_messages_read(db, current_user, enquiry_id)
    return {"enquiry_id": str(enquiry_id), "marked_read": updated}
