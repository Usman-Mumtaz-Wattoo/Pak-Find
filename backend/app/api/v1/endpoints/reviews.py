"""Product reviews and ratings (Batch 5)."""

from __future__ import annotations

import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page, get_current_active_user, pagination
from app.core.config import settings
from app.core.database import get_db
from app.models.seller import SellerProfile
from app.models.user import User
from app.schemas.review import (
    OwnReviewResponse,
    RatingSummary,
    ReviewCreate,
    ReviewReply,
    ReviewReportCreate,
    ReviewReportResponse,
    ReviewResponse,
    ReviewUpdate,
)
from app.services import product_service, rate_limit_service, review_service

router = APIRouter()


@router.post(
    "",
    response_model=OwnReviewResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Review a delivered item",
    description="Buyer only, once per order line, after delivery is confirmed. Contact details in the text are masked.",
)
async def create_review(
    payload: ReviewCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> OwnReviewResponse:
    await rate_limit_service.hit(
        db, "review_new", str(current_user.id), limit=settings.RATE_LIMIT_REVIEWS_PER_USER, window_seconds=86400
    )
    return await review_service.create_review(db, current_user, payload)


@router.get("/me", response_model=List[OwnReviewResponse], summary="My reviews")
async def my_reviews(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[OwnReviewResponse]:
    return await review_service.list_own(db, current_user, limit=page.limit, offset=page.offset)


@router.patch("/{review_id}", response_model=OwnReviewResponse, summary="Edit my review")
async def edit_review(
    review_id: uuid.UUID,
    payload: ReviewUpdate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> OwnReviewResponse:
    return await review_service.update_review(db, current_user, review_id, payload)


@router.post("/{review_id}/reply", response_model=ReviewResponse, summary="Seller reply (once)")
async def reply_to_review(
    review_id: uuid.UUID,
    payload: ReviewReply,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ReviewResponse:
    return await review_service.reply(db, current_user, review_id, payload)


@router.post(
    "/{review_id}/reports",
    response_model=ReviewReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Report a review",
)
async def report_review(
    review_id: uuid.UUID,
    payload: ReviewReportCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ReviewReportResponse:
    await rate_limit_service.hit(
        db, "review_report", str(current_user.id), limit=settings.RATE_LIMIT_REPORTS_PER_USER, window_seconds=86400
    )
    return await review_service.report(db, current_user, review_id, payload)


@router.get(
    "/product/{product_id}",
    response_model=List[ReviewResponse],
    summary="Published reviews of a product (public)",
)
async def product_reviews(
    product_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[ReviewResponse]:
    product = await product_service.get_product_by_id(db, product_id)
    if product is None or not product.is_published or not product.is_active or not product_service.seller_is_public(product.seller_profile):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    return await review_service.list_published(db, product_id=product_id, limit=page.limit, offset=page.offset)


@router.get("/product/{product_id}/summary", response_model=RatingSummary, summary="Rating summary of a product (public)")
async def product_rating(product_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> RatingSummary:
    return await review_service.summary(db, product_id=product_id)


@router.get("/seller/{seller_id}", response_model=List[ReviewResponse], summary="Published reviews of a seller (public)")
async def seller_reviews(
    seller_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[ReviewResponse]:
    seller = await db.get(SellerProfile, seller_id)
    if seller is None or seller.verification_status != "verified":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Seller not found.")
    return await review_service.list_published(db, seller_id=seller_id, limit=page.limit, offset=page.offset)


@router.get("/seller/{seller_id}/summary", response_model=RatingSummary, summary="Rating summary of a seller (public)")
async def seller_rating(seller_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> RatingSummary:
    return await review_service.summary(db, seller_id=seller_id)
