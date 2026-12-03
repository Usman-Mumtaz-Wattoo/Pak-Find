"""Customer Shopping Cart REST API Endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.order import (
    CartItemCreate,
    CartItemQuantityUpdate,
    CartMergeResponse,
    CartResponse,
    GuestCartRequest,
    GuestCartResponse,
)
from app.services import cart_service, rate_limit_service

router = APIRouter()


@router.get(
    "",
    response_model=CartResponse,
    summary="View shopping cart",
    description="Protected endpoint for authenticated buyers to view items currently in their shopping cart with resolved pricing.",
)
async def view_cart(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> CartResponse:
    """Retrieve user's shopping cart items."""
    return await cart_service.get_user_cart(db, current_user.id)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Add item to shopping cart",
    description="Protected endpoint to add a product or variant to cart, linking active accepted bargain discount price if applicable.",
)
async def add_item_to_cart(
    payload: CartItemCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Add product/variant line item to cart."""
    item = await cart_service.add_item_to_cart(db, current_user, payload)
    return {
        "status": "success",
        "cart_item_id": str(item.id),
        "product_id": str(item.product_id),
        "quantity": item.quantity,
    }


@router.patch(
    "/{cart_item_id}",
    response_model=CartResponse,
    summary="Change the quantity of a cart line",
)
async def update_cart_item(
    cart_item_id: uuid.UUID,
    payload: CartItemQuantityUpdate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> CartResponse:
    await cart_service.update_cart_item_quantity(db, current_user.id, cart_item_id, payload.quantity)
    return await cart_service.get_user_cart(db, current_user.id)


@router.delete(
    "/{cart_item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove item from cart",
    description="Protected endpoint to delete a specific item from the shopping cart.",
)
async def delete_cart_item(
    cart_item_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete line item from user's cart."""
    await cart_service.remove_cart_item(db, current_user.id, cart_item_id)


@router.post(
    "/guest/preview",
    response_model=GuestCartResponse,
    summary="Price a guest cart (no account needed)",
    description="Public. The browser sends product ids, option ids and quantities only; the server returns current "
    "prices, sellers and stock, merges duplicate lines and explains anything it dropped or reduced. Nothing is stored.",
)
async def preview_guest_cart(
    payload: GuestCartRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> GuestCartResponse:
    await rate_limit_service.hit(db, "guest_cart", rate_limit_service.client_ip(request), limit=240, window_seconds=600, hashed=True)
    return await cart_service.preview_guest_cart(db, payload.items)


@router.post(
    "/merge",
    response_model=CartMergeResponse,
    summary="Move a guest cart into the signed-in cart",
    description="After login or sign-up. Lines already in the account cart keep the larger quantity instead of being "
    "added twice; everything is re-checked against current prices and stock.",
)
async def merge_guest_cart(
    payload: GuestCartRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> CartMergeResponse:
    return await cart_service.merge_guest_cart(db, current_user, payload.items)

