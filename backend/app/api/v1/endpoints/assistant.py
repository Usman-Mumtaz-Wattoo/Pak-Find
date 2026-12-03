"""Buyer-Seller Communication Assistant API Endpoints (Milestone E)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.config import settings
from app.core.database import get_db
from app.models.user import User
from app.services import assistant_service, rate_limit_service
from app.services.assistant_service import AssistantAskRequest, AssistantAskResponse

router = APIRouter()


@router.post(
    "/ask",
    response_model=AssistantAskResponse,
    status_code=status.HTTP_200_OK,
    summary="Ask the Buyer-Seller Communication Assistant about a product",
    description=(
        "Checks verified listing and availability data first. When information is missing or "
        "outdated, initiates a seller confirmation enquiry and notifies the seller."
    ),
)
async def ask_assistant(
    payload: AssistantAskRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> AssistantAskResponse:
    await rate_limit_service.hit(
        db,
        "enquiry_new",
        str(current_user.id),
        limit=settings.RATE_LIMIT_ENQUIRIES_PER_USER,
        window_seconds=86400,
    )
    return await assistant_service.ask_product_assistant(db, current_user, payload)
