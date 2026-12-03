"""Product URL Search API Endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.services import url_search_service
from app.services.url_search_service import UrlSearchRequest, UrlSearchResponse

router = APIRouter()


@router.post(
    "/url",
    response_model=UrlSearchResponse,
    status_code=status.HTTP_200_OK,
    summary="Search PakFind catalog from an external product URL",
    description=(
        "Safely fetches metadata from a public product URL (with strict SSRF protection, "
        "redirect validation, timeout, and size cap) and matches it against PakFind's catalog."
    ),
)
async def search_products_by_url(
    payload: UrlSearchRequest,
    db: AsyncSession = Depends(get_db),
) -> UrlSearchResponse:
    return await url_search_service.search_by_product_url(db, payload)
