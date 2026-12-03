"""In-App and Real-Time Notifications REST API Endpoints."""

from __future__ import annotations

import uuid
from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.notification import (
    NotificationResponse,
    NotificationUnreadCountResponse,
)
from app.services import notification_service

router = APIRouter()


@router.get(
    "",
    response_model=List[NotificationResponse],
    summary="List current user notifications",
    description="Protected endpoint returning chronological notifications for the authenticated user.",
)
async def list_notifications(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> List[NotificationResponse]:
    """Retrieve notifications for the current user."""
    notifications = await notification_service.get_user_notifications(
        db, current_user.id, limit=limit, offset=offset
    )
    return list(notifications)


@router.get(
    "/unread-count",
    response_model=NotificationUnreadCountResponse,
    summary="Get unread notifications count",
    description="Protected endpoint returning the number of unread alerts for notification badge display.",
)
async def get_unread_count(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationUnreadCountResponse:
    """Get count of unread notifications."""
    count = await notification_service.get_unread_count(db, current_user.id)
    return NotificationUnreadCountResponse(unread_count=count)


@router.patch(
    "/{id}/read",
    response_model=NotificationResponse,
    summary="Mark notification as read",
    description="Protected endpoint to acknowledge and mark an individual notification as read.",
)
async def mark_as_read(
    id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationResponse:
    """Mark a specific notification as read."""
    return await notification_service.mark_as_read(db, id, current_user.id)


@router.post(
    "/read-all",
    response_model=MessageResponse,
    summary="Mark all notifications as read",
    description="Protected endpoint to bulk mark all pending notifications as read.",
)
async def mark_all_as_read(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Acknowledge all unread notifications."""
    count = await notification_service.mark_all_as_read(db, current_user.id)
    return MessageResponse(message=f"Marked {count} notifications as read.")
