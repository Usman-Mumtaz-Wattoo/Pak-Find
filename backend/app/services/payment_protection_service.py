"""Payment Protection / Escrow Foundation Service.

Tracks explicit protection states and append-only audit events.
Never simulates regulated money custody or real bank settlement.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.dispute import OrderDispute
from app.models.order import Order
from app.models.payment_protection import PaymentProtectionEvent, PaymentProtectionRecord

OPEN_DISPUTE_STATUSES = {"open", "under_review"}


async def get_or_create_record(
    db: AsyncSession,
    order: Order,
    *,
    payment_transaction_id: Optional[uuid.UUID] = None,
    initial_status: Optional[str] = None,
    actor_id: Optional[uuid.UUID] = None,
    reason: Optional[str] = None,
) -> PaymentProtectionRecord:
    stmt = (
        select(PaymentProtectionRecord)
        .where(PaymentProtectionRecord.order_id == order.id)
        .options(selectinload(PaymentProtectionRecord.events))
    )
    record = (await db.execute(stmt)).scalar_one_or_none()
    if record is not None:
        return record

    default_status = initial_status or ("held" if order.payment_status == "paid" and order.payment_method != "cod" else "not_applicable_cod")
    record = PaymentProtectionRecord(
        order_id=order.id,
        payment_transaction_id=payment_transaction_id,
        protection_status=default_status,
        protected_amount_paisa=order.total_amount_paisa if default_status == "held" else 0,
        custody_mode="foundation_ledger_only",
    )
    db.add(record)
    await db.flush()
    db.add(
        PaymentProtectionEvent(
            record_id=record.id,
            from_status=None,
            to_status=default_status,
            actor_id=actor_id,
            reason=reason or "Initialized payment protection record.",
        )
    )
    await db.commit()
    return (await db.execute(stmt)).scalar_one()


async def transition_protection(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    target_status: str,
    actor_id: uuid.UUID,
    reason: str,
) -> PaymentProtectionRecord:
    order = await db.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")

    record = await get_or_create_record(db, order, actor_id=actor_id)
    if record.protection_status == target_status:
        return record  # idempotent

    if target_status == "released_to_seller":
        if record.protection_status not in {"held", "disputed_hold"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot release funds from protection status '{record.protection_status}'.",
            )
        open_dispute = await db.scalar(
            select(OrderDispute.id).where(
                OrderDispute.order_id == order_id,
                OrderDispute.status.in_(OPEN_DISPUTE_STATUSES),
            )
        )
        if open_dispute is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot release protected funds while an open dispute exists.",
            )
        record.released_at = datetime.now(timezone.utc)
    elif target_status == "refunded_to_buyer":
        if record.protection_status not in {"held", "disputed_hold"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot refund funds from protection status '{record.protection_status}'.",
            )
        record.refunded_at = datetime.now(timezone.utc)
    elif target_status in {"held", "disputed_hold"}:
        if record.protection_status in {"released_to_seller", "refunded_to_buyer"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Protection record is already finalized as '{record.protection_status}'.",
            )
        if target_status == "held" and record.protected_amount_paisa == 0:
            record.protected_amount_paisa = order.total_amount_paisa

    prev = record.protection_status
    record.protection_status = target_status
    db.add(
        PaymentProtectionEvent(
            record_id=record.id,
            from_status=prev,
            to_status=target_status,
            actor_id=actor_id,
            reason=reason.strip(),
        )
    )
    await db.commit()
    return await get_or_create_record(db, order)
