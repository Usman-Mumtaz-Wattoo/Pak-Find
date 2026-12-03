"""Product reports and admin review (owner decision D-Brand).

Anyone signed in may report a product other than their own. Admins review each
report and either dismiss it, remove the product's brand tag, or unpublish the
product. Every review is audited and the seller is notified. Nothing is deleted.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.product import Product
from app.models.report import ProductReport
from app.models.seller import SellerProfile
from app.models.user import User
from app.schemas.report import ProductReportCreate, ProductReportReview
from app.services import audit_service, notification_service


async def create_report(db: AsyncSession, user: User, product_id: uuid.UUID, payload: ProductReportCreate) -> ProductReport:
    product = await db.get(Product, product_id)
    if product is None or not product.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    seller = await db.get(SellerProfile, product.seller_id)
    if seller is not None and seller.user_id == user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot report your own product.")
    report = ProductReport(
        product_id=product.id,
        reporter_id=user.id,
        reason=payload.reason,
        details=payload.details,
        brand_id_at_report=product.brand_id,
        status="open",
    )
    db.add(report)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="You already have an open report for this product."
        )
    return report


async def list_reports(
    db: AsyncSession, *, status_filter: Optional[str], limit: int, offset: int
) -> list[ProductReport]:
    stmt = select(ProductReport)
    if status_filter:
        stmt = stmt.where(ProductReport.status == status_filter)
    stmt = stmt.order_by(ProductReport.created_at.asc(), ProductReport.id).limit(limit).offset(offset)
    return list((await db.execute(stmt)).scalars().all())


async def review_report(
    db: AsyncSession, admin: User, report_id: uuid.UUID, payload: ProductReportReview, request_id: Optional[str] = None
) -> ProductReport:
    report = await db.scalar(select(ProductReport).where(ProductReport.id == report_id).with_for_update())
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
    if report.status != "open":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Report is already {report.status}.")
    product = await db.scalar(select(Product).where(Product.id == report.product_id).with_for_update())
    before = {"brand_id": product.brand_id, "is_published": product.is_published}
    if payload.action == "remove_brand_tag":
        if product.brand_id is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The product has no brand tag.")
        product.brand_id = None
    elif payload.action == "unpublish":
        product.is_published = False

    now = datetime.now(timezone.utc)
    report.status = "dismissed" if payload.action == "dismiss" else "actioned"
    report.review_action = payload.action
    report.review_note = payload.note
    report.reviewed_by_id = admin.id
    report.reviewed_at = now
    audit_service.record(
        db,
        actor=admin,
        role="admin",
        action="product_report.review",
        entity_type="product",
        entity_id=product.id,
        details={"report_id": report.id, "action": payload.action, "note": payload.note, "before": before},
        request_id=request_id,
    )
    if payload.action != "dismiss":
        seller = await db.get(SellerProfile, product.seller_id)
        if seller is not None:
            what = "removed the brand tag from" if payload.action == "remove_brand_tag" else "unpublished"
            await notification_service.create_notification(
                db,
                user_id=seller.user_id,
                title="Product reviewed after a report",
                message=f"PakFind {what} '{product.title}' after reviewing a report. Note: {payload.note}",
                notification_type="product_moderation",
                reference_id=str(product.id),
            )
    await db.commit()
    return report
