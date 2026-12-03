"""Service layer for Saved Addresses, Recent Searches, and Recently Viewed Products."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.buyer_activity import RecentSearch, RecentlyViewedProduct, SavedAddress
from app.models.product import Product
from app.schemas.buyer_activity import (
    RecentlyViewedResponse,
    SavedAddressCreate,
    SavedAddressUpdate,
)

MAX_RECENT_SEARCHES_PER_USER = 30
MAX_RECENTLY_VIEWED_PER_USER = 40
MAX_SAVED_ADDRESSES_PER_USER = 20


# ---------------------------------------------------------------------------
# Saved Addresses
# ---------------------------------------------------------------------------


async def list_addresses(db: AsyncSession, user_id: uuid.UUID) -> List[SavedAddress]:
    stmt = (
        select(SavedAddress)
        .where(SavedAddress.user_id == user_id)
        .order_by(SavedAddress.is_default.desc(), SavedAddress.updated_at.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def _get_owned_address(
    db: AsyncSession,
    user_id: uuid.UUID,
    address_id: uuid.UUID,
) -> SavedAddress:
    address = await db.scalar(select(SavedAddress).where(SavedAddress.id == address_id))
    if address is None or address.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved address not found.")
    return address


async def create_address(
    db: AsyncSession,
    user_id: uuid.UUID,
    payload: SavedAddressCreate,
) -> SavedAddress:
    existing = await list_addresses(db, user_id)
    if len(existing) >= MAX_SAVED_ADDRESSES_PER_USER:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"You can save up to {MAX_SAVED_ADDRESSES_PER_USER} delivery addresses.",
        )

    make_default = payload.is_default or len(existing) == 0
    if make_default:
        await db.execute(
            update(SavedAddress).where(SavedAddress.user_id == user_id).values(is_default=False)
        )

    addr = SavedAddress(
        user_id=user_id,
        label=payload.label,
        recipient_name=payload.recipient_name,
        phone_number=payload.phone_number,
        city=payload.city,
        area=payload.area,
        address_line=payload.address_line,
        postal_code=payload.postal_code.strip() if payload.postal_code else None,
        delivery_notes=payload.delivery_notes.strip() if payload.delivery_notes else None,
        is_default=make_default,
    )
    db.add(addr)
    await db.commit()
    await db.refresh(addr)
    return addr


async def update_address(
    db: AsyncSession,
    user_id: uuid.UUID,
    address_id: uuid.UUID,
    payload: SavedAddressUpdate,
) -> SavedAddress:
    addr = await _get_owned_address(db, user_id, address_id)
    data = payload.model_dump(exclude_unset=True)

    if data.get("is_default") is True:
        await db.execute(
            update(SavedAddress)
            .where(SavedAddress.user_id == user_id, SavedAddress.id != address_id)
            .values(is_default=False)
        )

    for key, val in data.items():
        if isinstance(val, str):
            val = val.strip()
        setattr(addr, key, val)

    await db.commit()
    await db.refresh(addr)
    return addr


async def set_default_address(
    db: AsyncSession,
    user_id: uuid.UUID,
    address_id: uuid.UUID,
) -> SavedAddress:
    addr = await _get_owned_address(db, user_id, address_id)
    await db.execute(
        update(SavedAddress).where(SavedAddress.user_id == user_id).values(is_default=False)
    )
    addr.is_default = True
    await db.commit()
    await db.refresh(addr)
    return addr


async def delete_address(
    db: AsyncSession,
    user_id: uuid.UUID,
    address_id: uuid.UUID,
) -> None:
    addr = await _get_owned_address(db, user_id, address_id)
    was_default = addr.is_default
    await db.delete(addr)
    await db.flush()

    if was_default:
        replacement = await db.scalar(
            select(SavedAddress)
            .where(SavedAddress.user_id == user_id)
            .order_by(SavedAddress.updated_at.desc())
            .limit(1)
        )
        if replacement is not None:
            replacement.is_default = True
    await db.commit()


# ---------------------------------------------------------------------------
# Recent Searches
# ---------------------------------------------------------------------------


async def record_recent_search(
    db: AsyncSession,
    user_id: uuid.UUID,
    query_text: str,
    city: Optional[str] = None,
    category_slug: Optional[str] = None,
    result_count: int = 0,
) -> Optional[RecentSearch]:
    cleaned = " ".join((query_text or "").strip().split())
    if len(cleaned) < 2:
        return None
    normalized = cleaned.lower()

    existing = await db.scalar(
        select(RecentSearch).where(
            RecentSearch.user_id == user_id,
            RecentSearch.normalized_query == normalized,
        )
    )
    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.query_text = cleaned[:200]
        existing.city = city
        existing.category_slug = category_slug
        existing.result_count = result_count
        existing.searched_at = now
        await db.commit()
        await db.refresh(existing)
        return existing

    entry = RecentSearch(
        user_id=user_id,
        query_text=cleaned[:200],
        normalized_query=normalized[:200],
        city=city,
        category_slug=category_slug,
        result_count=result_count,
        searched_at=now,
    )
    db.add(entry)
    await db.flush()

    # Keep history bounded cleanly
    overflow_ids = (
        await db.execute(
            select(RecentSearch.id)
            .where(RecentSearch.user_id == user_id)
            .order_by(RecentSearch.searched_at.desc())
            .offset(MAX_RECENT_SEARCHES_PER_USER)
        )
    ).scalars().all()
    if overflow_ids:
        await db.execute(delete(RecentSearch).where(RecentSearch.id.in_(list(overflow_ids))))

    await db.commit()
    await db.refresh(entry)
    return entry


async def list_recent_searches(
    db: AsyncSession,
    user_id: uuid.UUID,
    limit: int = 12,
    offset: int = 0,
) -> List[RecentSearch]:
    stmt = (
        select(RecentSearch)
        .where(RecentSearch.user_id == user_id)
        .order_by(RecentSearch.searched_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list((await db.execute(stmt)).scalars().all())


async def delete_recent_search(db: AsyncSession, user_id: uuid.UUID, search_id: uuid.UUID) -> None:
    entry = await db.scalar(select(RecentSearch).where(RecentSearch.id == search_id))
    if entry is None or entry.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recent search entry not found.")
    await db.delete(entry)
    await db.commit()


async def clear_recent_searches(db: AsyncSession, user_id: uuid.UUID) -> int:
    res = await db.execute(delete(RecentSearch).where(RecentSearch.user_id == user_id))
    await db.commit()
    return res.rowcount or 0


# ---------------------------------------------------------------------------
# Recently Viewed Products
# ---------------------------------------------------------------------------


async def record_product_view(
    db: AsyncSession,
    user_id: uuid.UUID,
    product_id: uuid.UUID,
) -> Optional[RecentlyViewedProduct]:
    product = await db.scalar(
        select(Product).where(
            Product.id == product_id,
            Product.is_published.is_(True),
            Product.is_active.is_(True),
        )
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    existing = await db.scalar(
        select(RecentlyViewedProduct).where(
            RecentlyViewedProduct.user_id == user_id,
            RecentlyViewedProduct.product_id == product_id,
        )
    )
    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.viewed_at = now
        await db.commit()
        await db.refresh(existing)
        return existing

    entry = RecentlyViewedProduct(
        user_id=user_id,
        product_id=product_id,
        viewed_at=now,
    )
    db.add(entry)
    await db.flush()

    overflow_ids = (
        await db.execute(
            select(RecentlyViewedProduct.id)
            .where(RecentlyViewedProduct.user_id == user_id)
            .order_by(RecentlyViewedProduct.viewed_at.desc())
            .offset(MAX_RECENTLY_VIEWED_PER_USER)
        )
    ).scalars().all()
    if overflow_ids:
        await db.execute(
            delete(RecentlyViewedProduct).where(RecentlyViewedProduct.id.in_(list(overflow_ids)))
        )

    await db.commit()
    await db.refresh(entry)
    return entry


async def list_recently_viewed(
    db: AsyncSession,
    user_id: uuid.UUID,
    limit: int = 12,
    offset: int = 0,
) -> List[RecentlyViewedResponse]:
    stmt = (
        select(RecentlyViewedProduct)
        .where(RecentlyViewedProduct.user_id == user_id)
        .options(
            selectinload(RecentlyViewedProduct.product).selectinload(Product.images),
            selectinload(RecentlyViewedProduct.product).selectinload(Product.variants),
        )
        .order_by(RecentlyViewedProduct.viewed_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = list((await db.execute(stmt)).scalars().all())
    out: List[RecentlyViewedResponse] = []
    for row in rows:
        p = row.product
        if p is None or not p.is_active or not p.is_published:
            continue
        primary_img = next((img.image_url for img in sorted(p.images, key=lambda i: (not i.is_primary, i.display_order))), None)
        in_stock = any(v.is_active and v.stock_quantity > 0 for v in p.variants)
        out.append(
            RecentlyViewedResponse(
                id=row.id,
                product_id=p.id,
                product_title=p.title,
                product_slug=p.slug,
                base_price_paisa=p.base_price_paisa,
                primary_image_url=primary_img,
                in_stock=in_stock,
                viewed_at=row.viewed_at,
            )
        )
    return out


async def clear_recently_viewed(db: AsyncSession, user_id: uuid.UUID) -> int:
    res = await db.execute(
        delete(RecentlyViewedProduct).where(RecentlyViewedProduct.user_id == user_id)
    )
    await db.commit()
    return res.rowcount or 0
