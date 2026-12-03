"""Smart Bargaining REST API Endpoints."""

from __future__ import annotations

import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page, pagination, get_current_active_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.bargain import (
    BargainRespondRequest,
    BargainSessionCreateRequest,
    BargainSessionResponse,
)
from app.core.config import settings
from app.services import bargain_assistant_service, bargain_service, rate_limit_service, seller_service
from app.services.bargain_assistant_service import BargainAdviseRequest, BargainAdviseResponse

router = APIRouter()


@router.post(
    "/assistant/advise",
    response_model=BargainAdviseResponse,
    summary="AI Bargaining Assistant (buyer or seller guidance)",
    description=(
        "Evaluates listed price vs real PakFind category comparables, suggests an offer or counteroffer, "
        "and drafts polite messages. Never invents prices or autonomously submits/accepts offers."
    ),
)
async def advise_bargain(
    payload: BargainAdviseRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> BargainAdviseResponse:
    return await bargain_assistant_service.advise_bargain(db, current_user, payload)


@router.post(
    "",
    response_model=BargainSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit bargain offer",
    description="Protected endpoint for authenticated buyers to initiate a price bargaining session on a product or variant.",
)
async def submit_bargain_offer(
    payload: BargainSessionCreateRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> BargainSessionResponse:
    """Submit initial offer to start a bargaining session."""
    # Limits probing for a seller's private minimum price by repeated offers.
    await rate_limit_service.hit(
        db, "bargain_new", str(current_user.id), limit=settings.RATE_LIMIT_BARGAINS_PER_USER, window_seconds=86400
    )
    return await bargain_service.create_bargain_session(db, current_user, payload)


@router.get(
    "/buyer",
    response_model=List[BargainSessionResponse],
    summary="List buyer's bargain sessions",
    description="Protected endpoint listing all bargaining sessions initiated by the current buyer.",
)
async def list_buyer_bargains(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[BargainSessionResponse]:
    """Retrieve buyer's active and historical bargaining sessions."""
    sessions = await bargain_service.list_buyer_bargains(db, current_user.id, limit=page.limit, offset=page.offset)
    return list(sessions)


@router.get(
    "/seller",
    response_model=List[BargainSessionResponse],
    summary="List seller's received bargain requests",
    description="Protected endpoint for authenticated sellers to view bargaining requests received for their storefront.",
)
async def list_seller_bargains(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[BargainSessionResponse]:
    """Retrieve bargaining requests directed to seller storefront."""
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must have an onboarded seller storefront to view bargain requests.",
        )

    sessions = await bargain_service.list_seller_bargains(db, seller.id, limit=page.limit, offset=page.offset)
    return list(sessions)


@router.post(
    "/{session_id}/respond",
    response_model=BargainSessionResponse,
    summary="Respond to bargain session",
    description="Protected endpoint allowing store owner or buyer to accept, counter, or reject an active offer.",
)
async def respond_to_bargain(
    session_id: uuid.UUID,
    payload: BargainRespondRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> BargainSessionResponse:
    """Accept, counter-offer, reject, or cancel a bargaining session."""
    return await bargain_service.respond_to_bargain(db, current_user, session_id, payload)


@router.post(
    "/{session_id}/cancel",
    response_model=BargainSessionResponse,
    summary="Cancel my pending bargain offer (buyer)",
    description="Protected endpoint allowing the initiating buyer to cancel an open bargaining session.",
)
async def cancel_bargain(
    session_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> BargainSessionResponse:
    """Buyer-initiated cancellation of an open bargain session."""
    return await bargain_service.respond_to_bargain(
        db,
        current_user,
        session_id,
        BargainRespondRequest(action="cancel"),
    )


@router.get("/{session_id}", response_model=BargainSessionResponse, summary="Bargaining session details (participants)")
async def get_bargain(
    session_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> BargainSessionResponse:
    session = await bargain_service.get_bargain_session_by_id(db, session_id)
    is_seller = session.seller is not None and session.seller.user_id == current_user.id
    if session.buyer_id != current_user.id and not is_seller:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Bargain session {session_id} not found.")
    return session
