"""Buyer Wishlist / Saved Products Domain Service."""

from __future__ import annotations

import uuid
from typing import List

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.product import Product
from app.models.user import User
from app.models.wishlist import WishlistItem
from app.schemas.wishlist import WishlistItemResponse, WishlistListResponse
from app.services import product_service


def _to_response(item: WishlistItem) -> WishlistItemResponse:
    p = item.product
    primary_img = None
    if p and p.images:
        for img in p.images:
            if img.is_primary:
                primary_img = img.image_url
                break
        if not primary_img:
            primary_img = p.images[0].image_url
    in_stock = bool(p and any(v.is_active and v.stock_quantity > 0 for v in (p.variants or [])))
    return WishlistItemResponse(
        id=item.id,
        product_id=item.product_id,
        product_title=p.title if p else "",
        product_slug=p.slug if p else "",
        base_price_paisa=p.base_price_paisa if p else 0,
        seller_name=p.seller_profile.business_name if (p and p.seller_profile) else "",
        seller_city=p.seller_profile.city if (p and p.seller_profile) else "",
        in_stock=in_stock,
        primary_image_url=primary_img,
        created_at=item.created_at,
    )


async def add_to_wishlist(
    db: AsyncSession,
    user: User,
    product_id: uuid.UUID,
) -> WishlistItemResponse:
    """Save a published, active product to the buyer's wishlist (idempotent)."""
    product = (
        await db.execute(
            select(Product)
            .where(Product.id == product_id)
            .options(
                selectinload(Product.seller_profile),
                selectinload(Product.images),
                selectinload(Product.variants),
            )
        )
    ).scalar_one_or_none()
    product_service.ensure_purchasable(product)

    existing = (
        await db.execute(
            select(WishlistItem)
            .where(WishlistItem.user_id == user.id, WishlistItem.product_id == product_id)
            .options(
                selectinload(WishlistItem.product).selectinload(Product.seller_profile),
                selectinload(WishlistItem.product).selectinload(Product.images),
                selectinload(WishlistItem.product).selectinload(Product.variants),
            )
        )
    ).scalar_one_or_none()
    if existing:
        return _to_response(existing)

    item = WishlistItem(user_id=user.id, product_id=product_id)
    db.add(item)
    await db.commit()
    await db.refresh(item)
    item.product = product
    return _to_response(item)


async def list_wishlist(
    db: AsyncSession,
    user: User,
    limit: int = 50,
    offset: int = 0,
) -> WishlistListResponse:
    """List saved wishlist items for the authenticated buyer."""
    stmt = (
        select(WishlistItem)
        .where(WishlistItem.user_id == user.id)
        .options(
            selectinload(WishlistItem.product).selectinload(Product.seller_profile),
            selectinload(WishlistItem.product).selectinload(Product.images),
            selectinload(WishlistItem.product).selectinload(Product.variants),
        )
        .order_by(WishlistItem.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = list((await db.execute(stmt)).scalars().all())
    # Filter out any products that were unpublished/deactivated since saving
    items: List[WishlistItemResponse] = [
        _to_response(r) for r in rows if r.product and r.product.is_active and r.product.is_published
    ]
    return WishlistListResponse(items=items, total=len(items))


async def remove_from_wishlist(
    db: AsyncSession,
    user: User,
    product_id: uuid.UUID,
) -> None:
    """Remove a product from the buyer's wishlist."""
    res = await db.execute(
        delete(WishlistItem).where(
            WishlistItem.user_id == user.id,
            WishlistItem.product_id == product_id,
        )
    )
    if (res.rowcount or 0) == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product is not in your wishlist.",
        )
    await db.commit()
