"""Product reviews, ratings and review moderation (Batch 5).

Rules (reversible defaults, documented in DEVELOPMENT_PROGRESS.md):
* Only the buyer of a delivered order may review, once per order line.
* Rating 1–5 with optional text; contact details in text are masked.
* The buyer may edit their own review; the seller may reply once.
* Anyone signed in (except the author) may report a review; admins dismiss the
  report or hide the review. Hidden reviews leave public lists and averages but are
  never deleted. Every moderation step is audited.
* Public responses never reveal the reviewer's identity.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order, OrderItem
from app.models.review import ProductReview, ReviewReport
from app.models.seller import SellerProfile
from app.models.user import User
from app.schemas.review import (
    RatingSummary,
    ReviewCreate,
    ReviewReply,
    ReviewReportCreate,
    ReviewReportReview,
    ReviewStatusUpdate,
    ReviewUpdate,
)
from app.services import audit_service, notification_service, privacy_service


def _clean(body: Optional[str]) -> Optional[str]:
    if body is None:
        return None
    body = body.strip()
    return privacy_service.mask_contact_details(body)[0] if body else None


async def create_review(db: AsyncSession, buyer: User, payload: ReviewCreate) -> ProductReview:
    row = (
        await db.execute(
            select(OrderItem, Order).join(Order, Order.id == OrderItem.order_id).where(OrderItem.id == payload.order_item_id)
        )
    ).first()
    if row is None or row[1].buyer_id != buyer.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order item not found.")
    item, order = row
    if order.status != "delivered":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You can review an item once its delivery has been confirmed.",
        )
    review = ProductReview(
        order_item_id=item.id,
        order_id=order.id,
        product_id=item.product_id,
        seller_id=order.seller_id,
        buyer_id=buyer.id,
        rating=payload.rating,
        body=_clean(payload.body),
        status="published",
    )
    db.add(review)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You have already reviewed this item.")
    seller = await db.get(SellerProfile, order.seller_id)
    if seller is not None:
        await notification_service.create_notification(
            db,
            user_id=seller.user_id,
            title="New review",
            message=f"A buyer rated an item from order #{order.order_number} {payload.rating}/5.",
            notification_type="review",
            reference_id=str(review.id),
        )
    await db.commit()
    await db.refresh(review)
    return review


async def _get(db: AsyncSession, review_id: uuid.UUID, *, lock: bool = False) -> ProductReview:
    stmt = select(ProductReview).where(ProductReview.id == review_id)
    if lock:
        stmt = stmt.with_for_update()
    review = await db.scalar(stmt)
    if review is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review not found.")
    return review


async def update_review(db: AsyncSession, buyer: User, review_id: uuid.UUID, payload: ReviewUpdate) -> ProductReview:
    review = await _get(db, review_id, lock=True)
    if review.buyer_id != buyer.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review not found.")
    if review.status == "hidden":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A hidden review cannot be edited.")
    if payload.rating is not None:
        review.rating = payload.rating
    if payload.body is not None:
        review.body = _clean(payload.body)
    await db.commit()
    await db.refresh(review)
    return review


async def reply(db: AsyncSession, user: User, review_id: uuid.UUID, payload: ReviewReply) -> ProductReview:
    review = await _get(db, review_id, lock=True)
    seller = await db.get(SellerProfile, review.seller_id)
    if seller is None or seller.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the seller of this item can reply.")
    if review.seller_reply is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This review already has a reply.")
    review.seller_reply = privacy_service.mask_contact_details(payload.reply.strip())[0]
    review.seller_replied_at = datetime.now(timezone.utc)
    if review.buyer_id is not None:
        await notification_service.create_notification(
            db,
            user_id=review.buyer_id,
            title="The seller replied to your review",
            message="The seller replied to your review.",
            notification_type="review",
            reference_id=str(review.id),
        )
    await db.commit()
    await db.refresh(review)
    return review


async def list_published(
    db: AsyncSession, *, product_id: Optional[uuid.UUID] = None, seller_id: Optional[uuid.UUID] = None,
    limit: int = 50, offset: int = 0,
) -> list[ProductReview]:
    stmt = select(ProductReview).where(ProductReview.status == "published")
    if product_id is not None:
        stmt = stmt.where(ProductReview.product_id == product_id)
    if seller_id is not None:
        stmt = stmt.where(ProductReview.seller_id == seller_id)
    stmt = stmt.order_by(ProductReview.created_at.desc(), ProductReview.id).limit(limit).offset(offset)
    return list((await db.execute(stmt)).scalars().all())


async def list_own(db: AsyncSession, buyer: User, *, limit: int, offset: int) -> list[ProductReview]:
    stmt = (
        select(ProductReview)
        .where(ProductReview.buyer_id == buyer.id)
        .order_by(ProductReview.created_at.desc(), ProductReview.id)
        .limit(limit)
        .offset(offset)
    )
    return list((await db.execute(stmt)).scalars().all())


async def summary(
    db: AsyncSession, *, product_id: Optional[uuid.UUID] = None, seller_id: Optional[uuid.UUID] = None
) -> RatingSummary:
    stmt = select(ProductReview.rating, func.count()).where(ProductReview.status == "published")
    if product_id is not None:
        stmt = stmt.where(ProductReview.product_id == product_id)
    if seller_id is not None:
        stmt = stmt.where(ProductReview.seller_id == seller_id)
    rows = (await db.execute(stmt.group_by(ProductReview.rating))).all()
    distribution = {r: 0 for r in range(1, 6)}
    for rating, count in rows:
        distribution[int(rating)] = int(count)
    count = sum(distribution.values())
    average = round(sum(r * c for r, c in distribution.items()) / count, 2) if count else None
    return RatingSummary(average=average, count=count, distribution=distribution)


async def report(db: AsyncSession, user: User, review_id: uuid.UUID, payload: ReviewReportCreate) -> ReviewReport:
    review = await _get(db, review_id)
    if review.buyer_id == user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot report your own review.")
    entry = ReviewReport(
        review_id=review.id,
        reporter_id=user.id,
        reason=payload.reason,
        details=privacy_service.mask_contact_details(payload.details)[0],
        status="open",
    )
    db.add(entry)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You already have an open report for this review.")
    await db.refresh(entry)
    return entry


async def list_reports(db: AsyncSession, *, status_filter: Optional[str], limit: int, offset: int) -> list[ReviewReport]:
    stmt = select(ReviewReport)
    if status_filter:
        stmt = stmt.where(ReviewReport.status == status_filter)
    stmt = stmt.order_by(ReviewReport.created_at, ReviewReport.id).limit(limit).offset(offset)
    return list((await db.execute(stmt)).scalars().all())


async def review_report(
    db: AsyncSession, admin: User, report_id: uuid.UUID, payload: ReviewReportReview, request_id: Optional[str] = None
) -> ReviewReport:
    entry = await db.scalar(select(ReviewReport).where(ReviewReport.id == report_id).with_for_update())
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
    if entry.status != "open":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Report is already {entry.status}.")
    review = await _get(db, entry.review_id, lock=True)
    if payload.action == "hide_review":
        review.status = "hidden"
        review.moderation_note = payload.note
    entry.status = "dismissed" if payload.action == "dismiss" else "actioned"
    entry.review_action = payload.action
    entry.review_note = payload.note
    entry.reviewed_by_id = admin.id
    entry.reviewed_at = datetime.now(timezone.utc)
    audit_service.record(
        db, actor=admin, role="admin", action="review_report.review", entity_type="product_review",
        entity_id=review.id, details={"report_id": entry.id, "action": payload.action, "note": payload.note},
        request_id=request_id,
    )
    await db.commit()
    await db.refresh(entry)
    return entry


async def set_status(
    db: AsyncSession, admin: User, review_id: uuid.UUID, payload: ReviewStatusUpdate, request_id: Optional[str] = None
) -> ProductReview:
    review = await _get(db, review_id, lock=True)
    if review.status == payload.status:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Review is already {payload.status}.")
    previous = review.status
    review.status = payload.status
    review.moderation_note = payload.note
    audit_service.record(
        db, actor=admin, role="admin", action="review.status_change", entity_type="product_review", entity_id=review.id,
        details={"previous": previous, "new": payload.status, "note": payload.note}, request_id=request_id,
    )
    await db.commit()
    await db.refresh(review)
    return review
