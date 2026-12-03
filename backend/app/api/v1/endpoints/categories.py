"""Category API endpoints — public listing and admin CRUD."""

from __future__ import annotations

import uuid
from typing import List

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user, require_roles
from app.core.database import get_db
from app.schemas.catalog import CategoryCreate, CategoryResponse, CategoryUpdate
from app.models.user import User
from app.services import audit_service, catalog_service

router = APIRouter()


@router.get(
    "",
    response_model=List[CategoryResponse],
    summary="List active categories",
    description="Returns the full active category tree (top-level items with nested children). Public endpoint — no authentication required.",
)
async def list_categories(db: AsyncSession = Depends(get_db)) -> List[CategoryResponse]:
    """Public: return the active category tree."""
    return await catalog_service.get_category_tree(db)


@router.post(
    "",
    response_model=CategoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a category",
    description="Admin-only. Create a new category. ``slug`` is auto-generated from ``name``.",
    dependencies=[Depends(require_roles("admin"))],
)
async def create_category(
    payload: CategoryCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_active_user),
) -> CategoryResponse:
    """Admin-only: create a new category."""
    audit_service.record_request(db, request, user, "category.create", "category", None, **payload.model_dump(mode="json"))
    return await catalog_service.create_category(db, payload)


@router.patch(
    "/{category_id}",
    response_model=CategoryResponse,
    summary="Update a category",
    description="Admin-only. Partially update an existing category by ID.",
    dependencies=[Depends(require_roles("admin"))],
)
async def update_category(
    category_id: uuid.UUID,
    payload: CategoryUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_active_user),
) -> CategoryResponse:
    """Admin-only: partially update a category."""
    audit_service.record_request(
        db, request, user, "category.update", "category", category_id, **payload.model_dump(mode="json", exclude_unset=True)
    )
    return await catalog_service.update_category(db, category_id, payload)


@router.delete(
    "/{category_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an unused category",
    description="Admin-only. Deletes a category with no sub-categories and no products; otherwise 409 "
    "(deactivate it with PATCH is_active=false instead).",
    dependencies=[Depends(require_roles("admin"))],
)
async def delete_category(
    category_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_active_user),
) -> None:
    """Admin-only: delete an unused category."""
    audit_service.record_request(db, request, user, "category.delete", "category", category_id)
    await catalog_service.delete_category(db, category_id)
