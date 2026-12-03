"""Seller Profile Business Logic and Service Layer.

Handles seller onboarding, profile retrieval, and profile update operations.
"""

import re
import secrets
from typing import Optional, Union
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.seller import SellerDeliveryZone, SellerProfile
from app.models.user import User
from app.schemas.seller import SellerOnboardRequest, SellerProfileUpdateRequest


def _slugify(text: str) -> str:
    """Convert a business name string to a URL-safe lowercase slug."""
    slug = text.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_-]+", "-", slug)
    slug = re.sub(r"^-+|-+$", "", slug)
    return slug


async def _generate_unique_slug(db: AsyncSession, business_name: str) -> str:
    """Generate a unique slug for a seller profile, appending a random suffix on collision."""
    base_slug = _slugify(business_name)
    candidate = base_slug

    for _ in range(5):
        result = await db.execute(
            select(SellerProfile).where(SellerProfile.slug == candidate)
        )
        existing = result.scalars().first()
        if not existing:
            return candidate
        suffix = secrets.token_urlsafe(4).replace("_", "").replace("-", "")[:6].lower()
        candidate = f"{base_slug}-{suffix}"

    return f"{base_slug}-{secrets.token_urlsafe(8).lower()[:8]}"


async def create_seller_profile(
    db: AsyncSession,
    user: User,
    schema: SellerOnboardRequest,
) -> SellerProfile:
    """Onboard a user as a seller by creating a SellerProfile and delivery zones.

    Args:
        db: Async database session.
        user: Authenticated user creating the storefront.
        schema: Seller onboarding request payload.

    Returns:
        Newly created and persisted SellerProfile with delivery zones.

    Raises:
        HTTPException 400: If user already has a seller profile.
    """
    # Check for existing profile
    existing = await db.execute(
        select(SellerProfile).where(SellerProfile.user_id == user.id)
    )
    if existing.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User already has a seller profile",
        )

    # Assign 'seller' role if user doesn't have it yet
    role_names = [r.name for r in user.roles]
    if "seller" not in role_names:
        from app.models.user import Role
        role_result = await db.execute(select(Role).where(Role.name == "seller"))
        seller_role = role_result.scalars().first()
        if seller_role:
            user.roles.append(seller_role)

    # Generate unique slug
    slug = await _generate_unique_slug(db, schema.business_name)

    # Determine initial verification status
    verification_status = "pending" if schema.business_name and schema.city else "draft"

    profile = SellerProfile(
        user_id=user.id,
        business_name=schema.business_name,
        slug=slug,
        description=schema.description,
        city=schema.city,
        primary_area=schema.primary_area,
        address=schema.address,
        business_phone=schema.business_phone,
        pickup_enabled=schema.pickup_enabled,
        pickup_address=schema.pickup_address,
        pickup_instructions=schema.pickup_instructions,
        verification_status=verification_status,
    )
    db.add(profile)
    await db.flush()  # Assign profile.id before creating zones

    # Create delivery zones
    for zone_schema in schema.delivery_zones:
        zone = SellerDeliveryZone(
            seller_id=profile.id,
            city=zone_schema.city,
            area_name=zone_schema.area_name,
            delivery_fee_paisa=zone_schema.delivery_fee_paisa,
            estimated_delivery_days=zone_schema.estimated_delivery_days,
            is_pickup_available=False,  # deprecated; pickup lives on the storefront
        )
        db.add(zone)

    await db.commit()

    # Reload fully with eager-loaded zones
    return await get_seller_by_user_id(db, user.id)


async def get_seller_by_user_id(
    db: AsyncSession,
    user_id: Union[UUID, str],
) -> Optional[SellerProfile]:
    """Fetch the SellerProfile owned by a given user, with delivery zones eager loaded.

    Args:
        db: Async database session.
        user_id: UUID of the owning user.

    Returns:
        SellerProfile or None if no profile exists for this user.
    """
    result = await db.execute(
        select(SellerProfile)
        .options(selectinload(SellerProfile.delivery_zones))
        .where(SellerProfile.user_id == user_id)
    )
    return result.scalars().first()


async def get_seller_by_slug_or_id(
    db: AsyncSession,
    identifier: str,
) -> Optional[SellerProfile]:
    """Resolve a seller profile by UUID string or slug for public viewing.

    Args:
        db: Async database session.
        identifier: UUID string or URL slug identifying the seller.

    Returns:
        SellerProfile or None if not found.
    """
    # Attempt UUID resolution first
    try:
        seller_uuid = UUID(identifier)
        result = await db.execute(
            select(SellerProfile)
            .options(selectinload(SellerProfile.delivery_zones))
            .where(SellerProfile.id == seller_uuid)
        )
        profile = result.scalars().first()
        if profile:
            return profile
    except (ValueError, AttributeError):
        pass

    # Fallback to slug lookup
    result = await db.execute(
        select(SellerProfile)
        .options(selectinload(SellerProfile.delivery_zones))
        .where(SellerProfile.slug == identifier.lower())
    )
    return result.scalars().first()


async def update_seller_profile(
    db: AsyncSession,
    seller: SellerProfile,
    schema: SellerProfileUpdateRequest,
) -> SellerProfile:
    """Apply partial updates to an owned seller profile.

    Supports explicit clearing of nullable fields when set to null.

    Args:
        db: Async database session.
        seller: The SellerProfile entity to update.
        schema: Partial update payload.

    Returns:
        Updated and committed SellerProfile.
    """
    update_data = schema.model_dump(exclude_unset=True)

    scalar_fields = (
        "business_name",
        "description",
        "city",
        "primary_area",
        "address",
        "business_phone",
        "pickup_enabled",
        "pickup_address",
        "pickup_instructions",
    )
    for field in scalar_fields:
        if field in update_data:
            setattr(seller, field, update_data[field])

    # Pickup may only be on with a usable pickup address (decision D-8).
    if seller.pickup_enabled and (not seller.pickup_address or len(seller.pickup_address.strip()) < 10):
        raise HTTPException(
            status_code=422,
            detail="pickup_address (at least 10 characters) is required when pickup is enabled",
        )

    # Replace delivery zones if explicitly provided in update payload
    if "delivery_zones" in update_data and update_data["delivery_zones"] is not None:
        # Remove existing zones
        for zone in list(seller.delivery_zones):
            await db.delete(zone)
        await db.flush()

        # Add replacement zones
        for zone_schema in schema.delivery_zones:
            zone = SellerDeliveryZone(
                seller_id=seller.id,
                city=zone_schema.city,
                area_name=zone_schema.area_name,
                delivery_fee_paisa=zone_schema.delivery_fee_paisa,
                estimated_delivery_days=zone_schema.estimated_delivery_days,
                is_pickup_available=False,  # deprecated; pickup lives on the storefront
            )
            db.add(zone)

    await db.commit()

    # Reload with fresh delivery_zones
    return await get_seller_by_user_id(db, seller.user_id)


async def get_seller_dashboard_metrics(
    db: AsyncSession,
    seller: SellerProfile,
) -> dict:
    """Compute real storefront metrics for the seller dashboard from live DB rows."""
    from datetime import datetime, timezone
    from sqlalchemy import exists, func
    from app.models.bargain import BargainSession
    from app.models.dispute import OrderDispute
    from app.models.enquiry import ProductEnquiry
    from app.models.order import CodCollection, Order
    from app.models.product import Product, ProductVariant

    products_total = int(
        (await db.execute(select(func.count(Product.id)).where(Product.seller_id == seller.id))).scalar() or 0
    )
    products_active = int(
        (
            await db.execute(
                select(func.count(Product.id)).where(
                    Product.seller_id == seller.id,
                    Product.is_active.is_(True),
                    Product.is_published.is_(True),
                )
            )
        ).scalar()
        or 0
    )
    in_stock_exists = exists().where(
        ProductVariant.product_id == Product.id,
        ProductVariant.is_active.is_(True),
        ProductVariant.stock_quantity > 0,
    )
    products_out_of_stock = int(
        (
            await db.execute(
                select(func.count(Product.id)).where(
                    Product.seller_id == seller.id,
                    Product.is_active.is_(True),
                    ~in_stock_exists,
                )
            )
        ).scalar()
        or 0
    )

    order_rows = (
        await db.execute(
            select(Order.status, func.count(Order.id))
            .where(Order.seller_id == seller.id)
            .group_by(Order.status)
        )
    ).all()
    orders_by_status = {str(st): int(cnt) for st, cnt in order_rows}
    orders_total = sum(orders_by_status.values())

    revenue_delivered_paisa = int(
        (
            await db.execute(
                select(func.coalesce(func.sum(Order.total_amount_paisa), 0)).where(
                    Order.seller_id == seller.id,
                    Order.status == "delivered",
                )
            )
        ).scalar()
        or 0
    )
    cod_collected_paisa = int(
        (
            await db.execute(
                select(func.coalesce(func.sum(CodCollection.amount_paisa), 0))
                .join(Order, CodCollection.order_id == Order.id)
                .where(Order.seller_id == seller.id)
            )
        ).scalar()
        or 0
    )

    open_enquiries_count = int(
        (
            await db.execute(
                select(func.count(ProductEnquiry.id)).where(
                    ProductEnquiry.seller_id == seller.id,
                    ProductEnquiry.status.in_(("open", "awaiting_seller")),
                )
            )
        ).scalar()
        or 0
    )
    active_bargains_count = int(
        (
            await db.execute(
                select(func.count(BargainSession.id)).where(
                    BargainSession.seller_id == seller.id,
                    BargainSession.status.in_(("pending", "countered")),
                )
            )
        ).scalar()
        or 0
    )
    open_disputes_count = int(
        (
            await db.execute(
                select(func.count(OrderDispute.id))
                .join(Order, OrderDispute.order_id == Order.id)
                .where(
                    Order.seller_id == seller.id,
                    OrderDispute.status.in_(("open", "under_review")),
                )
            )
        ).scalar()
        or 0
    )

    return {
        "seller_id": seller.id,
        "business_name": seller.business_name,
        "verification_status": seller.verification_status,
        "generated_at": datetime.now(timezone.utc),
        "products_total": products_total,
        "products_active": products_active,
        "products_out_of_stock": products_out_of_stock,
        "orders_total": orders_total,
        "orders_by_status": orders_by_status,
        "revenue_delivered_paisa": revenue_delivered_paisa,
        "cod_collected_paisa": cod_collected_paisa,
        "open_enquiries_count": open_enquiries_count,
        "active_bargains_count": active_bargains_count,
        "open_disputes_count": open_disputes_count,
    }
