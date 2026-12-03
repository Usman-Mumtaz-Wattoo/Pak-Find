"""Product Inventory and Catalog API Endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page, pagination, get_current_active_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.product import (
    ProductCreateRequest,
    ProductResponse,
    SellerProductResponse,
    ProductUpdateRequest,
)
from app.core.config import settings
from app.schemas.enquiry import ProductAvailabilityConfirmRequest
from app.schemas.report import ProductReportCreate, ProductReportResponse
from app.services import product_service, rate_limit_service, report_service, review_service, seller_service

router = APIRouter()


@router.post(
    "",
    response_model=SellerProductResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new product",
    description="Protected endpoint for authenticated sellers to onboard a new product with optional variants and images.",
)
async def create_product(
    payload: ProductCreateRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> SellerProductResponse:
    """Create a new product under the authenticated seller's storefront."""
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must have an onboarded seller storefront to create products.",
        )

    product = await product_service.create_product(db, seller, payload)
    return product


@router.get(
    "/me",
    response_model=List[SellerProductResponse],
    summary="List seller's owned products",
    description="Protected endpoint for authenticated sellers to list their inventory products.",
)
async def list_my_products(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[SellerProductResponse]:
    """Retrieve all inventory products belonging to current authenticated seller."""
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must have an onboarded seller storefront to view inventory.",
        )

    products = await product_service.list_seller_products(db, seller.id, limit=page.limit, offset=page.offset)
    return list(products)


@router.get(
    "/me/inventory-review",
    response_model=List[SellerProductResponse],
    summary="Products that cannot be bought because stock is 0",
    description="Active products of the authenticated seller whose purchasable variants all have 0 stock "
    "(including products migrated with an unknown stock). Review and set real stock levels.",
)
async def inventory_review(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> List[SellerProductResponse]:
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must have an onboarded seller storefront to view inventory.",
        )
    # The review must see every product, not just the first page.
    products = await product_service.list_seller_products(db, seller.id, limit=None)
    return [
        p
        for p in products
        if p.is_active and not any(v.is_active and v.stock_quantity > 0 for v in p.variants)
    ]


@router.get(
    "/me/{product_id}",
    response_model=SellerProductResponse,
    summary="Get owned product by ID",
    description="Protected endpoint for authenticated sellers to retrieve details of a specific product they own.",
)
async def get_my_product(
    product_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> SellerProductResponse:
    """Retrieve an owned product by ID, enforcing seller ownership boundary."""
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must have an onboarded seller storefront to view product details.",
        )

    product = await product_service.get_product_by_id(db, product_id)
    if not product or product.seller_id != seller.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product with id '{product_id}' not found.",
        )

    return product


@router.patch(
    "/{product_id}",
    response_model=SellerProductResponse,
    summary="Update owned product",
    description="Protected endpoint for authenticated sellers to partially update their own product, variants, or gallery.",
)
async def update_product(
    product_id: uuid.UUID,
    payload: ProductUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> SellerProductResponse:
    """Update product details, enforcing seller ownership boundary."""
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must have an onboarded seller storefront to update products.",
        )

    product = await product_service.update_seller_product(db, seller, product_id, payload)
    return product


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete owned product",
    description="Protected endpoint for authenticated sellers to delete an owned product.",
)
async def delete_product(
    product_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete an owned product record and cascading variants/images."""
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must have an onboarded seller storefront to delete products.",
        )

    await product_service.delete_seller_product(db, seller, product_id)


class ComparedProduct(ProductResponse):
    """A product prepared for side-by-side comparison (Batch 9 / Phase 1)."""

    min_price_paisa: int
    max_price_paisa: int
    in_stock: bool
    category_name: Optional[str] = None
    seller_name: str = ""
    seller_city: str = ""
    seller_slug: Optional[str] = None
    brand_name: Optional[str] = None
    availability_status: str = "unconfirmed"
    availability_confirmed_at: Optional[datetime] = None
    price_status: str = "seller_reported"
    pickup_available: bool = False
    estimated_delivery_paisa: Optional[int] = None
    estimated_total_paisa: Optional[int] = None
    delivery_status: str = "unknown"
    is_cheapest_total: Optional[bool] = None
    comparison_warnings: List[str] = Field(default_factory=list)


@router.get(
    "/compare",
    response_model=List[ComparedProduct],
    summary="Compare 2 to 4 public products side by side",
    description="Public. Pass product ids as `ids=<id>&ids=<id>`. Only published, active products of verified "
    "sellers are returned; unknown ids give 404. Prices are the lowest and highest active variant prices, "
    "with delivery-inclusive total cost when city/zone data is available.",
)
async def compare_products(
    ids: List[uuid.UUID] = Query(..., min_length=2, max_length=4),
    city: Optional[str] = Query(None, max_length=100, description="Buyer city for delivery fee estimation"),
    area: Optional[str] = Query(None, max_length=100, description="Buyer area for delivery fee estimation"),
    db: AsyncSession = Depends(get_db),
) -> List[ComparedProduct]:
    from app.services import availability_service, search_service

    unique = list(dict.fromkeys(ids))
    if len(unique) < 2:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose at least two different products.")
    products = await product_service.get_public_products_by_ids(db, unique)
    found = {p.id: p for p in products}
    missing = [str(i) for i in unique if i not in found]
    if missing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Some products are not available: " + ", ".join(missing))

    ordered_products = [found[pid] for pid in unique]
    cat_ids = {p.category_id for p in ordered_products}
    shared_warnings: List[str] = []
    if len(cat_ids) > 1:
        shared_warnings.append("Comparing products from different categories; specifications may not be identical.")

    out: List[ComparedProduct] = []
    for p in ordered_products:
        base = ProductResponse.model_validate(p)
        rating = await review_service.summary(db, product_id=p.id)
        active = [v for v in p.variants if v.is_active]
        prices = [v.price_paisa for v in active] or [p.base_price_paisa]
        min_price = min(prices)
        avail = availability_service.compute_product_availability(p)
        pickup_avail = bool(p.seller_profile and p.seller_profile.pickup_enabled and p.seller_profile.pickup_address)
        del_areas = search_service._delivery_areas(p.seller_profile)
        est_del, est_tot, del_status = search_service._compute_delivery_summary(
            del_areas, pickup_avail, min_price, city, area
        )
        out.append(
            ComparedProduct(
                **base.model_dump(exclude={"rating_average", "rating_count"}),
                rating_average=rating.average,
                rating_count=rating.count,
                min_price_paisa=min_price,
                max_price_paisa=max(prices),
                in_stock=avail.in_stock,
                category_name=p.category.name if p.category else None,
                seller_name=p.seller_profile.business_name if p.seller_profile else "",
                seller_city=p.seller_profile.city if p.seller_profile else "",
                seller_slug=p.seller_profile.slug if p.seller_profile else None,
                brand_name=p.brand.name if p.brand else None,
                availability_status=avail.status,
                availability_confirmed_at=avail.confirmed_at,
                price_status="seller_reported",
                pickup_available=pickup_avail,
                estimated_delivery_paisa=est_del,
                estimated_total_paisa=est_tot,
                delivery_status=del_status,
                is_cheapest_total=None,
                comparison_warnings=list(shared_warnings),
            )
        )

    # Fair cheapest claim: only assert cheapest_total if ALL items have known/pickup_only total cost
    if all(item.estimated_total_paisa is not None for item in out):
        lowest_total = min(item.estimated_total_paisa for item in out if item.estimated_total_paisa is not None)
        for item in out:
            item.is_cheapest_total = item.estimated_total_paisa == lowest_total
    else:
        for item in out:
            item.comparison_warnings.append(
                "Delivery fees are unknown for one or more sellers; cheapest total cost cannot be guaranteed."
            )

    return out


@router.get(
    "/public/{slug}",
    response_model=ProductResponse,
    summary="Public product details by slug",
    description="Public endpoint accessible by guests to fetch published, active product details by URL slug.",
)
async def get_public_product(
    slug: str,
    db: AsyncSession = Depends(get_db),
) -> ProductResponse:
    """Fetch published product details for public storefront listing."""
    product = await product_service.get_public_product_by_slug(db, slug)
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Published product with slug '{slug}' not found.",
        )
    data = ProductResponse.model_validate(product)
    rating = await review_service.summary(db, product_id=product.id)
    data.rating_average, data.rating_count = rating.average, rating.count
    return data


@router.post(
    "/{product_id}/reports",
    response_model=ProductReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Report a product (e.g. suspected counterfeit)",
    description="Any signed-in user except the product's own seller. One open report per user per product. "
    "PakFind admins review every report; the reporter's identity is not shown to the seller.",
)
async def report_product(
    product_id: uuid.UUID,
    payload: ProductReportCreate,
    request: Request,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ProductReportResponse:
    await rate_limit_service.hit(
        db, "product_report", str(current_user.id), limit=settings.RATE_LIMIT_REPORTS_PER_USER, window_seconds=86400
    )
    return await report_service.create_report(db, current_user, product_id, payload)


@router.post(
    "/{product_id}/confirm-availability",
    summary="Seller confirms current product availability",
    description="Protected endpoint allowing the owning seller to explicitly confirm stock status and timestamp.",
)
async def confirm_product_availability(
    product_id: uuid.UUID,
    payload: ProductAvailabilityConfirmRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    from app.services import assistant_service

    return await assistant_service.seller_confirm_product_availability(db, current_user, product_id, payload)
