"""Public external brand listings (decisions D-5, D-7).

These are not PakFind products: they cannot be added to the cart, bargained or
ordered. Buyers follow ``visit_url`` to the brand's official website.
"""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.schemas.brand_listing import BrandListingResponse, PaginatedBrandListings
from app.services import brand_listing_service

router = APIRouter()


@router.get("", response_model=PaginatedBrandListings, summary="Search official brand listings")
async def search_brand_listings(
    query: Optional[str] = Query(None, max_length=200),
    brand_slug: Optional[str] = Query(None),
    category_slug: Optional[str] = Query(None),
    min_price_paisa: Optional[int] = Query(None, ge=0),
    max_price_paisa: Optional[int] = Query(None, ge=0),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> PaginatedBrandListings:
    """Listings of verified brands. Prices are as published by the brand at ``last_verified_at``."""
    return await brand_listing_service.search_listings(
        db,
        query=query,
        brand_slug=brand_slug,
        category_slug=category_slug,
        min_price_paisa=min_price_paisa,
        max_price_paisa=max_price_paisa,
        page=page,
        page_size=page_size,
    )


@router.get("/{slug}", response_model=BrandListingResponse, summary="Brand listing details")
async def get_brand_listing(slug: str, db: AsyncSession = Depends(get_db)) -> BrandListingResponse:
    return await brand_listing_service.get_public_listing(db, slug)


@router.get(
    "/{listing_id}/visit",
    status_code=302,
    summary="Go to the brand's official product page",
    description="Records an anonymous click (no IP or user agent stored) and redirects to the brand's official site.",
)
async def visit_brand_listing(listing_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> RedirectResponse:
    url = await brand_listing_service.visit(db, listing_id)
    return RedirectResponse(url=url, status_code=302)
