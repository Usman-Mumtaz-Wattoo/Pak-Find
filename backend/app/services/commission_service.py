"""COD commission receivables: ledger, statements and manually verified payments (decision D-1).

For Cash-on-Delivery orders the seller keeps the buyer's cash, so PakFind's 5%
commission is a receivable owed by the seller (``PlatformCommission.status =
'receivable'``, created when cash collection is recorded).

Settlement is manual (weekly/monthly):
  * the seller or an admin records a CommissionPayment naming the receivables it
    covers and the payment reference;
  * the listed receivables stay 'receivable' (linked to the payment) until an admin
    verifies the evidence; then they become 'paid_to_platform';
  * a rejected payment releases its receivables again.
Nothing is ever marked paid automatically.

Refund credits (D-Refund): a CommissionAdjustment is a separate ledger credit.
A payment may use available credit (``apply_credit_paisa``) as well as cash;
the credit is reserved while the payment awaits verification, consumed when it
is verified and released if it is rejected. Original rows are never edited.

Evidence (D-Commission Evidence): a reference is always required; an optional
JPEG/PNG/PDF receipt may be attached, stored privately, downloadable by admins only.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order
from app.models.refund import CommissionAdjustment, CommissionCreditApplication, CommissionPaymentAttachment
from app.models.seller import SellerProfile
from app.models.settlement import CommissionPayment, PlatformCommission
from app.models.user import User
from app.schemas.settlement import (
    CommissionAttachmentInfo,
    CommissionCreditEntry,
    CommissionLedger,
    CommissionLine,
    CommissionPaymentCreate,
    CommissionPaymentResponse,
    CommissionPaymentReview,
    CommissionStatement,
    LedgerEntry,
)
from app.services import notification_service, refund_service

RECEIVABLE = "receivable"
PAID = "paid_to_platform"
ON_HOLD = ("disputed",)
MAX_STATEMENT_DAYS = 366
MAX_ATTACHMENTS = 3


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def _commission_rows(db: AsyncSession, seller_id: uuid.UUID) -> List[tuple[PlatformCommission, Order]]:
    rows = (
        await db.execute(
            select(PlatformCommission, Order)
            .join(Order, Order.id == PlatformCommission.order_id)
            .where(
                PlatformCommission.seller_id == seller_id,
                PlatformCommission.status.in_((RECEIVABLE, PAID) + ON_HOLD),
                Order.payment_method == "cod",
            )
            .order_by(PlatformCommission.created_at)
        )
    ).all()
    return [(c, o) for c, o in rows]


def _line(c: PlatformCommission, o: Order) -> CommissionLine:
    return CommissionLine(
        commission_id=c.id,
        order_id=o.id,
        order_number=o.order_number,
        accrued_at=c.created_at,
        gross_amount_paisa=c.gross_amount_paisa,
        commission_amount_paisa=c.commission_amount_paisa,
        status=c.status,
        commission_payment_id=c.commission_payment_id,
    )


async def _payments(db: AsyncSession, seller_id: uuid.UUID, statuses=None) -> List[CommissionPayment]:
    stmt = select(CommissionPayment).where(CommissionPayment.seller_id == seller_id)
    if statuses:
        stmt = stmt.where(CommissionPayment.status.in_(statuses))
    return list((await db.execute(stmt.order_by(CommissionPayment.created_at))).scalars().all())


async def get_ledger(db: AsyncSession, seller_id: uuid.UUID) -> CommissionLedger:
    """Chronological ledger: accruals (debits) and verified payments (credits) with a running balance."""
    rows = await _commission_rows(db, seller_id)
    verified = await _payments(db, seller_id, ("verified",))
    credits = await _credits(db, seller_id)
    events = [
        (c.created_at, 0, LedgerEntry(date=c.created_at, kind="commission_accrued", reference=o.order_number,
                                      debit_paisa=c.commission_amount_paisa, balance_paisa=0))
        for c, o in rows
        if c.status in (RECEIVABLE, PAID)
    ] + [
        (p.reviewed_at, 1, LedgerEntry(date=p.reviewed_at, kind="payment_verified", reference=p.reference,
                                       credit_paisa=p.amount_paisa, balance_paisa=0))
        for p in verified
    ] + [
        (a.created_at, 2, LedgerEntry(date=a.created_at, kind="commission_credit", reference=a.reason,
                                      credit_paisa=a.amount_paisa, balance_paisa=0))
        for a in credits
    ]
    events.sort(key=lambda e: (_aware(e[0]), e[1]))
    balance = 0
    entries = []
    for _, _, entry in events:
        balance += entry.debit_paisa - entry.credit_paisa
        entry.balance_paisa = balance
        entries.append(entry)
    awaiting = sum(c.commission_amount_paisa for c, _ in rows if c.status == RECEIVABLE and c.commission_payment_id)
    on_hold = sum(c.commission_amount_paisa for c, _ in rows if c.status in ON_HOLD)
    available = sum(amount for _, amount in await refund_service.available_credits(db, seller_id))
    return CommissionLedger(
        seller_id=seller_id,
        outstanding_paisa=balance,
        awaiting_verification_paisa=awaiting,
        on_hold_paisa=on_hold,
        available_credit_paisa=available,
        entries=entries,
    )


async def _credits(db: AsyncSession, seller_id: uuid.UUID) -> List[CommissionAdjustment]:
    rows = await db.execute(
        select(CommissionAdjustment)
        .where(CommissionAdjustment.seller_id == seller_id)
        .order_by(CommissionAdjustment.created_at, CommissionAdjustment.id)
    )
    return list(rows.scalars().all())


async def list_credits(db: AsyncSession, seller_id: uuid.UUID) -> List[CommissionCreditEntry]:
    available = {a.id: amount for a, amount in await refund_service.available_credits(db, seller_id)}
    return [
        CommissionCreditEntry(
            id=a.id, commission_id=a.commission_id, refund_id=a.refund_id, kind=a.kind, amount_paisa=a.amount_paisa,
            available_paisa=available.get(a.id, 0), reason=a.reason, created_at=a.created_at,
        )
        for a in await _credits(db, seller_id)
    ]


async def get_statement(
    db: AsyncSession, seller_id: uuid.UUID, period_start: datetime, period_end: datetime
) -> CommissionStatement:
    """Commission statement for a period (e.g. a week or a month), computed from the ledger."""
    start, end = _aware(period_start), _aware(period_end)
    if end <= start:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="period_end must be after period_start.")
    if end - start > timedelta(days=MAX_STATEMENT_DAYS):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A statement can cover at most 366 days.")
    rows = await _commission_rows(db, seller_id)
    verified = await _payments(db, seller_id, ("verified",))
    credits = await _credits(db, seller_id)
    credits_in_period = sum(a.amount_paisa for a in credits if start <= _aware(a.created_at) < end)
    credits_to_end = sum(a.amount_paisa for a in credits if _aware(a.created_at) < end)
    accrued = [(c, o) for c, o in rows if c.status in (RECEIVABLE, PAID) and start <= _aware(c.created_at) < end]
    paid_in_period = sum(p.amount_paisa for p in verified if start <= _aware(p.reviewed_at) < end)
    accrued_to_end = sum(c.commission_amount_paisa for c, _ in rows if c.status in (RECEIVABLE, PAID) and _aware(c.created_at) < end)
    paid_to_end = sum(p.amount_paisa for p in verified if _aware(p.reviewed_at) < end)
    outstanding_lines = [
        _line(c, o) for c, o in rows if _aware(c.created_at) < end and c.status == RECEIVABLE
    ]
    return CommissionStatement(
        seller_id=seller_id,
        period_start=start,
        period_end=end,
        accrued_in_period_paisa=sum(c.commission_amount_paisa for c, _ in accrued),
        verified_payments_in_period_paisa=paid_in_period,
        credits_in_period_paisa=credits_in_period,
        outstanding_at_period_end_paisa=accrued_to_end - paid_to_end - credits_to_end,
        outstanding_lines=outstanding_lines,
        accrued_lines=[_line(c, o) for c, o in accrued],
        generated_at=datetime.now(timezone.utc),
    )


async def _response(db: AsyncSession, payment: CommissionPayment) -> CommissionPaymentResponse:
    data = CommissionPaymentResponse.model_validate(payment)
    data.commission_ids = list(payment.claimed_commission_ids or [])
    applications = (
        await db.execute(select(CommissionCreditApplication).where(CommissionCreditApplication.payment_id == payment.id))
    ).scalars().all()
    data.credit_applied_paisa = sum(a.amount_paisa for a in applications if a.status in ("pending", "applied"))
    attachments = (
        await db.execute(
            select(CommissionPaymentAttachment)
            .where(CommissionPaymentAttachment.payment_id == payment.id)
            .order_by(CommissionPaymentAttachment.created_at)
        )
    ).scalars().all()
    data.attachments = [CommissionAttachmentInfo.model_validate(a) for a in attachments]
    return data


async def record_payment(
    db: AsyncSession, actor: User, seller_id: uuid.UUID, schema: CommissionPaymentCreate, role: str
) -> CommissionPaymentResponse:
    """Record (not settle) a commission payment. Admin verification is still required."""
    paid_on = _aware(schema.paid_on)
    if paid_on > datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="paid_on cannot be in the future.")
    ids = list(dict.fromkeys(schema.commission_ids))
    commissions = list(
        (
            await db.execute(
                select(PlatformCommission).where(PlatformCommission.id.in_(ids)).with_for_update()
            )
        ).scalars()
    )
    if len(commissions) != len(ids) or any(c.seller_id != seller_id for c in commissions):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="One or more commissions were not found for this seller.")
    if any(c.status != RECEIVABLE for c in commissions):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only outstanding receivable commissions can be paid.")
    if any(c.commission_payment_id is not None for c in commissions):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="One or more commissions are already covered by a payment awaiting verification.",
        )
    total = sum(c.commission_amount_paisa for c in commissions)
    if schema.amount_paisa + schema.apply_credit_paisa != total:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"amount_paisa + apply_credit_paisa must equal the selected commissions' total of {total} paisa.",
        )
    allocations: list[tuple[CommissionAdjustment, int]] = []
    if schema.apply_credit_paisa:
        remaining = schema.apply_credit_paisa
        for adjustment, available in await refund_service.available_credits(db, seller_id, lock=True):
            take = min(available, remaining)
            allocations.append((adjustment, take))
            remaining -= take
            if remaining == 0:
                break
        if remaining:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="apply_credit_paisa is more than the seller's available commission credit.",
            )
    payment = CommissionPayment(
        seller_id=seller_id,
        amount_paisa=schema.amount_paisa,
        payment_method=schema.payment_method,
        reference=schema.reference.strip(),
        paid_on=paid_on,
        evidence_note=schema.evidence_note,
        claimed_commission_ids=ids,
        submitted_by_id=actor.id,
        submitted_by_role=role,
    )
    db.add(payment)
    await db.flush()
    for c in commissions:
        c.commission_payment_id = payment.id
    for adjustment, take in allocations:
        db.add(CommissionCreditApplication(adjustment_id=adjustment.id, payment_id=payment.id, amount_paisa=take, status="pending"))
    await db.commit()
    await db.refresh(payment)
    return await _response(db, payment)


async def review_payment(
    db: AsyncSession, admin: User, payment_id: uuid.UUID, schema: CommissionPaymentReview
) -> CommissionPaymentResponse:
    """Admin verifies (commissions become paid_to_platform) or rejects (commissions released)."""
    payment = (
        await db.execute(select(CommissionPayment).where(CommissionPayment.id == payment_id).with_for_update())
    ).scalar_one_or_none()
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Commission payment not found.")
    if payment.status != "submitted":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Payment is already '{payment.status}'.")
    commissions = list(
        (
            await db.execute(
                select(PlatformCommission).where(PlatformCommission.commission_payment_id == payment.id).with_for_update()
            )
        ).scalars()
    )
    if schema.decision == "verified" and any(c.status != RECEIVABLE for c in commissions):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="One or more covered commissions are on hold (e.g. disputed). Resolve them before verifying.",
        )
    now = datetime.now(timezone.utc)
    payment.status = schema.decision
    payment.reviewed_by_id = admin.id
    payment.reviewed_at = now
    payment.review_note = schema.note
    applications = list(
        (
            await db.execute(
                select(CommissionCreditApplication)
                .where(CommissionCreditApplication.payment_id == payment.id, CommissionCreditApplication.status == "pending")
                .with_for_update()
            )
        ).scalars()
    )
    if schema.decision == "verified":
        for c in commissions:
            c.status = PAID
        for a in applications:
            a.status = "applied"
    else:
        for c in commissions:
            c.commission_payment_id = None
        for a in applications:
            a.status = "released"
    seller = await db.get(SellerProfile, payment.seller_id)
    if seller is not None:
        await notification_service.create_notification(
            db,
            user_id=seller.user_id,
            title=f"Commission payment {schema.decision}",
            message=f"Your commission payment {payment.reference} of {payment.amount_paisa / 100:,.2f} PKR was "
            f"{schema.decision} by PakFind. Note: {schema.note}",
            notification_type="payout",
            reference_id=str(payment.id),
        )
    await db.commit()
    await db.refresh(payment)
    return await _response(db, payment)


async def list_payments(
    db: AsyncSession, seller_id: Optional[uuid.UUID] = None, status_filter: Optional[str] = None
) -> List[CommissionPaymentResponse]:
    stmt = select(CommissionPayment).order_by(CommissionPayment.created_at.desc())
    if seller_id is not None:
        stmt = stmt.where(CommissionPayment.seller_id == seller_id)
    if status_filter:
        stmt = stmt.where(CommissionPayment.status == status_filter)
    payments = list((await db.execute(stmt.limit(200))).scalars())
    return [await _response(db, p) for p in payments]


async def add_attachment(
    db: AsyncSession, actor: User, payment_id: uuid.UUID, *, file_bytes: bytes, filename: str, declared_type: str,
    seller_id: Optional[uuid.UUID],
) -> CommissionAttachmentInfo:
    """Attach a receipt to a payment still awaiting review. ``seller_id`` restricts sellers to their own payments."""
    from app.services import storage_service

    payment = await db.scalar(select(CommissionPayment).where(CommissionPayment.id == payment_id).with_for_update())
    if payment is None or (seller_id is not None and payment.seller_id != seller_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Commission payment not found.")
    if payment.status != "submitted":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Evidence can only be added before review.")
    count = await db.scalar(
        select(func.count()).select_from(CommissionPaymentAttachment).where(CommissionPaymentAttachment.payment_id == payment.id)
    )
    if count >= MAX_ATTACHMENTS:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"At most {MAX_ATTACHMENTS} attachments per payment.")
    if not file_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
    mime = storage_service.validated_type(file_bytes, declared_type)
    safe_name = storage_service.safe_download_name(filename or "receipt")
    key, digest = storage_service.save_evidence_file(file_bytes, safe_name)
    attachment = CommissionPaymentAttachment(
        payment_id=payment.id, storage_key=key, original_filename=safe_name, mime_type=mime,
        size_bytes=len(file_bytes), sha256=digest, uploaded_by_id=actor.id,
    )
    db.add(attachment)
    await db.commit()
    await db.refresh(attachment)
    return CommissionAttachmentInfo.model_validate(attachment)


async def get_attachment(db: AsyncSession, payment_id: uuid.UUID, attachment_id: uuid.UUID) -> CommissionPaymentAttachment:
    attachment = await db.get(CommissionPaymentAttachment, attachment_id)
    if attachment is None or attachment.payment_id != payment_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found.")
    return attachment
