"""Platform Commission and Seller Settlement Domain Services."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Sequence

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.models.order import Order
from app.models.seller import SellerProfile
from app.models.settlement import PlatformCommission, SellerSettlement
from app.schemas.settlement import SellerBalanceSummary
from app.services import notification_service


COMMISSION_RATE_PERCENT = 5  # 5% platform commission, integer maths only (roadmap B)


def _is_eligible_for_payout(commission: PlatformCommission) -> bool:
    """A commission is payable only for a delivered order whose dispute window has closed.

    Previously 7 days after *payment* was enough, so undelivered and cancelled orders
    were paid out (audit C-5). Disputes move the commission out of 'pending', which
    keeps it frozen until an admin resolves the case.
    """
    if commission.status != "pending":
        return False
    order = commission.order
    if order is None or order.status != "delivered" or order.delivered_at is None:
        return False
    # Money must be evidenced as received (e.g. a signed provider webhook). Orders
    # marked paid by the old unsigned endpoint are 'unverified' and never pay out.
    if order.payment_status != "collected":
        return False
    delivered_at = order.delivered_at
    if delivered_at.tzinfo is None:
        delivered_at = delivered_at.replace(tzinfo=timezone.utc)
    window = timedelta(days=settings.DISPUTE_WINDOW_DAYS)
    return datetime.now(timezone.utc) - delivered_at >= window


async def calculate_and_record_commission(
    db: AsyncSession,
    order: Order,
    commit: bool = True,
) -> PlatformCommission:
    """Compute 5% commission on order subtotal and record commission ledger entry."""
    # Check if commission was already generated for this order
    stmt = select(PlatformCommission).where(PlatformCommission.order_id == order.id)
    res = await db.execute(stmt)
    existing = res.scalars().first()
    if existing:
        return existing

    gross_amount = order.subtotal_paisa
    commission_amount = (gross_amount * COMMISSION_RATE_PERCENT) // 100
    net_seller_amount = gross_amount - commission_amount

    commission = PlatformCommission(
        order_id=order.id,
        seller_id=order.seller_id,
        gross_amount_paisa=gross_amount,
        commission_rate=f"0.{COMMISSION_RATE_PERCENT:02d}",
        commission_amount_paisa=commission_amount,
        net_seller_amount_paisa=net_seller_amount,
        # Cash-on-Delivery money is held by the seller, never by PakFind, so the
        # commission is a receivable owed by the seller and is never part of a payout.
        status="receivable" if order.payment_method == "cod" else "pending",
    )
    db.add(commission)
    if commit:
        await db.commit()
        await db.refresh(commission)
    else:
        await db.flush()
    return commission


async def get_seller_balance_summary(
    db: AsyncSession,
    seller_id: uuid.UUID,
) -> SellerBalanceSummary:
    """Aggregate pending, settled, and eligible payout balances for a seller."""
    stmt = (
        select(PlatformCommission)
        .options(selectinload(PlatformCommission.order))
        .where(PlatformCommission.seller_id == seller_id)
    )
    res = await db.execute(stmt)
    commissions: Sequence[PlatformCommission] = res.scalars().all()

    pending_balance = sum(c.net_seller_amount_paisa for c in commissions if c.status == "pending")
    settled_balance = sum(c.net_seller_amount_paisa for c in commissions if c.status == "settled")
    total_earned = sum(c.net_seller_amount_paisa for c in commissions)
    total_commission = sum(c.commission_amount_paisa for c in commissions)
    eligible_payout = sum(c.net_seller_amount_paisa for c in commissions if _is_eligible_for_payout(c))

    return SellerBalanceSummary(
        seller_id=seller_id,
        pending_balance_paisa=pending_balance,
        settled_balance_paisa=settled_balance,
        total_earned_paisa=total_earned,
        total_commission_paid_paisa=total_commission,
        eligible_for_payout_paisa=eligible_payout,
    )


async def list_pending_settlements(
    db: AsyncSession,
    limit: int = 50,
    offset: int = 0,
) -> List[PlatformCommission]:
    """Retrieve all pending commissions eligible or awaiting settlement for admin review."""
    stmt = (
        select(PlatformCommission)
        .options(selectinload(PlatformCommission.order))
        .where(PlatformCommission.status == "pending")
        .order_by(PlatformCommission.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    res = await db.execute(stmt)
    return list(res.scalars().all())


async def process_seller_payout(
    db: AsyncSession,
    seller_id: uuid.UUID,
) -> SellerSettlement:
    """Admin function to batch and approve eligible payouts for a seller."""
    stmt = (
        select(PlatformCommission)
        .options(selectinload(PlatformCommission.order))
        .where(PlatformCommission.seller_id == seller_id, PlatformCommission.status == "pending")
        .with_for_update(of=PlatformCommission)
    )
    res = await db.execute(stmt)
    commissions = list(res.scalars().all())

    eligible = [c for c in commissions if _is_eligible_for_payout(c)]
    if not eligible:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No eligible funds available for settlement.",
        )

    total_payout = sum(c.net_seller_amount_paisa for c in eligible)
    settlement_number = f"SET-{uuid.uuid4().hex[:8].upper()}"

    # The platform does not move money itself. The batch is recorded as approved and
    # waiting for an out-of-band transfer; it must not claim to be completed (audit C-5).
    settlement = SellerSettlement(
        seller_id=seller_id,
        settlement_number=settlement_number,
        total_payout_paisa=total_payout,
        status="pending_transfer",
        payout_channel="bank_transfer",
        processed_at=None,
    )
    db.add(settlement)
    await db.flush()

    for c in eligible:
        c.status = "settled"
        c.settlement_id = settlement.id

    seller = await db.get(SellerProfile, seller_id)
    if seller is not None:
        await notification_service.create_notification(
            db,
            user_id=seller.user_id,
            title="Payout approved",
            message=f"Payout {settlement_number} of {total_payout / 100:,.2f} PKR was approved and is pending bank transfer. "
            "No money has been sent yet.",
            notification_type="payout",
            reference_id=str(settlement.id),
        )

    await db.commit()
    await db.refresh(settlement)
    return settlement
