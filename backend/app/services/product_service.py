"""Product domain service layer for PakFind inventory and catalog management."""

from __future__ import annotations

import re
import secrets
import uuid
from typing import List, Optional, Sequence

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.catalog import Brand, Category
from app.models.order import CartItem, OrderItem
from app.models.product import Product, ProductImage, ProductVariant
from app.models.seller import SellerProfile
from app.schemas.product import ProductCreateRequest, ProductUpdateRequest


def _slugify(text: str) -> str:
    """Convert product title to URL-friendly lowercase slug."""
    slug = text.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_-]+", "-", slug)
    slug = re.sub(r"^-+|-+$", "", slug)
    return slug


async def _index_image_vector(db: AsyncSession, product_id: uuid.UUID) -> None:
    """Keep image search in step with the catalogue: index the colour vector of the seller's own
    uploaded primary photo. Never raises; saving a product does not depend on it."""
    from app.services import image_search_service

    await image_search_service.reindex_product_from_own_media(db, product_id)


async def _generate_unique_product_slug(db: AsyncSession, title: str) -> str:
    """Generate collision-safe lowercase slug for a product."""
    base_slug = _slugify(title)
    if not base_slug:
        base_slug = "product"

    candidate = base_slug
    for _ in range(5):
        result = await db.execute(select(Product).where(Product.slug == candidate))
        if not result.scalar_one_or_none():
            return candidate
        suffix = secrets.token_hex(3)
        candidate = f"{base_slug[:210]}-{suffix}"

    return f"{base_slug[:205]}-{secrets.token_hex(6)}"


def _default_sku(product_id: uuid.UUID) -> str:
    return f"DEF-{product_id.hex[:16].upper()}"


async def _assert_skus_free(db: AsyncSession, skus: List[str], product_id: Optional[uuid.UUID]) -> None:
    if len(skus) != len(set(skus)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Duplicate SKU detected within product variant payload.",
        )
    stmt = select(ProductVariant).where(ProductVariant.sku.in_(skus))
    if product_id is not None:
        stmt = stmt.where(ProductVariant.product_id != product_id)
    if skus and (await db.execute(stmt)).scalars().first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="One or more variant SKUs already exist in the system.",
        )


async def create_product(
    db: AsyncSession,
    seller: SellerProfile,
    schema: ProductCreateRequest,
) -> Product:
    """Create a product owned by the seller.

    A product without variants gets one default variant carrying its price and
    stock, so inventory is always tracked per SKU (audit H-5). Stock defaults to 0:
    the platform never invents availability.
    """
    category = await db.get(Category, schema.category_id)
    if not category or not category.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Active category {schema.category_id} not found.",
        )
    if schema.brand_id is not None:
        await ensure_brand_tag_allowed(db, seller, schema.brand_id)
    if schema.variants and schema.stock_quantity is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Set stock on each variant; 'stock_quantity' is only for products without variants.",
        )
    if schema.variants:
        await _assert_skus_free(db, [v.sku for v in schema.variants], None)

    slug = await _generate_unique_product_slug(db, schema.title)
    product = Product(
        seller_id=seller.id,
        category_id=schema.category_id,
        brand_id=schema.brand_id,
        title=schema.title,
        slug=slug,
        description=schema.description,
        base_price_paisa=schema.base_price_paisa,
        has_variants=bool(schema.variants),
        is_published=schema.is_published,
        is_active=True,
        bargaining_enabled=schema.bargaining_enabled,
    )
    if schema.variants and schema.min_bargain_price_paisa is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Set the bargaining minimum on each variant; 'min_bargain_price_paisa' is only for products "
            "without variants.",
        )
    db.add(product)
    await db.flush()

    if schema.variants:
        for v_data in schema.variants:
            db.add(
                ProductVariant(
                    product_id=product.id,
                    sku=v_data.sku,
                    title=v_data.title,
                    price_paisa=v_data.price_paisa,
                    stock_quantity=v_data.stock_quantity,
                    is_active=v_data.is_active,
                    min_bargain_price_paisa=v_data.min_bargain_price_paisa,
                    auto_bargain_allowance_paisa=v_data.auto_bargain_allowance_paisa,
                )
            )
    else:
        db.add(
            ProductVariant(
                product_id=product.id,
                sku=_default_sku(product.id),
                title="Standard",
                price_paisa=schema.base_price_paisa,
                stock_quantity=schema.stock_quantity or 0,
                is_active=True,
                is_default=True,
                min_bargain_price_paisa=schema.min_bargain_price_paisa,
                auto_bargain_allowance_paisa=schema.auto_bargain_allowance_paisa,
            )
        )
    _check_bargain_floors_new(schema)

    for img_data in schema.images:
        db.add(
            ProductImage(
                product_id=product.id,
                image_url=img_data.image_url,
                alt_text=img_data.alt_text,
                display_order=img_data.display_order,
                is_primary=img_data.is_primary,
            )
        )

    await db.commit()
    if schema.images:
        await _index_image_vector(db, product.id)
    return await get_product_by_id(db, product.id)


async def ensure_brand_tag_allowed(db: AsyncSession, seller: SellerProfile, brand_id: uuid.UUID) -> Brand:
    """Owner decision D-Brand: only verified sellers may tag, and only with an admin-approved brand.

    A tag says which brand the goods are; it never implies an official
    partnership. Responses always show the actual seller (see ProductResponse).
    """
    if seller.verification_status != "verified":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only verified sellers can tag products with a brand.",
        )
    brand = await db.get(Brand, brand_id)
    if not brand or not brand.is_active or not brand.is_verified:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Brand {brand_id} is not in the approved brand catalogue.",
        )
    return brand


async def get_product_by_id(db: AsyncSession, product_id: uuid.UUID) -> Optional[Product]:
    """Fetch product by ID with eager-loaded variants, images, and relations."""
    stmt = (
        select(Product)
        .where(Product.id == product_id)
        .options(
            selectinload(Product.variants),
            selectinload(Product.images),
            selectinload(Product.seller_profile).selectinload(SellerProfile.delivery_zones),
            selectinload(Product.category),
            selectinload(Product.brand),
        )
        .execution_options(populate_existing=True)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def list_seller_products(
    db: AsyncSession, seller_id: uuid.UUID, limit: Optional[int] = 50, offset: int = 0
) -> Sequence[Product]:
    """Retrieve all products belonging to a seller storefront."""
    stmt = (
        select(Product)
        .where(Product.seller_id == seller_id)
        .options(
            selectinload(Product.variants),
            selectinload(Product.images),
            selectinload(Product.seller_profile),
            selectinload(Product.brand),
        )
        .order_by(Product.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(stmt)
    return result.scalars().all()


async def get_public_products_by_ids(db: AsyncSession, ids: list) -> list:
    """Published, active products of verified sellers among ``ids`` (comparison, Batch 9)."""
    stmt = (
        select(Product)
        .join(SellerProfile, Product.seller_id == SellerProfile.id)
        .where(
            Product.id.in_(ids),
            Product.is_published.is_(True),
            Product.is_active.is_(True),
            SellerProfile.verification_status == "verified",
        )
        .options(
            selectinload(Product.variants),
            selectinload(Product.images),
            selectinload(Product.seller_profile).selectinload(SellerProfile.delivery_zones),
            selectinload(Product.category),
            selectinload(Product.brand),
        )
    )
    return list((await db.execute(stmt)).scalars().all())


async def get_public_product_by_slug(db: AsyncSession, slug: str) -> Optional[Product]:
    """Fetch an active, published product by slug with full details."""
    stmt = (
        select(Product)
        .join(SellerProfile, Product.seller_id == SellerProfile.id)
        .where(
            Product.slug == slug.lower().strip(),
            Product.is_published.is_(True),
            Product.is_active.is_(True),
            SellerProfile.verification_status == "verified",  # audit H-7
        )
        .options(
            selectinload(Product.variants),
            selectinload(Product.images),
            selectinload(Product.seller_profile).selectinload(SellerProfile.delivery_zones),
            selectinload(Product.category),
            selectinload(Product.brand),
        )
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def update_seller_product(
    db: AsyncSession,
    seller: SellerProfile,
    product_id: uuid.UUID,
    schema: ProductUpdateRequest,
) -> Product:
    """Update a product owned by the seller.

    Enforces ownership boundary: returns 403 or 404 if product does not belong to seller.
    """
    product = await get_product_by_id(db, product_id)
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product {product_id} not found.",
        )

    if product.seller_id != seller.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to modify this product.",
        )

    # Validate category update
    if schema.category_id is not None and schema.category_id != product.category_id:
        cat = await db.get(Category, schema.category_id)
        if not cat or not cat.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Active category {schema.category_id} not found.",
            )
        product.category_id = schema.category_id

    # Validate brand update
    if schema.brand_id is not None and schema.brand_id != product.brand_id:
        await ensure_brand_tag_allowed(db, seller, schema.brand_id)
        product.brand_id = schema.brand_id

    # Title & slug update
    if schema.title is not None and schema.title != product.title:
        product.title = schema.title
        product.slug = await _generate_unique_product_slug(db, schema.title)

    if schema.description is not None:
        product.description = schema.description

    if schema.base_price_paisa is not None:
        product.base_price_paisa = schema.base_price_paisa

    if schema.is_published is not None:
        product.is_published = schema.is_published

    if schema.is_active is not None:
        product.is_active = schema.is_active

    if schema.bargaining_enabled is not None:
        product.bargaining_enabled = schema.bargaining_enabled

    if schema.variants is not None and schema.stock_quantity is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Send stock either per variant or as 'stock_quantity', not both.",
        )

    if schema.variants is not None:
        await _sync_variants(db, product, schema)
    else:
        default = next((v for v in product.variants if v.is_default), None)
        if schema.stock_quantity is not None:
            if default is None or product.has_variants:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="This product has variants; update stock on each variant instead.",
                )
            default.stock_quantity = schema.stock_quantity
        if default is not None and schema.base_price_paisa is not None:
            default.price_paisa = schema.base_price_paisa
        if schema.min_bargain_price_paisa is not None:
            if default is None or product.has_variants:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="This product has variants; set the bargaining minimum on each variant instead.",
                )
            default.min_bargain_price_paisa = schema.min_bargain_price_paisa or None
        if schema.auto_bargain_allowance_paisa is not None:
            if default is None or product.has_variants:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="This product has variants; set the automatic bargain allowance on each variant instead.",
                )
            default.auto_bargain_allowance_paisa = schema.auto_bargain_allowance_paisa or None
    if schema.variants is not None and schema.min_bargain_price_paisa is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Send the bargaining minimum per variant when sending 'variants'.",
        )
    await db.flush()
    _check_bargain_floors(product)

    # Replace images if provided
    if schema.images is not None:
        product.images.clear()
        for img_data in schema.images:
            image = ProductImage(
                product_id=product.id,
                image_url=img_data.image_url,
                alt_text=img_data.alt_text,
                display_order=img_data.display_order,
                is_primary=img_data.is_primary,
            )
            product.images.append(image)

    await db.commit()
    if schema.images is not None:
        await _index_image_vector(db, product.id)
    return await get_product_by_id(db, product.id)


async def delete_seller_product(
    db: AsyncSession,
    seller: SellerProfile,
    product_id: uuid.UUID,
) -> None:
    """Delete a product owned by the seller.

    Enforces ownership boundary: returns 403 or 404 if not owned.
    """
    product = await get_product_by_id(db, product_id)
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product {product_id} not found.",
        )

    if product.seller_id != seller.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to delete this product.",
        )

    if await _has_order_history(db, product_id=product.id):
        # Past orders must keep pointing at this product, so hide it instead (audit H-6).
        product.is_active = False
        product.is_published = False
        for variant in product.variants:
            variant.is_active = False
        await db.execute(delete(CartItem).where(CartItem.product_id == product.id))
    else:
        await db.delete(product)
    await db.commit()


async def _has_order_history(
    db: AsyncSession,
    product_id: Optional[uuid.UUID] = None,
    variant_id: Optional[uuid.UUID] = None,
) -> bool:
    stmt = select(OrderItem.id).limit(1)
    if product_id is not None:
        stmt = stmt.where(OrderItem.product_id == product_id)
    if variant_id is not None:
        stmt = stmt.where(OrderItem.variant_id == variant_id)
    return (await db.execute(stmt)).first() is not None


def _check_bargain_floors_new(schema: ProductCreateRequest) -> None:
    floor = schema.min_bargain_price_paisa
    if floor is not None and floor >= schema.base_price_paisa:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="min_bargain_price_paisa must be lower than the product price.",
        )


def _check_bargain_floors(product: Product) -> None:
    """A bargaining minimum must stay below the variant's current price (also after price changes)."""
    for variant in product.variants:
        floor = variant.min_bargain_price_paisa
        if floor is not None and floor >= variant.price_paisa:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"The bargaining minimum of variant '{variant.sku}' must be lower than its price "
                f"({variant.price_paisa} paisa). Lower or remove the minimum.",
            )


async def _sync_variants(db: AsyncSession, product: Product, schema: ProductUpdateRequest) -> None:
    """Reconcile variants by SKU instead of deleting and recreating them (audit H-6).

    Existing SKUs are updated in place, new SKUs are created, and SKUs left out are
    deleted — or only deactivated when past orders reference them. An empty list
    turns the product back into a single default variant.
    """
    incoming = {v.sku: v for v in schema.variants}
    await _assert_skus_free(db, [v.sku for v in schema.variants], product.id)
    existing = {v.sku: v for v in product.variants}

    if not incoming:
        default = next((v for v in product.variants if v.is_default), None)
        if default is None:
            default = ProductVariant(
                product_id=product.id,
                sku=_default_sku(product.id),
                title="Standard",
                price_paisa=product.base_price_paisa,
                stock_quantity=0,
                is_default=True,
            )
            db.add(default)
        default.is_active = True
        default.price_paisa = schema.base_price_paisa if schema.base_price_paisa is not None else product.base_price_paisa

    for sku, data in incoming.items():
        variant = existing.get(sku)
        if variant is None:
            db.add(
                ProductVariant(
                    product_id=product.id,
                    sku=sku,
                    title=data.title,
                    price_paisa=data.price_paisa,
                    stock_quantity=data.stock_quantity,
                    is_active=data.is_active,
                    min_bargain_price_paisa=data.min_bargain_price_paisa,
                    auto_bargain_allowance_paisa=data.auto_bargain_allowance_paisa,
                )
            )
        else:
            variant.title = data.title
            variant.price_paisa = data.price_paisa
            variant.stock_quantity = data.stock_quantity
            variant.is_active = data.is_active
            variant.is_default = False
            variant.min_bargain_price_paisa = data.min_bargain_price_paisa
            variant.auto_bargain_allowance_paisa = data.auto_bargain_allowance_paisa

    for sku, variant in existing.items():
        if sku in incoming or (not incoming and variant.is_default):
            continue
        if await _has_order_history(db, variant_id=variant.id):
            variant.is_active = False
        else:
            await db.execute(delete(CartItem).where(CartItem.variant_id == variant.id))
            await db.delete(variant)

    product.has_variants = bool(incoming)
    await db.flush()


PUBLIC_SELLER_STATUS = "verified"


def seller_is_public(seller: Optional[SellerProfile]) -> bool:
    """Only verified sellers are visible or purchasable (audit H-7)."""
    return seller is not None and seller.verification_status == PUBLIC_SELLER_STATUS


def ensure_purchasable(product: Optional[Product]) -> Product:
    """404 unless the product is active, published and sold by a verified seller."""
    if (
        product is None
        or not product.is_active
        or not product.is_published
        or not seller_is_public(product.seller_profile)
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    return product


async def resolve_variant(
    db: AsyncSession,
    product: Product,
    variant_id: Optional[uuid.UUID],
) -> ProductVariant:
    """Return the active variant a buyer is acting on.

    Without ``variant_id`` the product's default variant is used; a product with
    seller-defined variants requires the buyer to choose one.
    """
    if variant_id is not None:
        variant = (
            await db.execute(
                select(ProductVariant).where(
                    ProductVariant.id == variant_id,
                    ProductVariant.product_id == product.id,
                    ProductVariant.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if variant is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Product variant {variant_id} not found.")
        return variant
    active = (
        await db.execute(
            select(ProductVariant).where(ProductVariant.product_id == product.id, ProductVariant.is_active.is_(True))
        )
    ).scalars().all()
    default = next((v for v in active if v.is_default), None)
    if default is not None and len(active) == 1:
        return default
    if not active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This product is currently unavailable.")
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Please choose a variant for this product.")
