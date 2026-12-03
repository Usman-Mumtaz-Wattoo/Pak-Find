import logging
from typing import List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import Brand, Category
from app.models.user import Role
from app.services.catalog_service import _normalise_domain, _slugify

logger = logging.getLogger(__name__)

DEFAULT_ROLES = [
    {"name": "buyer", "description": "Standard shopper account"},
    {"name": "seller", "description": "Storefront owner account"},
    {"name": "admin", "description": "Platform administrator"},
]

DEFAULT_CATEGORIES = [
    "Fashion & Clothing",
    "Shoes & Footwear",
    "Electronics & Gadgets",
    "Beauty & Skincare",
    "Groceries",
    "Home & Living",
    "Accessories",
    "Sports",
    "Kids & Baby",
    "Books & Stationery",
]

DEFAULT_BRANDS = [
    {"name": "Khaadi", "official_domain": "https://www.khaadi.com"},
    {"name": "Sapphire", "official_domain": "https://www.sapphire.pk"},
    {"name": "Ethnic", "official_domain": "https://www.ethnicbypashmeens.com"},
    {"name": "Gul Ahmed", "official_domain": "https://www.gulahmedshop.com"},
    {"name": "Junaid Jamshed", "official_domain": "https://www.jjunaidjamshed.com"},
    {"name": "Nishat Linen", "official_domain": "https://www.nishatlinen.com"},
]


async def seed_roles(db: AsyncSession) -> List[Role]:
    """Seed initial default RBAC roles into the database idempotently.

    Existing roles will not be duplicated.
    """
    stmt = select(Role)
    result = await db.execute(stmt)
    existing_roles = {r.name: r for r in result.scalars().all()}

    seeded: List[Role] = []
    for role_data in DEFAULT_ROLES:
        role_name = role_data["name"]
        if role_name not in existing_roles:
            role = Role(
                name=role_name,
                description=role_data["description"],
            )
            db.add(role)
            seeded.append(role)
            logger.info("Queued role for seeding: %s", role_name)
        else:
            seeded.append(existing_roles[role_name])

    if any(db.new):
        await db.commit()
        for role in seeded:
            await db.refresh(role)
        logger.info("Successfully committed new roles to database.")

    return seeded


async def seed_categories(db: AsyncSession) -> List[Category]:
    """Seed the default top-level Pakistani product categories idempotently.

    Running this function multiple times is safe — categories are looked up by
    slug before insertion so no duplicates are created.

    Args:
        db: An asynchronous SQLAlchemy :class:`AsyncSession`.

    Returns:
        List of seeded :class:`Category` instances (new or existing).
    """
    seeded: List[Category] = []
    for name in DEFAULT_CATEGORIES:
        slug = _slugify(name)
        result = await db.execute(
            select(Category).where(Category.slug == slug)
        )
        existing = result.scalar_one_or_none()
        if existing is not None:
            seeded.append(existing)
            logger.debug("Category already exists, skipping: %s", slug)
        else:
            category = Category(name=name, slug=slug, is_active=True)
            db.add(category)
            seeded.append(category)
            logger.info("Queued category for seeding: %s", slug)

    if any(db.new):
        await db.commit()
        for cat in seeded:
            await db.refresh(cat)
        logger.info("Successfully committed new categories to database.")

    return seeded


async def seed_brands(db: AsyncSession) -> List[Brand]:
    """Seed the default established Pakistani brands idempotently.

    Running this function multiple times is safe — brands are looked up by slug
    before insertion so no duplicates are created.

    Args:
        db: An asynchronous SQLAlchemy :class:`AsyncSession`.

    Returns:
        List of seeded :class:`Brand` instances (new or existing).
    """
    seeded: List[Brand] = []
    for brand_data in DEFAULT_BRANDS:
        slug = _slugify(brand_data["name"])
        result = await db.execute(
            select(Brand).where(Brand.slug == slug)
        )
        existing = result.scalar_one_or_none()
        if existing is not None:
            seeded.append(existing)
            logger.debug("Brand already exists, skipping: %s", slug)
        else:
            brand = Brand(
                name=brand_data["name"],
                slug=slug,
                official_domain=_normalise_domain(brand_data.get("official_domain")),
                is_active=True,
                is_verified=False,
            )
            db.add(brand)
            seeded.append(brand)
            logger.info("Queued brand for seeding: %s", slug)

    if any(db.new):
        await db.commit()
        for b in seeded:
            await db.refresh(b)
        logger.info("Successfully committed new brands to database.")

    return seeded
