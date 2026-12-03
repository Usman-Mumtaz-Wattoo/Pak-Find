"""REST API endpoints for Saved Addresses, Recent Searches, and Recently Viewed Products."""

from __future__ import annotations

import uuid
from typing import List

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.buyer_activity import (
    RecentSearchResponse,
    RecentlyViewedResponse,
    SavedAddressCreate,
    SavedAddressResponse,
    SavedAddressUpdate,
)
from app.services import buyer_activity_service

addresses_router = APIRouter()
history_router = APIRouter()


# ---------------------------------------------------------------------------
# Saved Addresses (/api/v1/addresses)
# ---------------------------------------------------------------------------


@addresses_router.get("", response_model=List[SavedAddressResponse], summary="List saved delivery addresses")
async def list_saved_addresses(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> List[SavedAddressResponse]:
    rows = await buyer_activity_service.list_addresses(db, current_user.id)
    return [SavedAddressResponse.model_validate(r) for r in rows]


@addresses_router.post(
    "",
    response_model=SavedAddressResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a saved delivery address",
)
async def create_saved_address(
    payload: SavedAddressCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> SavedAddressResponse:
    row = await buyer_activity_service.create_address(db, current_user.id, payload)
    return SavedAddressResponse.model_validate(row)


@addresses_router.patch("/{address_id}", response_model=SavedAddressResponse, summary="Update a saved delivery address")
async def update_saved_address(
    address_id: uuid.UUID,
    payload: SavedAddressUpdate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> SavedAddressResponse:
    row = await buyer_activity_service.update_address(db, current_user.id, address_id, payload)
    return SavedAddressResponse.model_validate(row)


@addresses_router.post("/{address_id}/default", response_model=SavedAddressResponse, summary="Set default delivery address")
async def set_default_saved_address(
    address_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> SavedAddressResponse:
    row = await buyer_activity_service.set_default_address(db, current_user.id, address_id)
    return SavedAddressResponse.model_validate(row)


@addresses_router.delete("/{address_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a saved delivery address")
async def delete_saved_address(
    address_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await buyer_activity_service.delete_address(db, current_user.id, address_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Recent Searches & Recently Viewed Products
# ---------------------------------------------------------------------------


@history_router.get("/search/recent", response_model=List[RecentSearchResponse], summary="List recent searches")
async def list_recent_searches(
    limit: int = Query(12, ge=1, le=30),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> List[RecentSearchResponse]:
    rows = await buyer_activity_service.list_recent_searches(db, current_user.id, limit=limit, offset=offset)
    return [RecentSearchResponse.model_validate(r) for r in rows]


@history_router.delete("/search/recent/{search_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete one recent search")
async def delete_recent_search(
    search_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await buyer_activity_service.delete_recent_search(db, current_user.id, search_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@history_router.delete("/search/recent", status_code=status.HTTP_204_NO_CONTENT, summary="Clear all recent searches")
async def clear_recent_searches(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await buyer_activity_service.clear_recent_searches(db, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@history_router.get("/products/recently-viewed", response_model=List[RecentlyViewedResponse], summary="List recently viewed products")
async def list_recently_viewed_products(
    limit: int = Query(12, ge=1, le=40),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> List[RecentlyViewedResponse]:
    return await buyer_activity_service.list_recently_viewed(db, current_user.id, limit=limit, offset=offset)


@history_router.post(
    "/products/{product_id}/view",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Record a product view for signed-in buyer",
)
async def record_product_view(
    product_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await buyer_activity_service.record_product_view(db, current_user.id, product_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@history_router.delete("/products/recently-viewed", status_code=status.HTTP_204_NO_CONTENT, summary="Clear recently viewed products")
async def clear_recently_viewed_products(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await buyer_activity_service.clear_recently_viewed(db, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
