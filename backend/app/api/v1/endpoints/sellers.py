"""Seller Storefront API Endpoints.

Provides endpoints for seller onboarding, profile management, and public storefront viewing.
"""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page, get_current_active_user, pagination
from app.core.database import get_db
from app.models.seller import SellerProfile
from app.models.user import User
from app.schemas.seller import (
    SellerDashboardMetrics,
    SellerDirectoryEntry,
    SellerOnboardRequest,
    SellerProfileResponse,
    SellerProfileUpdateRequest,
    SellerPublicProfileResponse,
)
from app.services import review_service, seller_service

router = APIRouter()


@router.post(
    "/onboard",
    response_model=SellerProfileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Seller Storefront Profile",
)
async def onboard_seller(
    schema: SellerOnboardRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    """Onboard an authenticated user as a seller and create their storefront profile."""
    user_roles = [r.name for r in current_user.roles]
    if not any(r in ("buyer", "seller") for r in user_roles):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only accounts with buyer or seller role can onboard a store",
        )

    profile = await seller_service.create_seller_profile(db, current_user, schema)
    return profile


@router.get(
    "/me",
    response_model=SellerProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Get My Seller Profile",
)
async def get_my_seller_profile(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve the authenticated user's owned seller profile."""
    profile = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Seller profile not found",
        )
    return profile


@router.patch(
    "/me",
    response_model=SellerProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Update My Seller Profile",
)
async def update_my_seller_profile(
    schema: SellerProfileUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    """Partially update the authenticated user's seller profile and delivery zones."""
    profile = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Seller profile not found",
        )
    updated = await seller_service.update_seller_profile(db, profile, schema)
    return updated


@router.get(
    "/me/dashboard",
    response_model=SellerDashboardMetrics,
    status_code=status.HTTP_200_OK,
    summary="Get Seller Dashboard Metrics",
)
async def get_my_seller_dashboard(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve live inventory, order, enquiry, bargain, and dispute metrics for the seller."""
    profile = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Seller profile not found",
        )
    return await seller_service.get_seller_dashboard_metrics(db, profile)


@router.get(
    "",
    response_model=List[SellerDirectoryEntry],
    summary="Directory of verified stores (public)",
    description="Verified storefronts only, alphabetical; name, city and area. Optional exact city filter (case-insensitive).",
)
async def list_verified_sellers(
    city: Optional[str] = Query(default=None, max_length=80),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[SellerDirectoryEntry]:
    stmt = select(SellerProfile).where(SellerProfile.verification_status == "verified")
    if city and city.strip():
        stmt = stmt.where(func.lower(func.trim(SellerProfile.city)) == city.strip().lower())
    stmt = stmt.order_by(func.lower(SellerProfile.business_name), SellerProfile.id).limit(page.limit).offset(page.offset)
    return list((await db.execute(stmt)).scalars().all())


@router.get(
    "/{slug_or_id}",
    response_model=SellerPublicProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="View Public Seller Storefront",
)
async def get_seller_public_profile(
    slug_or_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Publicly view a seller's storefront profile by slug or UUID (no authentication required)."""
    profile = await seller_service.get_seller_by_slug_or_id(db, slug_or_id)
    # Only verified storefronts are public (audit H-7).
    if not profile or profile.verification_status != "verified":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Seller not found",
        )
    data = SellerPublicProfileResponse.model_validate(profile)
    rating = await review_service.summary(db, seller_id=profile.id)
    data.rating_average, data.rating_count = rating.average, rating.count
    return data
