"""Buyer Wishlist / Saved Products API Endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page, get_current_active_user, pagination
from app.core.database import get_db
from app.models.user import User
from app.schemas.wishlist import WishlistAddRequest, WishlistItemResponse, WishlistListResponse
from app.services import wishlist_service

router = APIRouter()


@router.get(
    "",
    response_model=WishlistListResponse,
    summary="List my saved products",
)
async def get_my_wishlist(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> WishlistListResponse:
    return await wishlist_service.list_wishlist(db, current_user, limit=page.limit, offset=page.offset)


@router.post(
    "",
    response_model=WishlistItemResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Save a product to wishlist",
)
async def add_to_wishlist(
    payload: WishlistAddRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> WishlistItemResponse:
    return await wishlist_service.add_to_wishlist(db, current_user, payload.product_id)


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a product from wishlist",
)
async def remove_from_wishlist(
    product_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    await wishlist_service.remove_from_wishlist(db, current_user, product_id)
