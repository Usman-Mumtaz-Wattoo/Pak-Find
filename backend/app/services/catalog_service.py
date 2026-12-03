"""Service layer for category tree and brand catalog operations."""

from __future__ import annotations

import re
import uuid
from typing import Dict, List, Optional, Sequence, Tuple

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import Brand, Category
from app.models.product import Product
from app.schemas.catalog import (
    BrandCreate,
    BrandUpdate,
    CategoryCreate,
    CategoryResponse,
    CategoryUpdate,
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _slugify(text: str) -> str:
    """Convert *text* into a URL-safe lowercase slug.

    Example: ``"Fashion & Clothing"`` → ``"fashion-clothing"``
    """
    slug = text.lower().strip()
    slug = re.sub(r"[^a-z0-9]+", "-", slug)
    slug = slug.strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    return slug


def _normalise_domain(raw: Optional[str]) -> Optional[str]:
    """Strip protocol and ``www.`` prefix from an official domain.

    ``"https://www.khaadi.com"`` → ``"khaadi.com"``
    Returns ``None`` when *raw* is falsy.
    """
    if not raw:
        return None
    domain = raw.strip()
    domain = re.sub(r"^https?://", "", domain, flags=re.IGNORECASE)
    domain = re.sub(r"^www\.", "", domain, flags=re.IGNORECASE)
    return domain.strip("/") or None


# ---------------------------------------------------------------------------
# Category service functions
# ---------------------------------------------------------------------------


def _node(category: Category, children_map: Dict[uuid.UUID, List[Category]], active_only: bool) -> CategoryResponse:
    """Build a CategoryResponse subtree from rows already in memory.

    Building the tree from one query avoids async lazy-loading of ``children``,
    which raised MissingGreenlet (HTTP 500) on create/update and on trees deeper
    than two levels (audit H-4).
    """
    kids = [
        _node(child, children_map, active_only)
        for child in sorted(children_map.get(category.id, []), key=lambda c: c.name)
        if child.is_active or not active_only
    ]
    return CategoryResponse(
        id=category.id,
        parent_id=category.parent_id,
        name=category.name,
        slug=category.slug,
        description=category.description,
        is_active=category.is_active,
        children=kids,
    )


async def _children_map(db: AsyncSession) -> Tuple[Dict[uuid.UUID, Category], Dict[uuid.UUID, List[Category]]]:
    rows = (await db.execute(select(Category))).scalars().all()
    by_id = {c.id: c for c in rows}
    children: Dict[uuid.UUID, List[Category]] = {}
    for c in rows:
        if c.parent_id is not None:
            children.setdefault(c.parent_id, []).append(c)
    return by_id, children


async def get_category_tree(db: AsyncSession) -> List[CategoryResponse]:
    """Return the active category tree (any depth). Inactive branches are hidden."""
    by_id, children = await _children_map(db)
    roots = sorted((c for c in by_id.values() if c.parent_id is None and c.is_active), key=lambda c: c.name)
    return [_node(r, children, active_only=True) for r in roots]


async def get_category_subtree(db: AsyncSession, category_id: uuid.UUID) -> CategoryResponse:
    """Return one category with all of its descendants (active and inactive), for admin responses."""
    by_id, children = await _children_map(db)
    if category_id not in by_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Category {category_id} not found.")
    return _node(by_id[category_id], children, active_only=False)


async def descendant_ids(db: AsyncSession, category_id: uuid.UUID) -> List[uuid.UUID]:
    """The category itself plus all of its descendants."""
    _, children = await _children_map(db)
    out, stack = [], [category_id]
    while stack:
        current = stack.pop()
        out.append(current)
        stack.extend(c.id for c in children.get(current, []))
    return out


async def get_category_by_id(db: AsyncSession, category_id: uuid.UUID) -> Optional[Category]:
    """Fetch a single category by its primary key, or return ``None``."""
    return await db.get(Category, category_id)


async def create_category(db: AsyncSession, schema: CategoryCreate) -> Category:
    """Create a new category and persist it.

    Args:
        db: Active async database session.
        schema: Validated creation payload.

    Returns:
        The newly created :class:`Category` ORM instance.

    Raises:
        HTTPException 404: When ``parent_id`` is supplied but does not exist.
        HTTPException 409: When the generated slug is already taken.
    """
    if schema.parent_id is not None:
        parent = await get_category_by_id(db, schema.parent_id)
        if parent is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Parent category {schema.parent_id} not found.",
            )

    slug = _slugify(schema.name)
    existing_result = await db.execute(select(Category).where(Category.slug == slug))
    existing = existing_result.scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A category with slug '{slug}' already exists.",
        )

    category = Category(
        name=schema.name,
        slug=slug,
        parent_id=schema.parent_id,
        description=schema.description,
        is_active=schema.is_active,
    )
    db.add(category)
    await db.commit()
    return await get_category_subtree(db, category.id)


async def update_category(
    db: AsyncSession, category_id: uuid.UUID, schema: CategoryUpdate
) -> Category:
    """Partially update an existing category.

    Args:
        db: Active async database session.
        category_id: UUID of the category to update.
        schema: Fields to update (unset fields are ignored).

    Returns:
        The updated :class:`Category` ORM instance.

    Raises:
        HTTPException 404: When the category does not exist.
    """
    category = await get_category_by_id(db, category_id)
    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Category {category_id} not found.",
        )

    if schema.parent_id is not None and schema.parent_id != category.parent_id:
        parent = await get_category_by_id(db, schema.parent_id)
        if parent is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Parent category {schema.parent_id} not found.",
            )
        # A category may not become its own ancestor (audit H-4: cycles were saved).
        if schema.parent_id in await descendant_ids(db, category_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A category cannot be moved under itself or one of its descendants.",
            )

    update_data = schema.model_dump(exclude_unset=True)
    if "name" in update_data and update_data["name"] != category.name:
        new_slug = _slugify(update_data["name"])
        existing_result = await db.execute(
            select(Category).where(Category.slug == new_slug, Category.id != category_id)
        )
        if existing_result.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A category with slug '{new_slug}' already exists.",
            )
        category.slug = new_slug

    for field, value in update_data.items():
        setattr(category, field, value)

    await db.commit()
    return await get_category_subtree(db, category_id)


async def delete_category(db: AsyncSession, category_id: uuid.UUID) -> None:
    """Delete a category that has no sub-categories and no products.

    Categories in use are refused with 409; deactivate them instead (``is_active=false``).
    """
    category = await get_category_by_id(db, category_id)
    if category is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Category {category_id} not found.")
    has_children = (await db.execute(select(Category.id).where(Category.parent_id == category_id).limit(1))).first()
    has_products = (await db.execute(select(Product.id).where(Product.category_id == category_id).limit(1))).first()
    if has_children or has_products:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Category has sub-categories or products. Deactivate it instead of deleting.",
        )
    await db.delete(category)
    await db.commit()


# ---------------------------------------------------------------------------
# Brand service functions
# ---------------------------------------------------------------------------


async def get_active_brands(db: AsyncSession) -> Sequence[Brand]:
    """Return all active brands ordered alphabetically by name."""
    stmt = select(Brand).where(Brand.is_active.is_(True)).order_by(Brand.name)
    result = await db.execute(stmt)
    return result.scalars().all()


async def get_brand_by_id(db: AsyncSession, brand_id: uuid.UUID) -> Optional[Brand]:
    """Fetch a single brand by its primary key, or return ``None``."""
    return await db.get(Brand, brand_id)


async def create_brand(db: AsyncSession, schema: BrandCreate) -> Brand:
    """Create a new brand and persist it.

    The ``official_domain`` is normalised (protocol and www prefix stripped).
    The slug is auto-generated from ``name``.

    Args:
        db: Active async database session.
        schema: Validated creation payload.

    Returns:
        The newly created :class:`Brand` ORM instance.

    Raises:
        HTTPException 409: When the brand name or slug is already taken.
    """
    slug = _slugify(schema.name)

    existing_slug_res = await db.execute(select(Brand).where(Brand.slug == slug))
    if existing_slug_res.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A brand with slug '{slug}' already exists.",
        )

    existing_name_res = await db.execute(
        select(Brand).where(Brand.name == schema.name)
    )
    if existing_name_res.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A brand named '{schema.name}' already exists.",
        )

    brand = Brand(
        name=schema.name,
        slug=slug,
        official_domain=_normalise_domain(schema.official_domain),
        logo_url=schema.logo_url,
        is_verified=schema.is_verified,
        is_active=schema.is_active,
    )
    db.add(brand)
    await db.commit()
    await db.refresh(brand)
    return brand


async def update_brand(db: AsyncSession, brand_id: uuid.UUID, schema: BrandUpdate) -> Brand:
    """Partially update an existing brand.

    Admin may toggle ``is_verified`` via this function.

    Args:
        db: Active async database session.
        brand_id: UUID of the brand to update.
        schema: Fields to update (unset fields are ignored).

    Returns:
        The updated :class:`Brand` ORM instance.

    Raises:
        HTTPException 404: When the brand does not exist.
    """
    brand = await get_brand_by_id(db, brand_id)
    if brand is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Brand {brand_id} not found.",
        )

    update_data = schema.model_dump(exclude_unset=True)
    if "official_domain" in update_data:
        update_data["official_domain"] = _normalise_domain(update_data["official_domain"])

    if "name" in update_data and update_data["name"] != brand.name:
        new_slug = _slugify(update_data["name"])
        existing_result = await db.execute(
            select(Brand).where(Brand.slug == new_slug, Brand.id != brand_id)
        )
        if existing_result.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A brand with slug '{new_slug}' already exists.",
            )
        brand.slug = new_slug

    for field, value in update_data.items():
        setattr(brand, field, value)

    await db.commit()
    await db.refresh(brand)
    return brand
