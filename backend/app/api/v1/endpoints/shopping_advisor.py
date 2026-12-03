"""Personal Shopping Advisor (AI Assistant B) API Endpoints."""

from __future__ import annotations

import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page, get_current_active_user, pagination
from app.core.database import get_db
from app.models.user import User
from app.schemas.shopping_advisor import (
    AdvisorCartDraftRequest,
    AdvisorCartDraftResponse,
    AdvisorGuestTurnRequest,
    AdvisorMessageRequest,
    AdvisorSessionCreateRequest,
    AdvisorSessionResponse,
    AdvisorTurnResponse,
)
from app.services import rate_limit_service, shopping_advisor_service

router = APIRouter()


class AdvisorSessionWithTurnResponse(BaseModel):
    session: AdvisorSessionResponse
    initial_turn: Optional[AdvisorTurnResponse] = None


@router.post(
    "/guest/turn",
    response_model=AdvisorTurnResponse,
    summary="Ask the Shopping Advisor without an account (nothing is stored)",
)
async def guest_advisor_turn(
    payload: AdvisorGuestTurnRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AdvisorTurnResponse:
    """Public, catalogue-only recommendations. Rate-limited per client address because each turn runs a
    catalogue search (and an LLM call when one is configured). Saving sessions and cart drafts need an account."""
    await rate_limit_service.hit(
        db, "advisor_guest", rate_limit_service.client_ip(request), limit=30, window_seconds=600, hashed=True
    )
    return await shopping_advisor_service.guest_turn(db, payload)


@router.post(
    "/sessions",
    response_model=AdvisorSessionWithTurnResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start a Personal Shopping Advisor session",
)
async def create_advisor_session(
    payload: AdvisorSessionCreateRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> AdvisorSessionWithTurnResponse:
    session, turn = await shopping_advisor_service.create_session(db, current_user, payload)
    return AdvisorSessionWithTurnResponse(
        session=AdvisorSessionResponse.model_validate(session),
        initial_turn=turn,
    )


@router.get(
    "/sessions",
    response_model=List[AdvisorSessionResponse],
    summary="List my Personal Shopping Advisor sessions",
)
async def list_advisor_sessions(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[AdvisorSessionResponse]:
    sessions = await shopping_advisor_service.list_sessions(
        db, current_user, limit=page.limit, offset=page.offset
    )
    return [AdvisorSessionResponse.model_validate(s) for s in sessions]


@router.get(
    "/sessions/{session_id}",
    response_model=AdvisorSessionResponse,
    summary="Get a Personal Shopping Advisor session and history",
)
async def get_advisor_session(
    session_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> AdvisorSessionResponse:
    session = await shopping_advisor_service.get_session(db, current_user, session_id)
    return AdvisorSessionResponse.model_validate(session)


@router.post(
    "/sessions/{session_id}/messages",
    response_model=AdvisorTurnResponse,
    summary="Send a message to the Personal Shopping Advisor",
)
async def send_advisor_message(
    session_id: uuid.UUID,
    payload: AdvisorMessageRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> AdvisorTurnResponse:
    return await shopping_advisor_service.send_message(db, current_user, session_id, payload)


@router.post(
    "/sessions/{session_id}/cart-draft",
    response_model=AdvisorCartDraftResponse,
    summary="Preview or confirm adding advisor recommendations to cart",
)
async def create_advisor_cart_draft(
    session_id: uuid.UUID,
    payload: AdvisorCartDraftRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> AdvisorCartDraftResponse:
    return await shopping_advisor_service.create_cart_draft(db, current_user, session_id, payload)
