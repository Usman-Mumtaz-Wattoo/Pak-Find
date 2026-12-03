"""Search and Discovery REST API Endpoints."""

from __future__ import annotations

import uuid
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user, get_optional_current_user, require_roles
from app.core.database import get_db
from app.models.user import User
from app.schemas.limits import MAX_PAISA
from app.schemas.search import PaginatedSearchResponse, SearchFilterParams
from app.services import buyer_activity_service, search_service

router = APIRouter()


@router.get(
    "/products",
    response_model=PaginatedSearchResponse,
    summary="Multi-facet product search",
    description="Public endpoint to search and discover published products across categories, brands, price, city, and verified seller status.",
)
async def search_products(
    query: Optional[str] = Query(
        None, max_length=200, description="Words matched (prefix, any order) against title and description, "
        "and as text against category and brand names"
    ),
    category_slug: Optional[str] = Query(None, description="Category slug filter"),
    brand_slug: Optional[str] = Query(None, description="Brand slug filter"),
    min_price_paisa: Optional[int] = Query(None, ge=0, le=MAX_PAISA, description="Minimum price in Paisa (100 Paisa = 1 PKR)"),
    max_price_paisa: Optional[int] = Query(None, ge=0, le=MAX_PAISA, description="Maximum price in Paisa"),
    city: Optional[str] = Query(None, description="Seller city filter (e.g. Lahore, Karachi)"),
    area: Optional[str] = Query(None, description="Seller primary area filter"),
    is_verified_seller: Optional[bool] = Query(None, description="Kept for compatibility: all public results are from verified sellers"),
    seller_slug: Optional[str] = Query(None, max_length=120, description="Only products of this storefront"),
    size: Optional[str] = Query(None, max_length=40, description="Variant or product size filter (e.g. M, L, 39)"),
    color: Optional[str] = Query(None, max_length=40, description="Color filter (e.g. Black, White, Maroon)"),
    occasion: Optional[str] = Query(None, max_length=40, description="Occasion filter (e.g. wedding, formal, casual)"),
    style: Optional[str] = Query(None, max_length=40, description="Style filter (e.g. embroidered, printed)"),
    gender: Optional[str] = Query(None, max_length=20, description="Gender filter (e.g. men, women, kids)"),
    material: Optional[str] = Query(None, max_length=40, description="Material filter (e.g. cotton, lawn, leather)"),
    min_rating: Optional[float] = Query(None, ge=1.0, le=5.0, description="Minimum average review rating (1.0 to 5.0)"),
    availability_status: Optional[
        Literal["recently_confirmed", "confirmed_unavailable", "unconfirmed", "outdated"]
    ] = Query(None, description="Filter by availability confirmation status"),
    smart_parse: bool = Query(True, description="Extract structured budget/size/color/city requirements from natural-language queries"),
    listing_type: Literal["all", "local_shop", "official_brand"] = Query(
        "all", description="Include local shops, official brand listings, or both"
    ),
    in_stock_only: bool = Query(False, description="Only products with at least one unit in stock"),
    bargaining_only: bool = Query(False, description="Only products whose seller accepts price offers"),
    sort_by: Literal["newest", "price_asc", "price_desc", "relevance"] = Query(
        "newest", description="'relevance' ranks full-text matches (falls back to newest without a query)"
    ),
    page: int = Query(1, ge=1, le=500, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Page size"),
    optional_user: Optional[User] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
) -> PaginatedSearchResponse:
    """Execute dynamic multi-facet discovery query."""
    params = SearchFilterParams(
        query=query,
        category_slug=category_slug,
        brand_slug=brand_slug,
        min_price_paisa=min_price_paisa,
        max_price_paisa=max_price_paisa,
        city=city,
        area=area,
        is_verified_seller=is_verified_seller,
        seller_slug=seller_slug,
        size=size,
        color=color,
        occasion=occasion,
        style=style,
        gender=gender,
        material=material,
        min_rating=min_rating,
        availability_status=availability_status,
        smart_parse=smart_parse,
        listing_type=listing_type,
        in_stock_only=in_stock_only,
        bargaining_only=bargaining_only,
        sort_by=sort_by,
        page=page,
        page_size=page_size,
    )
    response = await search_service.search_products(db, params)
    if optional_user is not None and query and query.strip():
        try:
            await buyer_activity_service.record_recent_search(
                db,
                user_id=optional_user.id,
                query_text=query,
                city=city,
                category_slug=category_slug,
                result_count=response.total,
            )
        except Exception:
            await db.rollback()
    return response


@router.get(
    "/cities",
    response_model=List[str],
    summary="Get active seller cities",
    description="Public drop-down endpoint providing all active cities where sellers operate.",
)
async def get_active_cities(
    db: AsyncSession = Depends(get_db),
) -> List[str]:
    """Retrieve list of active vendor cities."""
    return await search_service.get_active_seller_cities(db)


@router.post(
    "/sync-embeddings",
    status_code=status.HTTP_200_OK,
    summary="Refresh a product's search text chunk (Admin)",
    description="Stores the text chunk prepared for future semantic search. No embedding model is integrated: "
    "vector_data stays empty (owner decision D-12). Keyword search does not depend on this.",
    dependencies=[Depends(require_roles("admin"))],
)
async def sync_product_embedding(
    product_id: uuid.UUID = Query(..., description="ID of product to re-index"),
    db: AsyncSession = Depends(get_db),
    _: object = Depends(get_current_active_user),
) -> dict:
    """Admin-only: sync searchable text chunk for a product."""
    embedding = await search_service.sync_product_embedding(db, product_id)
    return {
        "status": "success",
        "product_id": str(embedding.product_id),
        "embedding_id": str(embedding.id),
    }
