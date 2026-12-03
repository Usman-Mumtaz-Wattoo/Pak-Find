"""Shopping Cart Domain Service Layer."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.bargain import BargainSession
from app.models.order import CartItem
from app.models.product import Product, ProductVariant
from app.models.user import User
from app.schemas.order import (
    CartItemCreate,
    CartItemResponse,
    CartMergeResponse,
    CartResponse,
    GuestCartIssue,
    GuestCartItemResponse,
    GuestCartLine,
    GuestCartResponse,
)
from app.schemas.limits import MAX_CART_QUANTITY
from app.services import bargain_service, product_service

BARGAIN_MAX_UNITS = 1


async def add_item_to_cart(
    db: AsyncSession,
    user: User,
    schema: CartItemCreate,
) -> CartItem:
    """Add a product variant to the user's cart, linking an accepted bargain if valid.

    Every cart line points at a concrete variant: products without seller-defined
    variants resolve to their default variant, so stock is always checked (audit H-5).
    Only products of verified sellers can be added (audit H-7).
    """
    product = (
        await db.execute(
            select(Product).where(Product.id == schema.product_id).options(selectinload(Product.seller_profile))
        )
    ).scalar_one_or_none()
    product_service.ensure_purchasable(product)
    variant = await product_service.resolve_variant(db, product, schema.variant_id)

    # Accepted, unexpired, unused bargain negotiated by this buyer for this variant
    accepted_bargain = (
        await db.execute(
            select(BargainSession)
            .where(
                BargainSession.product_id == product.id,
                BargainSession.variant_id == variant.id,
                BargainSession.buyer_id == user.id,
                BargainSession.status == "accepted",
                BargainSession.expires_at > datetime.now(timezone.utc),
            )
            .order_by(BargainSession.updated_at.desc())
        )
    ).scalars().first()

    cart_item = (
        await db.execute(
            select(CartItem).where(
                CartItem.user_id == user.id,
                CartItem.product_id == product.id,
                CartItem.variant_id == variant.id,
            )
        )
    ).scalar_one_or_none()

    new_quantity = schema.quantity + (cart_item.quantity if cart_item else 0)
    bargain_applies = accepted_bargain is not None or (
        cart_item is not None and cart_item.bargain_session_id is not None
    )
    # A negotiated price covers exactly one unit (audit C-3).
    if bargain_applies and new_quantity > BARGAIN_MAX_UNITS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"A bargained price applies to {BARGAIN_MAX_UNITS} unit only. "
            "Order additional units separately at the listed price after this order.",
        )
    if variant.stock_quantity < new_quantity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Insufficient stock (available: {variant.stock_quantity}).",
        )

    if cart_item:
        cart_item.quantity = new_quantity
        if accepted_bargain:
            cart_item.bargain_session_id = accepted_bargain.id
    else:
        cart_item = CartItem(
            user_id=user.id,
            product_id=product.id,
            variant_id=variant.id,
            bargain_session_id=accepted_bargain.id if accepted_bargain else None,
            quantity=schema.quantity,
        )
        db.add(cart_item)

    await db.commit()
    await db.refresh(cart_item)
    return cart_item


async def get_user_cart(
    db: AsyncSession,
    user_id: uuid.UUID,
) -> CartResponse:
    """Retrieve full shopping cart with dynamic price resolution."""
    stmt = (
        select(CartItem)
        .where(CartItem.user_id == user_id)
        .options(
            selectinload(CartItem.product).selectinload(Product.seller_profile),
            selectinload(CartItem.product).selectinload(Product.images),
            selectinload(CartItem.variant),
            selectinload(CartItem.bargain_session),
        )
        .order_by(CartItem.created_at.asc())
    )
    res = await db.execute(stmt)
    cart_items = res.scalars().all()

    items: list[CartItemResponse] = []
    total_amount_paisa = 0
    total_items = 0

    for item in cart_items:
        # Determine effective unit price:
        # If accepted bargain exists, use agreed price. Else variant price, else base price.
        unit_price = item.product.base_price_paisa
        if item.variant:
            unit_price = item.variant.price_paisa
        list_price = unit_price
        bargain_applied = False
        if bargain_service.is_redeemable(item.bargain_session, user_id):
            unit_price = item.bargain_session.final_agreed_price_paisa
            bargain_applied = True

        line_total = unit_price * item.quantity
        total_amount_paisa += line_total
        total_items += item.quantity

        primary_img = None
        if item.product.images:
            ordered = sorted(item.product.images, key=lambda i: (not i.is_primary, i.display_order))
            primary_img = ordered[0].image_url
        seller = item.product.seller_profile

        items.append(
            CartItemResponse(
                id=item.id,
                user_id=item.user_id,
                product_id=item.product_id,
                variant_id=item.variant_id,
                bargain_session_id=item.bargain_session_id,
                quantity=item.quantity,
                product_title=item.product.title,
                variant_title=item.variant.title if item.variant else None,
                seller_id=item.product.seller_id,
                seller_name=item.product.seller_profile.business_name if item.product.seller_profile else "",
                unit_price_paisa=unit_price,
                total_price_paisa=line_total,
                image_url=primary_img,
                created_at=item.created_at,
                product_slug=item.product.slug,
                seller_slug=seller.slug if seller else None,
                seller_city=seller.city if seller else None,
                available_stock=item.variant.stock_quantity if item.variant else None,
                bargain_applied=bargain_applied,
                list_price_paisa=list_price,
            )
        )

    return CartResponse(
        items=items,
        total_items=total_items,
        total_amount_paisa=total_amount_paisa,
    )


async def update_cart_item_quantity(
    db: AsyncSession,
    user_id: uuid.UUID,
    cart_item_id: uuid.UUID,
    quantity: int,
) -> None:
    """Set the quantity of one cart line, within stock and the one-unit bargain rule."""
    item = (
        await db.execute(
            select(CartItem)
            .where(CartItem.id == cart_item_id, CartItem.user_id == user_id)
            .options(selectinload(CartItem.variant))
        )
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Cart item {cart_item_id} not found.")
    if item.bargain_session_id is not None and quantity > BARGAIN_MAX_UNITS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"A bargained price applies to {BARGAIN_MAX_UNITS} unit only.",
        )
    if item.variant is None or not item.variant.is_active or item.variant.stock_quantity < quantity:
        available = item.variant.stock_quantity if item.variant is not None else 0
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Insufficient stock (available: {available}).")
    item.quantity = quantity
    await db.commit()


async def remove_cart_item(
    db: AsyncSession,
    user_id: uuid.UUID,
    cart_item_id: uuid.UUID,
) -> None:
    """Remove single item from user's cart."""
    stmt = select(CartItem).where(CartItem.id == cart_item_id, CartItem.user_id == user_id)
    res = await db.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Cart item {cart_item_id} not found.",
        )
    await db.delete(item)
    await db.commit()


# ---------------------------------------------------------------------------
# Guest cart: lines live in the visitor's browser. The server never trusts anything
# but product ids and quantities: prices, titles, sellers and stock come from the database.
# ---------------------------------------------------------------------------


async def _validate_guest_lines(
    db: AsyncSession, lines: list[GuestCartLine]
) -> tuple[list[tuple[Product, ProductVariant, int]], list[GuestCartIssue]]:
    """Resolve guest lines to purchasable (product, variant, quantity), merging duplicates.

    Unavailable products, products that need an option chosen and sold-out options are
    dropped with a reason; quantities above stock are reduced to what is available.
    """
    issues: list[GuestCartIssue] = []
    merged: dict[tuple[uuid.UUID, uuid.UUID], tuple[Product, ProductVariant, int]] = {}
    for line in lines:
        product = (
            await db.execute(
                select(Product)
                .where(Product.id == line.product_id)
                .options(selectinload(Product.seller_profile), selectinload(Product.images))
            )
        ).scalar_one_or_none()
        try:
            product_service.ensure_purchasable(product)
        except HTTPException:
            issues.append(GuestCartIssue(product_id=line.product_id, variant_id=line.variant_id, reason="unavailable", detail="This product is no longer available."))
            continue
        try:
            variant = await product_service.resolve_variant(db, product, line.variant_id)
        except HTTPException as exc:
            reason = "choose_variant" if exc.status_code == status.HTTP_400_BAD_REQUEST else "unavailable"
            detail = str(exc.detail) if reason == "choose_variant" else "This option is no longer available."
            issues.append(GuestCartIssue(product_id=line.product_id, variant_id=line.variant_id, reason=reason, detail=detail))
            continue
        key = (product.id, variant.id)
        quantity = min(MAX_CART_QUANTITY, line.quantity + (merged[key][2] if key in merged else 0))
        merged[key] = (product, variant, quantity)

    result: list[tuple[Product, ProductVariant, int]] = []
    for product, variant, quantity in merged.values():
        if variant.stock_quantity <= 0:
            issues.append(GuestCartIssue(product_id=product.id, variant_id=variant.id, reason="out_of_stock", detail=f"{product.title} is out of stock."))
            continue
        if quantity > variant.stock_quantity:
            issues.append(
                GuestCartIssue(
                    product_id=product.id,
                    variant_id=variant.id,
                    reason="quantity_reduced",
                    detail=f"Only {variant.stock_quantity} of {product.title} in stock; quantity reduced.",
                )
            )
            quantity = variant.stock_quantity
        result.append((product, variant, quantity))
    return result, issues


def _primary_image(product: Product) -> str | None:
    if not product.images:
        return None
    return sorted(product.images, key=lambda i: (not i.is_primary, i.display_order))[0].image_url


async def preview_guest_cart(db: AsyncSession, lines: list[GuestCartLine]) -> GuestCartResponse:
    """Price a guest cart from current data (no bargains: those need an account)."""
    valid, issues = await _validate_guest_lines(db, lines)
    items: list[GuestCartItemResponse] = []
    for product, variant, quantity in valid:
        seller = product.seller_profile
        items.append(
            GuestCartItemResponse(
                product_id=product.id,
                variant_id=variant.id,
                quantity=quantity,
                product_title=product.title,
                product_slug=product.slug,
                variant_title=variant.title,
                seller_id=product.seller_id,
                seller_name=seller.business_name if seller else "",
                seller_slug=seller.slug if seller else None,
                seller_city=seller.city if seller else None,
                unit_price_paisa=variant.price_paisa,
                list_price_paisa=variant.price_paisa,
                total_price_paisa=variant.price_paisa * quantity,
                image_url=_primary_image(product),
                available_stock=variant.stock_quantity,
            )
        )
    return GuestCartResponse(
        items=items,
        total_items=sum(i.quantity for i in items),
        total_amount_paisa=sum(i.total_price_paisa for i in items),
        issues=issues,
    )


async def merge_guest_cart(db: AsyncSession, user: User, lines: list[GuestCartLine]) -> CartMergeResponse:
    """Add a guest cart to the signed-in buyer's cart after login or sign-up.

    The same product option already in the account cart is not added twice: the line
    keeps the larger of the two quantities (so merging again, or merging a cart that
    was copied from the account, never doubles it). Lines with a negotiated price keep
    their one-unit quantity. Everything stays within stock.
    """
    valid, issues = await _validate_guest_lines(db, lines)
    for product, variant, quantity in valid:
        existing = (
            await db.execute(
                select(CartItem).where(CartItem.user_id == user.id, CartItem.product_id == product.id, CartItem.variant_id == variant.id)
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(CartItem(user_id=user.id, product_id=product.id, variant_id=variant.id, quantity=quantity))
        elif existing.bargain_session_id is None:
            existing.quantity = min(variant.stock_quantity, max(existing.quantity, quantity))
    await db.commit()
    return CartMergeResponse(cart=await get_user_cart(db, user.id), issues=issues)

