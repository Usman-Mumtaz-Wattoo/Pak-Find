"""Customer Order Dispute and Administrative Mediation Domain Services."""

from __future__ import annotations

import uuid
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.dispute import DisputeMessage, OrderDispute
from app.models.order import Order
from app.models.payment import PaymentTransaction
from app.models.seller import SellerProfile
from app.models.settlement import PlatformCommission
from app.models.user import User
from app.schemas.dispute import DisputeCreateRequest, DisputeMessageCreate, DisputeResolveRequest
from app.services import notification_service, order_service, refund_service

VALID_DISPUTE_REASONS = {
    "item_not_received",
    "damaged_item",
    "wrong_item",
    "not_as_described",
}

# Roadmap F allows disputes on paid, shipped or delivered orders. A COD order that is
# only "confirmed" has neither shipped nor been paid for, so it is cancelled instead.
DISPUTABLE_ORDER_STATUSES = ("paid", "processing", "shipped", "out_for_delivery", "ready_for_pickup", "delivered")
FREEZABLE_COMMISSION_STATUSES = ("pending", "receivable")

VALID_RESOLUTION_ACTIONS = {
    "refund_buyer",
    "partial_refund",
    "payout_seller",
}
CLOSED_DISPUTE_STATUSES = ("resolved_buyer_refund", "resolved_partial_refund", "resolved_seller_payout", "closed")


def _is_user_admin(user: User) -> bool:
    """Check if the user holds the admin role."""
    return any(getattr(r, "name", "") == "admin" for r in getattr(user, "roles", []))


async def create_dispute(
    db: AsyncSession,
    buyer: User,
    schema: DisputeCreateRequest,
) -> OrderDispute:
    """File a formal dispute against an order, freezing escrow funds."""
    if schema.reason not in VALID_DISPUTE_REASONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid dispute reason. Allowed reasons: {sorted(list(VALID_DISPUTE_REASONS))}",
        )

    # 1. Fetch order
    stmt = (
        select(Order)
        .options(selectinload(Order.seller).selectinload(SellerProfile.user))
        .where(Order.id == schema.order_id)
    )
    res = await db.execute(stmt)
    order = res.scalars().first()
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found.",
        )

    # 2. Check ownership
    if order.buyer_id != buyer.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only file disputes for orders placed from your account.",
        )

    # 3. Check order fulfillment status
    if order.status not in DISPUTABLE_ORDER_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot dispute order with status '{order.status}'. Must be paid or delivered.",
        )

    # 4. Check for duplicate active dispute
    dup_stmt = select(OrderDispute).where(OrderDispute.order_id == order.id)
    dup_res = await db.execute(dup_stmt)
    if dup_res.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A dispute has already been filed for this order.",
        )

    # 5. Freeze escrow settlement commission
    comm_stmt = select(PlatformCommission).where(PlatformCommission.order_id == order.id)
    comm_res = await db.execute(comm_stmt)
    commission = comm_res.scalars().first()
    if commission and commission.status in FREEZABLE_COMMISSION_STATUSES:
        commission.status = "disputed"

    # 6. Instantiate dispute
    dispute = OrderDispute(
        order_id=order.id,
        buyer_id=buyer.id,
        seller_id=order.seller_id,
        reason=schema.reason,
        description=schema.description,
        status="open",
    )
    db.add(dispute)
    await db.flush()

    # 7. Append initial message thread entry
    initial_msg = DisputeMessage(
        dispute_id=dispute.id,
        sender_id=buyer.id,
        message_body=schema.description,
    )
    db.add(initial_msg)

    # 8. Notify seller if vendor user exists
    if order.seller and hasattr(order.seller, "user_id"):
        await notification_service.create_notification(
            db=db,
            user_id=order.seller.user_id,
            title="Dispute Filed",
            message=f"Buyer filed a dispute for order #{order.order_number}: {schema.reason}",
            notification_type="dispute_update",
            reference_id=str(dispute.id),
        )

    await db.commit()
    await db.refresh(dispute)
    return dispute


async def add_dispute_message(
    db: AsyncSession,
    dispute_id: uuid.UUID,
    sender: User,
    schema: DisputeMessageCreate,
) -> DisputeMessage:
    """Append a response message to a dispute case from buyer, seller, or admin."""
    stmt = (
        select(OrderDispute)
        .options(
            selectinload(OrderDispute.seller),
            selectinload(OrderDispute.messages),
        )
        .where(OrderDispute.id == dispute_id)
    )
    res = await db.execute(stmt)
    dispute = res.scalars().first()
    if not dispute:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dispute case not found.",
        )

    if dispute.status in CLOSED_DISPUTE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot add messages to a closed or resolved dispute.",
        )

    # Validate participation rights
    is_buyer = dispute.buyer_id == sender.id
    is_seller = dispute.seller and dispute.seller.user_id == sender.id
    is_admin = _is_user_admin(sender)

    if not (is_buyer or is_seller or is_admin):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to participate in this dispute thread.",
        )

    # Update dispute status to under_review if currently open
    if dispute.status == "open" and (is_seller or is_admin):
        dispute.status = "under_review"

    message = DisputeMessage(
        dispute_id=dispute.id,
        sender_id=sender.id,
        message_body=schema.message_body,
    )
    db.add(message)

    # Notify counter-party
    recipient_id: Optional[uuid.UUID] = None
    if is_buyer and dispute.seller:
        recipient_id = dispute.seller.user_id
    elif is_seller:
        recipient_id = dispute.buyer_id

    if recipient_id:
        await notification_service.create_notification(
            db=db,
            user_id=recipient_id,
            title="New Dispute Message",
            message=f"New response received on dispute case #{str(dispute.id)[:8]}",
            notification_type="dispute_update",
            reference_id=str(dispute.id),
        )

    await db.commit()
    await db.refresh(message)
    return message


async def resolve_dispute(
    db: AsyncSession,
    dispute_id: uuid.UUID,
    admin_user: User,
    schema: DisputeResolveRequest,
) -> OrderDispute:
    """Admin-only decision engine resolving dispute and executing financial balance actions."""
    if schema.resolution_action not in VALID_RESOLUTION_ACTIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid resolution action: '{schema.resolution_action}'. Must be one of: {sorted(list(VALID_RESOLUTION_ACTIONS))}",
        )

    # Row locks: two admins resolving the same dispute cannot both apply money changes.
    stmt = select(OrderDispute).where(OrderDispute.id == dispute_id).with_for_update()
    res = await db.execute(stmt)
    dispute = res.scalars().first()
    if not dispute:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dispute case not found.",
        )
    await db.refresh(dispute, attribute_names=["order", "seller", "messages"])

    if dispute.status in CLOSED_DISPUTE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dispute has already been resolved.",
        )
    if dispute.order is not None:
        await order_service.lock_order(db, dispute.order_id)

    # Commission and payment handling
    comm_stmt = select(PlatformCommission).where(PlatformCommission.order_id == dispute.order_id).with_for_update()
    comm_res = await db.execute(comm_stmt)
    commission = comm_res.scalars().first()

    tx_stmt = select(PaymentTransaction).where(PaymentTransaction.order_id == dispute.order_id)
    tx_res = await db.execute(tx_stmt)
    transaction = tx_res.scalars().first()

    if schema.resolution_action == "refund_buyer":
        dispute.status = "resolved_buyer_refund"
        order = dispute.order
        if order is not None and order.status != "cancelled":
            # Goods may already be with the buyer, so stock is not restored here.
            order_service.record_status_change(
                db, order, "cancelled", admin_user.id, note="Dispute resolved: refund to buyer"
            )
        if order is not None:
            # No payment provider can issue refunds, so nothing is marked "refunded"
            # until an admin records the refund payment evidence (D-Refund).
            # Collected money becomes a Refund owed; uncollected payment is voided.
            if order.payment_status == "collected":
                await refund_service.create_refund(
                    db, order=order, dispute_id=dispute.id, admin=admin_user, kind="full", amount_paisa=None,
                    reason=schema.resolution_notes, commission=commission,
                )
            elif order.payment_status == "pending":
                order.payment_status = "voided"
        if transaction and transaction.status == "pending":
            transaction.status = "voided"
        # A commission the seller already paid to PakFind stays recorded as paid;
        # the refund created a separate credit adjustment for it (D-Refund).
        if commission and commission.status != "paid_to_platform":
            commission.status = "cancelled"

        # Notification alerts
        await notification_service.create_notification(
            db=db,
            user_id=dispute.buyer_id,
            title="Dispute Resolved in Your Favour",
            message=(
                f"Your dispute for order #{dispute.order.order_number if dispute.order else ''} was resolved in your favour. "
                + (
                    "A refund of the cash you paid is due; PakFind has not transferred any money."
                    if dispute.order is not None and dispute.order.payment_status == "refund_due"
                    else "No payment was collected, so no refund is needed."
                )
            ),
            notification_type="dispute_update",
            reference_id=str(dispute.id),
        )
        if dispute.seller:
            await notification_service.create_notification(
                db=db,
                user_id=dispute.seller.user_id,
                title="Dispute Resolved — Refund to Buyer",
                message=f"Dispute for order #{dispute.order.order_number if dispute.order else ''} was resolved with a buyer refund.",
                notification_type="dispute_update",
                reference_id=str(dispute.id),
            )

    elif schema.resolution_action == "partial_refund":
        order = dispute.order
        if order is None or order.payment_method != "cod":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Partial refunds are supported for Cash-on-Delivery orders only.",
            )
        if commission is not None and commission.status == "disputed":
            commission.status = "receivable"  # the sale stands; the refund credit reduces what is owed
        await refund_service.create_refund(
            db, order=order, dispute_id=dispute.id, admin=admin_user, kind="partial",
            amount_paisa=schema.refund_amount_paisa, reason=schema.resolution_notes, commission=commission,
        )
        dispute.status = "resolved_partial_refund"
        await notification_service.create_notification(
            db=db,
            user_id=dispute.buyer_id,
            title="Dispute Resolved — Partial Refund",
            message=f"A partial refund of {schema.refund_amount_paisa / 100:,.2f} PKR is due for order "
            f"#{order.order_number}. PakFind has not transferred any money yet.",
            notification_type="dispute_update",
            reference_id=str(dispute.id),
        )
        if dispute.seller:
            await notification_service.create_notification(
                db=db,
                user_id=dispute.seller.user_id,
                title="Dispute Resolved — Partial Refund",
                message=f"The dispute for order #{order.order_number} was resolved with a partial refund of "
                f"{schema.refund_amount_paisa / 100:,.2f} PKR to the buyer.",
                notification_type="dispute_update",
                reference_id=str(dispute.id),
            )

    elif schema.resolution_action == "payout_seller":
        dispute.status = "resolved_seller_payout"
        # Unfreeze the commission: COD commissions are receivables owed by the seller.
        if commission and commission.status == "disputed":
            is_cod = dispute.order is not None and dispute.order.payment_method == "cod"
            commission.status = "receivable" if is_cod else "pending"

        # Notification alerts
        await notification_service.create_notification(
            db=db,
            user_id=dispute.buyer_id,
            title="Dispute Resolved — Seller Payout",
            message=f"Your dispute for order #{dispute.order.order_number if dispute.order else ''} was resolved in favor of the seller.",
            notification_type="dispute_update",
            reference_id=str(dispute.id),
        )
        if dispute.seller:
            await notification_service.create_notification(
                db=db,
                user_id=dispute.seller.user_id,
                title="Dispute Resolved in Your Favour",
                message=f"The dispute for order #{dispute.order.order_number if dispute.order else ''} was resolved in your favour.",
                notification_type="dispute_update",
                reference_id=str(dispute.id),
            )

    dispute.resolution_notes = schema.resolution_notes
    dispute.resolved_by_id = admin_user.id

    await db.commit()
    await db.refresh(dispute)
    return dispute


async def get_dispute_for_user(db: AsyncSession, dispute_id: uuid.UUID, user: User) -> OrderDispute:
    """Dispute with messages, visible to its buyer, its seller and admins only."""
    dispute = (
        await db.execute(
            select(OrderDispute)
            .where(OrderDispute.id == dispute_id)
            .options(selectinload(OrderDispute.messages), selectinload(OrderDispute.seller))
        )
    ).scalar_one_or_none()
    allowed = dispute is not None and (
        dispute.buyer_id == user.id
        or (dispute.seller is not None and dispute.seller.user_id == user.id)
        or _is_user_admin(user)
    )
    if not allowed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dispute case not found.")
    return dispute


async def list_user_disputes(
    db: AsyncSession,
    user: User,
    limit: int = 50,
    offset: int = 0,
) -> List[OrderDispute]:
    """List disputes filed by or raised against the authenticated user."""
    # Check if user has an associated seller profile
    seller_stmt = select(SellerProfile.id).where(SellerProfile.user_id == user.id)
    seller_res = await db.execute(seller_stmt)
    seller_id = seller_res.scalar_one_or_none()

    criteria = [OrderDispute.buyer_id == user.id]
    if seller_id is not None:
        criteria.append(OrderDispute.seller_id == seller_id)

    stmt = (
        select(OrderDispute)
        .options(selectinload(OrderDispute.messages))
        .where(or_(*criteria))
        .order_by(OrderDispute.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    res = await db.execute(stmt)
    return list(res.scalars().all())


async def list_admin_disputes(
    db: AsyncSession,
    limit: int = 50,
    offset: int = 0,
) -> List[OrderDispute]:
    """Admin-only list of all open and historical customer disputes."""
    stmt = (
        select(OrderDispute)
        .options(selectinload(OrderDispute.messages))
        .order_by(OrderDispute.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    res = await db.execute(stmt)
    return list(res.scalars().all())
