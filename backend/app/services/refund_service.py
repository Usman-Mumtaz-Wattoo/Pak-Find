"""Refunds after approved disputes and commission credit adjustments (owner decision D-Refund).

Rules implemented (2026-11-10):
* A refund is created only by an admin dispute resolution, and only for money that
  was actually collected (payment_status "collected"). Uncollected COD payment is
  voided instead; nothing is owed.
* Full refund: the whole order total. Partial refund: 0 < amount < order total.
  Only one dispute exists per order, so at most one refund per order today; the
  arithmetic still accounts for earlier refunds.
* The refund is "due" until an admin records how it was paid (method, reference,
  date). Only then is it "paid" and the order payment_status "refunded" /
  "partially_refunded". PakFind does not move the money itself.
* Commission after a refund = 5% of (order subtotal - total refunded), floored at 0.
  The difference to what was already charged becomes a CommissionAdjustment credit
  (kind "refund_credit"). Original commission and payment rows are never edited
  for this; a credit offsets future outstanding commission.
* If the commission was never paid and the refund is full, the commission is
  cancelled (as before) and no credit is needed.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order
from app.models.refund import CommissionAdjustment, CommissionCreditApplication, Refund
from app.models.seller import SellerProfile
from app.models.settlement import PlatformCommission
from app.models.user import User
from app.services import audit_service, notification_service
from app.services.settlement_service import COMMISSION_RATE_PERCENT

PAID_COMMISSION = "paid_to_platform"


async def refunded_total(db: AsyncSession, order_id: uuid.UUID) -> int:
    total = await db.scalar(select(func.coalesce(func.sum(Refund.amount_paisa), 0)).where(Refund.order_id == order_id))
    return int(total or 0)


async def credited_total(db: AsyncSession, commission_id: uuid.UUID) -> int:
    total = await db.scalar(
        select(func.coalesce(func.sum(CommissionAdjustment.amount_paisa), 0)).where(
            CommissionAdjustment.commission_id == commission_id
        )
    )
    return int(total or 0)


def commission_after_refund(subtotal_paisa: int, refunded_paisa: int) -> int:
    return (max(0, subtotal_paisa - refunded_paisa) * COMMISSION_RATE_PERCENT) // 100


async def create_refund(
    db: AsyncSession,
    *,
    order: Order,
    dispute_id: uuid.UUID,
    admin: User,
    kind: str,
    amount_paisa: Optional[int],
    reason: str,
    commission: Optional[PlatformCommission],
) -> Optional[Refund]:
    """Record a refund owed to the buyer and any commission credit. Caller commits."""
    already = await refunded_total(db, order.id)
    refundable = order.total_amount_paisa - already
    if kind == "partial":
        if order.payment_status != "collected":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A partial refund needs collected payment (payment_status 'collected').",
            )
        if amount_paisa is None or amount_paisa <= 0 or amount_paisa >= refundable:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Partial refund must be more than 0 and less than {refundable} paisa; use refund_buyer for a full refund.",
            )
        amount = amount_paisa
    else:
        if order.payment_status != "collected":
            return None  # nothing was collected, nothing to refund (payment is voided by the caller)
        amount = refundable
        if amount <= 0:
            return None

    refund = Refund(
        order_id=order.id,
        dispute_id=dispute_id,
        kind=kind,
        amount_paisa=amount,
        status="due",
        reason=reason,
        approved_by_id=admin.id,
    )
    db.add(refund)
    await db.flush()
    order.payment_status = "refund_due" if kind == "full" else "partial_refund_due"

    if commission is not None:
        await _credit_commission(db, commission=commission, order=order, refund=refund, admin=admin, refunded=already + amount)
    audit_service.record(
        db,
        actor=admin,
        role="admin",
        action=f"refund.{kind}_approved",
        entity_type="order",
        entity_id=order.id,
        details={"refund_id": refund.id, "amount_paisa": amount, "dispute_id": dispute_id},
    )
    return refund


async def _credit_commission(
    db: AsyncSession, *, commission: PlatformCommission, order: Order, refund: Refund, admin: User, refunded: int
) -> None:
    """Credit back commission the seller no longer owes because of this refund."""
    full_refund_of_unpaid = refund.kind == "full" and commission.status != PAID_COMMISSION
    if full_refund_of_unpaid:
        return  # the caller cancels the unpaid commission; there is nothing to credit
    owed_now = commission_after_refund(commission.gross_amount_paisa, refunded)
    already_credited = await credited_total(db, commission.id)
    credit = commission.commission_amount_paisa - owed_now - already_credited
    if credit <= 0:
        return
    db.add(
        CommissionAdjustment(
            seller_id=commission.seller_id,
            commission_id=commission.id,
            refund_id=refund.id,
            kind="refund_credit",
            amount_paisa=credit,
            reason=f"{refund.kind.capitalize()} refund of {refund.amount_paisa} paisa on order {order.order_number}",
            created_by_id=admin.id,
        )
    )
    seller = await db.get(SellerProfile, commission.seller_id)
    await notification_service.create_notification(
        db,
        user_id=seller.user_id,
        title="Commission credit added",
        message=f"A commission credit of {credit / 100:,.2f} PKR was added after a refund on order "
        f"#{order.order_number}. It offsets future commission you owe.",
        notification_type="payout",
        reference_id=str(order.id),
    )


async def record_refund_payment(
    db: AsyncSession, admin: User, refund_id: uuid.UUID, *, method: str, reference: str, paid_on: datetime
) -> Refund:
    """Admin records evidence that the buyer was actually refunded."""
    refund = await db.scalar(select(Refund).where(Refund.id == refund_id).with_for_update())
    if refund is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Refund not found.")
    if refund.status != "due":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Refund payment is already recorded.")
    paid_on = paid_on if paid_on.tzinfo else paid_on.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    if paid_on > now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="paid_on cannot be in the future.")
    order = await db.scalar(select(Order).where(Order.id == refund.order_id).with_for_update())
    refund.status = "paid"
    refund.paid_method = method
    refund.paid_reference = reference.strip()
    refund.paid_on = paid_on
    refund.paid_recorded_by_id = admin.id
    refund.paid_recorded_at = now
    order.payment_status = "refunded" if refund.kind == "full" else "partially_refunded"
    audit_service.record(
        db, actor=admin, role="admin", action="refund.payment_recorded", entity_type="refund", entity_id=refund.id,
        details={"order_id": order.id, "method": method, "reference": refund.paid_reference, "paid_on": paid_on},
    )
    await notification_service.create_notification(
        db,
        user_id=order.buyer_id,
        title="Refund paid",
        message=f"Your refund of {refund.amount_paisa / 100:,.2f} PKR for order #{order.order_number} was recorded "
        f"as paid ({method}, reference {refund.paid_reference}).",
        notification_type="payment",
        reference_id=str(order.id),
    )
    await db.commit()
    await db.refresh(refund)
    return refund


async def list_refunds(db: AsyncSession, *, order_id: Optional[uuid.UUID] = None, status_filter: Optional[str] = None) -> List[Refund]:
    stmt = select(Refund)
    if order_id:
        stmt = stmt.where(Refund.order_id == order_id)
    if status_filter:
        stmt = stmt.where(Refund.status == status_filter)
    return list((await db.execute(stmt.order_by(Refund.created_at))).scalars().all())


async def available_credits(db: AsyncSession, seller_id: uuid.UUID, *, lock: bool = False) -> list[tuple[CommissionAdjustment, int]]:
    """Credits with unused balance, oldest first: [(adjustment, available_paisa)]."""
    stmt = select(CommissionAdjustment).where(CommissionAdjustment.seller_id == seller_id).order_by(
        CommissionAdjustment.created_at, CommissionAdjustment.id
    )
    if lock:
        stmt = stmt.with_for_update()
    adjustments = list((await db.execute(stmt)).scalars().all())
    if not adjustments:
        return []
    used_rows = await db.execute(
        select(CommissionCreditApplication.adjustment_id, func.sum(CommissionCreditApplication.amount_paisa))
        .where(
            CommissionCreditApplication.adjustment_id.in_([a.id for a in adjustments]),
            CommissionCreditApplication.status.in_(("pending", "applied")),
        )
        .group_by(CommissionCreditApplication.adjustment_id)
    )
    used = {aid: int(total) for aid, total in used_rows.all()}
    return [(a, a.amount_paisa - used.get(a.id, 0)) for a in adjustments if a.amount_paisa - used.get(a.id, 0) > 0]


async def record_legacy_refund(db: AsyncSession, admin: User, order_id: uuid.UUID, reason: str) -> Refund:
    """Create the missing Refund row for an order marked 'refund_due' before refunds were modelled.

    Only for orders with payment_status 'refund_due' and no refund rows (listed by
    scripts/check_migration_batch4.sh). Amount = order total (earlier disputes only
    supported full refunds). Commission credits are not created here because the old
    flow already cancelled unpaid commissions; a commission already paid to PakFind
    must be credited through a separate, explicit review.
    """
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if order.payment_status != "refund_due" or await refunded_total(db, order.id) > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only legacy orders in 'refund_due' without a refund record qualify.",
        )
    refund = Refund(
        order_id=order.id, kind="full", amount_paisa=order.total_amount_paisa, status="due",
        reason=reason, approved_by_id=admin.id,
    )
    db.add(refund)
    await db.flush()
    audit_service.record(
        db, actor=admin, role="admin", action="refund.legacy_recorded", entity_type="order", entity_id=order.id,
        details={"refund_id": refund.id, "amount_paisa": refund.amount_paisa, "reason": reason},
    )
    await db.commit()
    await db.refresh(refund)
    return refund
