"""Brand API endpoints — public listing and admin CRUD."""

from __future__ import annotations

import uuid
from typing import List

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user, require_roles
from app.core.database import get_db
from app.schemas.catalog import BrandCreate, BrandResponse, BrandUpdate
from app.models.user import User
from app.services import audit_service, catalog_service

router = APIRouter()


@router.get(
    "",
    response_model=List[BrandResponse],
    summary="List active brands",
    description="Returns all active brands ordered alphabetically. Public endpoint — no authentication required.",
)
async def list_brands(db: AsyncSession = Depends(get_db)) -> List[BrandResponse]:
    """Public: return all active brands."""
    brands = await catalog_service.get_active_brands(db)
    return list(brands)


@router.post(
    "",
    response_model=BrandResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a brand",
    description="Admin-only. Create a new brand. ``official_domain`` is normalised (protocol and www prefix stripped). ``slug`` is auto-generated from ``name``.",
    dependencies=[Depends(require_roles("admin"))],
)
async def create_brand(
    payload: BrandCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_active_user),
) -> BrandResponse:
    """Admin-only: create a new brand."""
    audit_service.record_request(db, request, user, "brand.create", "brand", None, **payload.model_dump(mode="json"))
    return await catalog_service.create_brand(db, payload)


@router.patch(
    "/{brand_id}",
    response_model=BrandResponse,
    summary="Update a brand",
    description="Admin-only. Partially update an existing brand. Use ``is_verified: true`` to verify the brand.",
    dependencies=[Depends(require_roles("admin"))],
)
async def update_brand(
    brand_id: uuid.UUID,
    payload: BrandUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_active_user),
) -> BrandResponse:
    """Admin-only: partially update a brand, including toggling verification."""
    audit_service.record_request(
        db, request, user, "brand.update", "brand", brand_id, **payload.model_dump(mode="json", exclude_unset=True)
    )
    return await catalog_service.update_brand(db, brand_id, payload)
