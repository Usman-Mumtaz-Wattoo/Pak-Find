"""Video & Reel Product Discovery Service."""

from __future__ import annotations

import uuid
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.product import Product
from app.models.seller import SellerProfile
from app.models.video_reel import VideoReel

MAX_VIDEO_BYTES = 15 * 1024 * 1024  # 15 MB


def detect_video_type(data: bytes) -> Optional[str]:
    """Identify MP4 or WebM from magic bytes."""
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "video/mp4"
    if len(data) >= 4 and data[:4] == b"\x1a\x45\xdf\xa3":
        return "video/webm"
    return None


async def create_reel(
    db: AsyncSession,
    *,
    seller: SellerProfile,
    product_id: uuid.UUID,
    title: str,
    caption: Optional[str],
    video_url: str,
    thumbnail_url: Optional[str],
    duration_seconds: Optional[int],
) -> VideoReel:
    product = await db.scalar(select(Product).where(Product.id == product_id))
    if product is None or product.seller_id != seller.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found in your store.",
        )

    moderation_status = "approved" if seller.verification_status == "verified" else "pending_review"
    reel = VideoReel(
        seller_id=seller.id,
        product_id=product.id,
        title=title.strip(),
        caption=caption.strip() if caption else None,
        video_url=video_url.strip(),
        thumbnail_url=thumbnail_url.strip() if thumbnail_url else None,
        duration_seconds=duration_seconds,
        moderation_status=moderation_status,
        is_active=True,
    )
    db.add(reel)
    await db.commit()
    return await get_reel_by_id(db, reel.id)


async def get_reel_by_id(db: AsyncSession, reel_id: uuid.UUID) -> VideoReel:
    stmt = (
        select(VideoReel)
        .where(VideoReel.id == reel_id)
        .options(
            selectinload(VideoReel.product).selectinload(Product.images),
            selectinload(VideoReel.seller),
        )
    )
    reel = (await db.execute(stmt)).scalar_one_or_none()
    if reel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video reel not found.")
    return reel


async def list_public_reels(
    db: AsyncSession,
    *,
    product_id: Optional[uuid.UUID] = None,
    city: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> List[VideoReel]:
    stmt = (
        select(VideoReel)
        .join(Product, Product.id == VideoReel.product_id)
        .join(SellerProfile, SellerProfile.id == VideoReel.seller_id)
        .where(
            VideoReel.is_active.is_(True),
            VideoReel.moderation_status == "approved",
            Product.is_active.is_(True),
            Product.is_published.is_(True),
            SellerProfile.verification_status == "verified",
        )
        .options(
            selectinload(VideoReel.product).selectinload(Product.images),
            selectinload(VideoReel.seller),
        )
        .order_by(VideoReel.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if product_id is not None:
        stmt = stmt.where(VideoReel.product_id == product_id)
    if city:
        stmt = stmt.where(SellerProfile.city.ilike(city.strip()))
    return list((await db.execute(stmt)).scalars().all())


async def increment_view(db: AsyncSession, reel_id: uuid.UUID) -> VideoReel:
    reel = await get_reel_by_id(db, reel_id)
    reel.view_count = int(reel.view_count or 0) + 1
    await db.commit()
    await db.refresh(reel)
    return reel


async def moderate_reel(
    db: AsyncSession,
    *,
    reel_id: uuid.UUID,
    moderation_status: str,
    reason: Optional[str],
) -> VideoReel:
    reel = await get_reel_by_id(db, reel_id)
    reel.moderation_status = moderation_status
    reel.moderation_reason = reason.strip() if reason else None
    if moderation_status == "rejected":
        reel.is_active = False
    elif moderation_status == "approved":
        reel.is_active = True
    await db.commit()
    return await get_reel_by_id(db, reel.id)
