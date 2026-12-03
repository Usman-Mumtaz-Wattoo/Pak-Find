"""Image-Based Product Discovery API Endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.services import image_search_service
from app.services.image_search_service import ImageSearchResponse

router = APIRouter()


@router.post(
    "/image",
    response_model=ImageSearchResponse,
    status_code=status.HTTP_200_OK,
    summary="Search products by uploaded image",
    description=(
        "Validates an uploaded product image (JPEG, PNG, WEBP). Returns honest BLOCKED status "
        "until a vision embedding model and pgvector index are configured; optionally accepts a "
        "fallback text query hint to return keyword-matched catalog products."
    ),
)
async def search_products_by_image(
    file: UploadFile = File(...),
    fallback_query: Optional[str] = Form(default=None, max_length=200),
    city: Optional[str] = Form(default=None, max_length=100),
    db: AsyncSession = Depends(get_db),
) -> ImageSearchResponse:
    return await image_search_service.search_by_image(
        db,
        file,
        fallback_query=fallback_query,
        city=city,
    )
