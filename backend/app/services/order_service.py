"""Multi-Vendor Order Management Domain Service Layer."""

from __future__ import annotations

import secrets
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, FrozenSet, List, Optional, Sequence

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.bargain import BargainSession
from app.models.order import CartItem, CodCollection, Order, OrderItem, OrderStatusHistory
from app.models.delivery import DeliveryConfirmation
from app.models.payment import PaymentTransaction
from app.models.product import Product, ProductVariant
from app.models.seller import SellerDeliveryZone, SellerProfile
from app.models.settlement import PlatformCommission
from app.models.user import User
from app.schemas.order import CheckoutRequest, CodCollectionRequest, OrderStatusUpdateRequest
from app.services import bargain_service, notification_service, product_service

# ---------------------------------------------------------------------------
# Order lifecycle (audit C-4)
#
#   pending_payment ──(payment service)──▶ confirmed (COD) ─┐
#                    ──(online provider)──▶ paid ───────────┴─▶ processing ─┬▶ shipped ──▶ out_for_delivery ─┬▶ delivered
#                                                                           └▶ ready_for_pickup (pickup) ────┘
#   cancellation is possible from every state before "shipped"/"ready_for_pickup".
#   The buyer's delivery code exists only from out_for_delivery / ready_for_pickup
#   (owner decision D-OTP, 2026-11-10); "delivered" needs that code or an admin override.
#
# Order status tracks fulfilment only. Whether money was received is tracked
# separately in Order.payment_status (owner decision, 2026-11-10): a COD order stays
# payment_status="pending" until cash collection is explicitly recorded.
# "confirmed"/"paid" are set only by the payment service. Sellers/admins drive
# fulfilment. Buyers may cancel only before the seller starts processing.
# ---------------------------------------------------------------------------
FULFILMENT_TRANSITIONS: Dict[str, FrozenSet[str]] = {
    "pending_payment": frozenset({"cancelled"}),
    "confirmed": frozenset({"processing", "cancelled"}),
    "paid": frozenset({"processing", "cancelled"}),
    "processing": frozenset({"shipped", "ready_for_pickup", "cancelled"}),
    "shipped": frozenset({"out_for_delivery"}),
    "out_for_delivery": frozenset({"delivered"}),  # only via delivery_service (buyer code or admin override)
    "ready_for_pickup": frozenset({"delivered"}),  # only via delivery_service
    "delivered": frozenset(),
    "cancelled": frozenset(),
}
BUYER_CANCELLABLE = frozenset({"pending_payment", "confirmed", "paid"})
# Statuses in which the buyer's one-time delivery code may exist / be used.
HANDOVER_STATUSES = frozenset({"out_for_delivery", "ready_for_pickup"})
DELIVERY_ONLY_STATUSES = frozenset({"shipped", "out_for_delivery"})
PICKUP_ONLY_STATUSES = frozenset({"ready_for_pickup"})
COD_COLLECTABLE = frozenset({"delivered"})


def _generate_order_number() -> str:
    """Generate order reference format: PAK-YYYYMMDD-XXXX."""
    date_str = datetime.now(timezone.utc).strftime("%Y%m%d")
    random_hex = secrets.token_hex(3).upper()
    return f"PAK-{date_str}-{random_hex}"


def record_status_change(
    db: AsyncSession,
    order: Order,
    new_status: str,
    actor_id: Optional[uuid.UUID],
    note: Optional[str] = None,
) -> None:
    """Apply a status change to ``order`` and append it to the history (caller commits)."""
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=order.status if order.status != new_status else None,
            to_status=new_status,
            changed_by_id=actor_id,
            note=note,
        )
    )
    order.status = new_status
    now = datetime.now(timezone.utc)
    if new_status == "delivered":
        order.delivered_at = now
    elif new_status == "cancelled":
        order.cancelled_at = now


async def _reserve_variant_stock(db: AsyncSession, variant_id: uuid.UUID, quantity: int) -> bool:
    """Atomically decrement stock only if enough remains (audit C-6).

    The conditional UPDATE takes a row lock, so a concurrent checkout for the same
    variant waits and then re-evaluates ``stock_quantity >= quantity``.
    """
    result = await db.execute(
        update(ProductVariant)
        .where(
            ProductVariant.id == variant_id,
            ProductVariant.is_active.is_(True),
            ProductVariant.stock_quantity >= quantity,
        )
        .values(stock_quantity=ProductVariant.stock_quantity - quantity)
        .returning(ProductVariant.id)
        .execution_options(synchronize_session=False)
    )
    return result.scalar_one_or_none() is not None


async def _redeem_bargain(db: AsyncSession, session_id: uuid.UUID) -> bool:
    """Atomically mark an accepted bargain as used; False if already used or expired."""
    result = await db.execute(
        update(BargainSession)
        .where(
            BargainSession.id == session_id,
            BargainSession.status == "accepted",
            BargainSession.expires_at > datetime.now(timezone.utc),
        )
        .values(status="used")
        .returning(BargainSession.id)
        .execution_options(synchronize_session=False)
    )
    return result.scalar_one_or_none() is not None


async def checkout_cart(
    db: AsyncSession,
    buyer: User,
    schema: CheckoutRequest,
) -> List[Order]:
    """Convert the buyer's cart into one order per seller inside a single transaction.

    Any failure (stock, inactive product) raises before commit, so nothing is
    persisted: no orders, no stock change, and the cart stays intact.
    """
    cart_stmt = (
        select(CartItem)
        .where(CartItem.user_id == buyer.id)
        .options(
            selectinload(CartItem.product).selectinload(Product.seller_profile),
            selectinload(CartItem.variant),
            selectinload(CartItem.bargain_session),
        )
    )
    cart_items = (await db.execute(cart_stmt)).scalars().all()
    if not cart_items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your shopping cart is empty.",
        )

    seller_groups: Dict[uuid.UUID, List[CartItem]] = defaultdict(list)
    for item in cart_items:
        seller_groups[item.product.seller_id].append(item)

    created_orders: List[Order] = []

    for seller_id, items in seller_groups.items():
        subtotal_paisa = 0
        order_line_items: list[tuple[CartItem, int]] = []

        for item in items:
            product = item.product
            if (
                not product.is_active
                or not product.is_published
                or not product_service.seller_is_public(product.seller_profile)
                or item.variant is None
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"'{product.title}' is no longer available. Remove it from your cart to continue.",
                )

            # Every line has a concrete variant (default variant for simple products),
            # so stock is always reserved atomically (audit C-6, H-5).
            unit_price = item.variant.price_paisa
            if not await _reserve_variant_stock(db, item.variant.id, item.quantity):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Insufficient stock for '{product.title} - {item.variant.title}'.",
                )

            if bargain_service.is_redeemable(item.bargain_session, buyer.id) and item.quantity <= 1:
                if await _redeem_bargain(db, item.bargain_session.id):
                    unit_price = item.bargain_session.final_agreed_price_paisa

            line_total = unit_price * item.quantity
            subtotal_paisa += line_total
            order_line_items.append((item, unit_price))

        seller_profile = items[0].product.seller_profile
        if schema.fulfilment_method == "pickup":
            # Pickup only from storefronts that enabled it with an address (decision D-8).
            if not (seller_profile and seller_profile.pickup_enabled and seller_profile.pickup_address):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"'{seller_profile.business_name if seller_profile else 'This seller'}' does not offer pickup.",
                )
            delivery_fee_paisa = 0  # no delivery takes place
        else:
            city = schema.shipping_city.strip().lower()
            area = schema.shipping_area.strip().lower()
            matched_zone = (
                await db.execute(
                    select(SellerDeliveryZone).where(
                        SellerDeliveryZone.seller_id == seller_id,
                        func.lower(func.trim(SellerDeliveryZone.city)) == city,
                        func.lower(func.trim(SellerDeliveryZone.area_name)) == area,
                    )
                )
            ).scalars().first()
            if matched_zone is None:
                # Never invent a zero delivery fee for an area the seller does not serve
                # (decision D-8, audit H-9/M-13).
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"'{seller_profile.business_name if seller_profile else 'This seller'}' does not deliver to "
                        f"{schema.shipping_area}, {schema.shipping_city}."
                        + (" Pickup is available." if seller_profile and seller_profile.pickup_enabled else "")
                    ),
                )
            delivery_fee_paisa = matched_zone.delivery_fee_paisa

        order = Order(
            order_number=_generate_order_number(),
            buyer_id=buyer.id,
            seller_id=seller_id,
            status="pending_payment",
            subtotal_paisa=subtotal_paisa,
            delivery_fee_paisa=delivery_fee_paisa,
            total_amount_paisa=subtotal_paisa + delivery_fee_paisa,
            fulfilment_method=schema.fulfilment_method,
            shipping_city=schema.shipping_city if schema.fulfilment_method == "delivery" else None,
            shipping_area=schema.shipping_area if schema.fulfilment_method == "delivery" else None,
            shipping_address=schema.shipping_address if schema.fulfilment_method == "delivery" else None,
            contact_phone=schema.contact_phone,
        )
        db.add(order)
        await db.flush()
        db.add(OrderStatusHistory(order_id=order.id, from_status=None, to_status="pending_payment", changed_by_id=buyer.id))
        if seller_profile is not None:
            await notification_service.create_notification(
                db,
                user_id=seller_profile.user_id,
                title="New order received",
                message=f"Order #{order.order_number} was placed. It is waiting for the buyer to choose a payment method.",
                notification_type="order_update",
                reference_id=str(order.id),
            )

        for cart_item, unit_price in order_line_items:
            db.add(
                OrderItem(
                    order_id=order.id,
                    product_id=cart_item.product_id,
                    variant_id=cart_item.variant_id,
                    unit_price_paisa=unit_price,
                    quantity=cart_item.quantity,
                    total_price_paisa=unit_price * cart_item.quantity,
                    product_title_snapshot=cart_item.product.title,
                    variant_title_snapshot=cart_item.variant.title if cart_item.variant else None,
                    product_slug_snapshot=cart_item.product.slug,
                    seller_name_snapshot=seller_profile.business_name if seller_profile else None,
                    agreed_unit_price_paisa=unit_price,
                )
            )
        created_orders.append(order)

    for item in cart_items:
        await db.delete(item)

    await db.commit()

    return [await get_order_by_id(db, o.id) for o in created_orders]


async def get_order_by_id(
    db: AsyncSession,
    order_id: uuid.UUID,
) -> Order:
    """Fetch order by ID with line items and product titles."""
    stmt = (
        select(Order)
        .where(Order.id == order_id)
        .options(
            selectinload(Order.items).selectinload(OrderItem.product),
            selectinload(Order.items).selectinload(OrderItem.variant),
            selectinload(Order.seller),
            selectinload(Order.buyer),
        )
        .execution_options(populate_existing=True)
    )
    order = (await db.execute(stmt)).scalar_one_or_none()
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order {order_id} not found.",
        )
    return order


async def list_buyer_orders(
    db: AsyncSession,
    buyer_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[Order]:
    """Retrieve all orders placed by the buyer."""
    stmt = (
        select(Order)
        .where(Order.buyer_id == buyer_id)
        .options(
            selectinload(Order.items).selectinload(OrderItem.product),
            selectinload(Order.items).selectinload(OrderItem.variant),
        )
        .order_by(Order.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return (await db.execute(stmt)).scalars().all()


async def list_seller_orders(
    db: AsyncSession,
    seller_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[Order]:
    """Retrieve all orders directed to a seller storefront."""
    stmt = (
        select(Order)
        .where(Order.seller_id == seller_id)
        .options(
            selectinload(Order.items).selectinload(OrderItem.product),
            selectinload(Order.items).selectinload(OrderItem.variant),
        )
        .order_by(Order.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return (await db.execute(stmt)).scalars().all()


async def lock_order(db: AsyncSession, order_id: uuid.UUID) -> Order:
    """Load an order with a row lock so concurrent status changes serialise."""
    order = (
        await db.execute(select(Order).where(Order.id == order_id).with_for_update())
    ).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Order {order_id} not found.")
    return order


async def _cancel(db: AsyncSession, order: Order, actor_id: uuid.UUID, note: Optional[str]) -> None:
    """Cancel an order: restore reserved variant stock and void any pending commission (audit H-10)."""
    items = (await db.execute(select(OrderItem).where(OrderItem.order_id == order.id))).scalars().all()
    for item in items:
        if item.variant_id is not None:
            await db.execute(
                update(ProductVariant)
                .where(ProductVariant.id == item.variant_id)
                .values(stock_quantity=ProductVariant.stock_quantity + item.quantity)
                .execution_options(synchronize_session=False)
            )
    await db.execute(
        update(PlatformCommission)
        .where(PlatformCommission.order_id == order.id, PlatformCommission.status.in_(("pending", "receivable")))
        .values(status="cancelled")
        .execution_options(synchronize_session=False)
    )
    _void_uncollected_payment(db, order)
    await db.execute(
        update(PaymentTransaction)
        .where(PaymentTransaction.order_id == order.id, PaymentTransaction.status == "pending")
        .values(status="voided")
        .execution_options(synchronize_session=False)
    )
    record_status_change(db, order, "cancelled", actor_id, note)


def _void_uncollected_payment(db: AsyncSession, order: Order) -> None:
    """On cancellation, an uncollected payment is voided; collected money becomes a refund due.

    Nothing here claims that money moved: "refund_due" means a refund is owed, not paid.
    """
    if order.payment_status == "collected":
        order.payment_status = "refund_due"
    elif order.payment_status == "pending":
        order.payment_status = "voided"


async def update_order_status(
    db: AsyncSession,
    user: User,
    order_id: uuid.UUID,
    schema: OrderStatusUpdateRequest,
) -> Order:
    """Advance fulfilment status (store owner or admin), enforcing the lifecycle."""
    order = await lock_order(db, order_id)
    seller = await db.get(SellerProfile, order.seller_id)
    is_seller = seller is not None and seller.user_id == user.id
    is_admin = any(r.name == "admin" for r in user.roles)
    if not is_seller and not is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to manage this order.",
        )

    if schema.status == "delivered":
        # Delivery needs proof (owner decision 2026-11-10): the buyer's one-time code,
        # or an audited admin override. A plain status change is not accepted.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Delivery must be confirmed with the buyer's delivery code (POST /orders/{id}/confirm-delivery).",
        )
    allowed = FULFILMENT_TRANSITIONS.get(order.status, frozenset())
    if schema.status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot change order status from '{order.status}' to '{schema.status}'.",
        )

    if schema.status in DELIVERY_ONLY_STATUSES and order.fulfilment_method != "delivery":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This is a pickup order; use 'ready_for_pickup' instead of shipping statuses.",
        )
    if schema.status in PICKUP_ONLY_STATUSES and order.fulfilment_method != "pickup":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="'ready_for_pickup' applies to pickup orders only.",
        )

    if schema.status == "cancelled":
        await _cancel(db, order, user.id, "Cancelled by seller" if is_seller else "Cancelled by admin")
    else:
        record_status_change(db, order, schema.status, user.id)
    message = f"Your order #{order.order_number} is now '{schema.status}'."
    if schema.status in HANDOVER_STATUSES:
        message += " Open the order in the app to get your delivery code and share it only at handover."
    await notification_service.create_notification(
        db,
        user_id=order.buyer_id,
        title=f"Order {schema.status}",
        message=message,
        notification_type="order_update",
        reference_id=str(order.id),
    )

    await db.commit()
    return await get_order_by_id(db, order_id)


async def cancel_order_as_buyer(
    db: AsyncSession,
    buyer: User,
    order_id: uuid.UUID,
) -> Order:
    """Let the buyer cancel their own order before the seller starts processing it."""
    order = await lock_order(db, order_id)
    if order.buyer_id != buyer.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Order {order_id} not found.")
    if order.status not in BUYER_CANCELLABLE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Orders with status '{order.status}' can no longer be cancelled by the buyer.",
        )
    await _cancel(db, order, buyer.id, "Cancelled by buyer")
    seller = await db.get(SellerProfile, order.seller_id)
    if seller is not None:
        await notification_service.create_notification(
            db,
            user_id=seller.user_id,
            title="Order cancelled by buyer",
            message=f"The buyer cancelled order #{order.order_number}. Reserved stock was released.",
            notification_type="order_update",
            reference_id=str(order.id),
        )
    await db.commit()
    return await get_order_by_id(db, order_id)


async def record_cod_collection(
    db: AsyncSession,
    user: User,
    order_id: uuid.UUID,
    schema: CodCollectionRequest,
) -> Order:
    """Record that the buyer's cash was collected for a Cash-on-Delivery order.

    Only the order's seller or an admin may record it, only once, only for the full
    order total, and only after delivery has been confirmed. This is the single point
    where a COD order's payment_status becomes "collected"; the seller's commission
    then becomes a receivable owed to PakFind (PakFind itself never held the cash).
    """
    order = await lock_order(db, order_id)
    seller = await db.get(SellerProfile, order.seller_id)
    is_seller = seller is not None and seller.user_id == user.id
    is_admin = any(r.name == "admin" for r in user.roles)
    if not is_seller and not is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have permission to manage this order.")
    if order.payment_method != "cod":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This order is not a Cash-on-Delivery order.")
    if order.payment_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Payment is already '{order.payment_status}' for this order.",
        )
    confirmation = (
        await db.execute(select(DeliveryConfirmation).where(DeliveryConfirmation.order_id == order.id))
    ).scalar_one_or_none()
    if order.status not in COD_COLLECTABLE or confirmation is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cash can only be recorded after delivery is confirmed (current: '{order.status}').",
        )
    if schema.amount_paisa != order.total_amount_paisa:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Collected amount must equal the order total of {order.total_amount_paisa} paisa.",
        )
    now = datetime.now(timezone.utc)
    collected_at = schema.collected_at or now
    if collected_at.tzinfo is None:
        collected_at = collected_at.replace(tzinfo=timezone.utc)
    if collected_at > now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Collection time cannot be in the future.")

    db.add(
        CodCollection(
            order_id=order.id,
            amount_paisa=schema.amount_paisa,
            collected_at=collected_at,
            recorded_by_id=user.id,
            recorded_by_role="seller" if is_seller else "admin",
            delivery_confirmation_id=confirmation.id,
            note=schema.note,
        )
    )
    order.payment_status = "collected"
    order.payment_collected_at = collected_at
    await db.execute(
        update(PaymentTransaction)
        .where(PaymentTransaction.order_id == order.id, PaymentTransaction.status == "pending")
        .values(status="collected")
        .execution_options(synchronize_session=False)
    )
    from app.services import settlement_service  # local import avoids a cycle

    await settlement_service.calculate_and_record_commission(db, order, commit=False)
    await notification_service.create_notification(
        db,
        user_id=order.buyer_id,
        title="Cash payment recorded",
        message=f"Cash payment of {schema.amount_paisa / 100:,.2f} PKR was recorded for order #{order.order_number}.",
        notification_type="payment_update",
        reference_id=str(order.id),
    )
    await db.commit()
    return await get_order_by_id(db, order_id)
