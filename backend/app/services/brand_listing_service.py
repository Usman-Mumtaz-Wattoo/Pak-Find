"""External brand listings: admin-managed, redirect-only (decisions D-5, D-7)."""

from __future__ import annotations

import math
import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlsplit

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.brand_listing import BrandListing, BrandListingClick
from app.models.catalog import Brand, Category
from app.models.user import User
from app.schemas.brand_listing import (
    BrandListingCreate,
    BrandListingResponse,
    BrandListingUpdate,
    PaginatedBrandListings,
)


def _bad(detail: str) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


def validate_official_url(url: str, official_domain: Optional[str], field: str = "external_url") -> str:
    """Accept only https URLs whose host is the brand's official domain or a subdomain of it.

    Prevents a listing from redirecting buyers to an unofficial or malicious site.
    """
    if not official_domain:
        raise _bad("The brand has no official domain on record; add it before creating listings.")
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().rstrip(".")
    domain = official_domain.lower().strip().rstrip(".")
    if parts.scheme != "https" or not host or parts.username or parts.password or parts.port not in (None, 443):
        raise _bad(f"{field} must be a plain https URL.")
    if host != domain and not host.endswith("." + domain):
        raise _bad(f"{field} must be on the brand's official domain ({domain}).")
    return url.strip()


def _validate_image(url: Optional[str]) -> Optional[str]:
    if url is None:
        return None
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or not parts.hostname:
        raise _bad("image_url must be an https URL.")
    return url.strip()


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "listing"


def _to_response(listing: BrandListing) -> BrandListingResponse:
    return BrandListingResponse(
        id=listing.id,
        brand_id=listing.brand_id,
        brand_name=listing.brand.name,
        brand_slug=listing.brand.slug,
        category_id=listing.category_id,
        title=listing.title,
        slug=listing.slug,
        description=listing.description,
        price_paisa=listing.price_paisa,
        image_url=listing.image_url,
        external_url=listing.external_url,
        visit_url=f"{settings.API_V1_STR}/brand-listings/{listing.id}/visit",
        source_type=listing.source_type,
        source_reference=listing.source_reference,
        last_verified_at=listing.last_verified_at,
        is_active=listing.is_active,
    )


async def _usable_brand(db: AsyncSession, brand_id: uuid.UUID) -> Brand:
    brand = await db.get(Brand, brand_id)
    if brand is None or not brand.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active brand not found.")
    if not brand.is_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only verified brands can have listings. Verify the brand first.",
        )
    return brand


async def create_listing(db: AsyncSession, admin: User, schema: BrandListingCreate) -> BrandListingResponse:
    brand = await _usable_brand(db, schema.brand_id)
    category = await db.get(Category, schema.category_id)
    if category is None or not category.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active category not found.")
    external_url = validate_official_url(schema.external_url, brand.official_domain)
    base = f"{brand.slug}-{_slugify(schema.title)}"[:200]
    slug = base
    while (await db.execute(select(BrandListing.id).where(BrandListing.slug == slug))).first():
        slug = f"{base}-{secrets.token_hex(3)}"
    listing = BrandListing(
        brand_id=brand.id,
        category_id=category.id,
        title=schema.title,
        slug=slug,
        description=schema.description,
        price_paisa=schema.price_paisa,
        image_url=_validate_image(schema.image_url),
        external_url=external_url,
        source_type=schema.source_type,
        source_reference=schema.source_reference,
        last_verified_at=datetime.now(timezone.utc),
        last_verified_by_id=admin.id,
        created_by_id=admin.id,
    )
    db.add(listing)
    await db.commit()
    return _to_response(await _get(db, listing.id))


async def _get(db: AsyncSession, listing_id: uuid.UUID) -> BrandListing:
    listing = (
        await db.execute(
            select(BrandListing).where(BrandListing.id == listing_id).execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brand listing not found.")
    return listing


async def update_listing(
    db: AsyncSession, admin: User, listing_id: uuid.UUID, schema: BrandListingUpdate
) -> BrandListingResponse:
    listing = await _get(db, listing_id)
    data = schema.model_dump(exclude_unset=True)
    mark_verified = data.pop("mark_verified", False)
    if "external_url" in data:
        data["external_url"] = validate_official_url(data["external_url"], listing.brand.official_domain)
    if "image_url" in data:
        data["image_url"] = _validate_image(data["image_url"])
    if "category_id" in data:
        category = await db.get(Category, data["category_id"])
        if category is None or not category.is_active:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active category not found.")
    for field, value in data.items():
        setattr(listing, field, value)
    if mark_verified:
        listing.last_verified_at = datetime.now(timezone.utc)
        listing.last_verified_by_id = admin.id
    await db.commit()
    return _to_response(await _get(db, listing_id))


def _public_filter(stmt):
    return stmt.join(Brand, Brand.id == BrandListing.brand_id).where(
        BrandListing.is_active.is_(True), Brand.is_active.is_(True), Brand.is_verified.is_(True)
    )


async def get_public_listing(db: AsyncSession, slug: str) -> BrandListingResponse:
    listing = (
        await db.execute(_public_filter(select(BrandListing)).where(BrandListing.slug == slug.lower().strip()))
    ).scalar_one_or_none()
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brand listing not found.")
    return _to_response(listing)


async def search_listings(
    db: AsyncSession,
    *,
    query: Optional[str],
    brand_slug: Optional[str],
    category_slug: Optional[str],
    min_price_paisa: Optional[int],
    max_price_paisa: Optional[int],
    page: int,
    page_size: int,
) -> PaginatedBrandListings:
    stmt = _public_filter(select(BrandListing)).join(Category, Category.id == BrandListing.category_id)
    if query:
        term = "%" + query.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(
            or_(
                func.lower(BrandListing.title).like(term, escape="\\"),
                func.lower(func.coalesce(BrandListing.description, "")).like(term, escape="\\"),
                func.lower(Brand.name).like(term, escape="\\"),
            )
        )
    if brand_slug:
        stmt = stmt.where(Brand.slug == brand_slug.strip().lower())
    if category_slug:
        stmt = stmt.where(Category.slug == category_slug.strip().lower())
    if min_price_paisa is not None:
        stmt = stmt.where(BrandListing.price_paisa >= min_price_paisa)
    if max_price_paisa is not None:
        stmt = stmt.where(BrandListing.price_paisa <= max_price_paisa)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        await db.execute(stmt.order_by(BrandListing.last_verified_at.desc()).offset((page - 1) * page_size).limit(page_size))
    ).scalars().all()
    return PaginatedBrandListings(items=[_to_response(r) for r in rows], total=total, page=page, page_size=page_size)


async def visit(db: AsyncSession, listing_id: uuid.UUID) -> str:
    """Record an anonymous outbound click and return the official URL to redirect to."""
    listing = (
        await db.execute(_public_filter(select(BrandListing)).where(BrandListing.id == listing_id))
    ).scalar_one_or_none()
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brand listing not found.")
    # Re-validate at redirect time in case the brand's official domain changed.
    url = validate_official_url(listing.external_url, listing.brand.official_domain)
    db.add(BrandListingClick(listing_id=listing.id, clicked_at=datetime.now(timezone.utc)))
    await db.commit()
    return url


def total_pages(total: int, page_size: int) -> int:
    return math.ceil(total / page_size) if total else 0
