"""Customer Order Dispute and Mediation REST API Endpoints."""

from __future__ import annotations

import uuid
from typing import List

from fastapi import APIRouter, Depends, status, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page, pagination, get_current_active_user, require_roles
from app.core.database import get_db
from app.models.user import User
from app.schemas.dispute import (
    DisputeCreateRequest,
    DisputeMessageCreate,
    DisputeMessageResponse,
    DisputeResolveRequest,
    OrderDisputeResponse,
)
from app.services import dispute_service

router = APIRouter()


@router.post(
    "",
    response_model=OrderDisputeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="File an order dispute",
    description="Protected endpoint for authenticated buyers to open a dispute case on a paid/delivered order.",
)
async def create_dispute(
    payload: DisputeCreateRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> OrderDisputeResponse:
    """File a new dispute for an eligible order."""
    dispute = await dispute_service.create_dispute(db, current_user, payload)
    return dispute


@router.get(
    "/me",
    response_model=List[OrderDisputeResponse],
    summary="List current user's disputes",
    description="Protected endpoint returning all dispute cases where the user is either the buyer or the seller.",
)
async def list_my_disputes(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[OrderDisputeResponse]:
    """Retrieve dispute cases involving the current user."""
    disputes = await dispute_service.list_user_disputes(db, current_user, limit=page.limit, offset=page.offset)
    return list(disputes)


@router.post(
    "/{id}/messages",
    response_model=DisputeMessageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Append message to dispute thread",
    description="Protected endpoint for participants (buyer, seller, or admin) to exchange messages in an active dispute.",
)
async def add_dispute_message(
    id: uuid.UUID,
    payload: DisputeMessageCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> DisputeMessageResponse:
    """Send a message within a dispute case."""
    message = await dispute_service.add_dispute_message(db, id, current_user, payload)
    return message


@router.get(
    "/admin/all",
    response_model=List[OrderDisputeResponse],
    summary="List all dispute cases (Admin Only) — deprecated alias",
    description="Deprecated alias of GET /admin/disputes (audit L-4).",
    deprecated=True,
)
async def list_admin_disputes_alias(
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[OrderDisputeResponse]:
    """Admin-only: Retrieve all platform disputes."""
    disputes = await dispute_service.list_admin_disputes(db, limit=page.limit, offset=page.offset)
    return list(disputes)


@router.post(
    "/admin/{id}/resolve",
    response_model=OrderDisputeResponse,
    status_code=status.HTTP_200_OK,
    summary="Resolve dispute case (Admin Only) — deprecated alias",
    description="Deprecated alias of POST /admin/disputes/{id}/resolve (audit L-4). Same checks and audit trail.",
    deprecated=True,
)
async def resolve_dispute_alias(
    id: uuid.UUID,
    payload: DisputeResolveRequest,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> OrderDisputeResponse:
    """Admin-only: Execute formal dispute resolution."""
    from app.api.v1.endpoints import admin as admin_endpoints

    return await admin_endpoints.resolve_dispute(id, payload, request, current_user, db)


@router.get("/{id}", response_model=OrderDisputeResponse, summary="Dispute details (buyer, seller or admin)")
async def get_dispute(
    id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> OrderDisputeResponse:
    return await dispute_service.get_dispute_for_user(db, id, current_user)
