"""Buyer-confirmed delivery with one-time codes (owner decision, 2026-11-10).

Flow (owner decision D-OTP, 2026-11-10)
  1. Seller moves a delivery order to "out_for_delivery" (after "shipped"), or a
     pickup order to "ready_for_pickup". No code exists before that.
  2. Buyer requests the code: ``POST /orders/{id}/delivery-otp``. The plain code is
     returned to the buyer only; the database stores an HMAC. Valid 24 hours.
     Requesting again (resend) revokes the previous code.
  3. At handover the buyer tells the seller/rider the code. The seller submits it:
     ``POST /orders/{id}/confirm-delivery``. A correct, unexpired, unused code moves
     the order to "delivered" and writes a DeliveryConfirmation.
  4. Five wrong entries block the code. The buyer cannot self-issue a new one until an
     admin authorises a reissue (``POST /admin/orders/{id}/delivery-otp/reissue``,
     reason required, audited). The admin never sees a code.
  5. If the buyer cannot or will not share a code, an admin may confirm delivery
     through ``POST /admin/orders/{id}/delivery-override`` with a written reason.
     The same endpoint attaches an audited confirmation to legacy orders that were
     marked delivered before delivery codes existed (status unchanged).

No SMS is sent: the buyer sees the code in the app/API only.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.delivery import DeliveryConfirmation, DeliveryOtp
from app.models.order import Order
from app.models.seller import SellerProfile
from app.models.user import User
from app.services import audit_service, notification_service, order_service

OVERRIDABLE_STATUSES = frozenset({"shipped", "out_for_delivery", "ready_for_pickup"})


def _hash(order_id: uuid.UUID, code: str) -> str:
    message = f"{order_id}:{code}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def _revoke_active(db: AsyncSession, order_id: uuid.UUID, reason: str) -> int:
    result = await db.execute(
        update(DeliveryOtp)
        .where(DeliveryOtp.order_id == order_id, DeliveryOtp.used_at.is_(None), DeliveryOtp.revoked_at.is_(None))
        .values(revoked_at=_now(), revoked_reason=reason)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount or 0


async def _latest_otp(db: AsyncSession, order_id: uuid.UUID) -> DeliveryOtp | None:
    return (
        await db.execute(
            select(DeliveryOtp).where(DeliveryOtp.order_id == order_id).order_by(DeliveryOtp.created_at.desc()).limit(1)
        )
    ).scalars().first()


async def issue_delivery_otp(db: AsyncSession, buyer: User, order_id: uuid.UUID) -> tuple[str, datetime]:
    """Create the buyer's delivery code (or resend: earlier codes stop working)."""
    order = await order_service.lock_order(db, order_id)
    if order.buyer_id != buyer.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Order {order_id} not found.")
    if order.status not in order_service.HANDOVER_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A delivery code is available once the order is out for delivery (or ready for pickup).",
        )
    latest = await _latest_otp(db, order.id)
    if latest is not None and latest.revoked_reason == "max_attempts" and latest.reissue_authorized_at is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Your delivery code was blocked after too many wrong attempts. Please contact PakFind support "
            "to authorise a new code.",
        )
    if latest is None:
        reason = "initial"
    elif latest.revoked_reason == "max_attempts":
        reason = "after_admin_reissue"
    else:
        reason = "buyer_resend"
    await _revoke_active(db, order.id, "resend")
    code = f"{secrets.randbelow(10**6):06d}"
    expires_at = _now() + timedelta(minutes=settings.DELIVERY_OTP_TTL_MINUTES)
    otp = DeliveryOtp(
        order_id=order.id, code_hash=_hash(order.id, code), expires_at=expires_at, issued_to_id=buyer.id, issue_reason=reason
    )
    db.add(otp)
    audit_service.record(
        db, actor=buyer, role="buyer", action="delivery_otp.issue", entity_type="order", entity_id=order.id,
        details={"issue_reason": reason},
    )
    await db.commit()
    return code, expires_at


async def authorize_reissue(db: AsyncSession, admin: User, order_id: uuid.UUID, reason: str) -> DeliveryOtp:
    """Admin unblocks a code blocked by wrong attempts. The buyer then generates the new code."""
    order = await order_service.lock_order(db, order_id)
    if order.status not in order_service.HANDOVER_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Delivery codes are not in use for this order (current: '{order.status}').",
        )
    latest = await _latest_otp(db, order.id)
    if latest is None or latest.revoked_reason != "max_attempts" or latest.reissue_authorized_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="There is no blocked delivery code awaiting reissue for this order.",
        )
    latest.reissue_authorized_by_id = admin.id
    latest.reissue_authorized_at = _now()
    latest.reissue_reason = reason
    audit_service.record(
        db, actor=admin, role="admin", action="delivery_otp.reissue_authorized", entity_type="order",
        entity_id=order.id, details={"otp_id": latest.id, "reason": reason},
    )
    await notification_service.create_notification(
        db,
        user_id=order.buyer_id,
        title="New delivery code allowed",
        message=f"Support allowed a new delivery code for order #{order.order_number}. Open the order to get it.",
        notification_type="order_update",
        reference_id=str(order.id),
    )
    await db.commit()
    return latest


async def list_otps(db: AsyncSession, order_id: uuid.UUID) -> list[DeliveryOtp]:
    """Issuance history for admins. Code hashes are never returned by the API."""
    await order_service.lock_order(db, order_id)  # 404 for unknown orders
    rows = await db.execute(select(DeliveryOtp).where(DeliveryOtp.order_id == order_id).order_by(DeliveryOtp.created_at))
    return list(rows.scalars().all())


async def confirm_delivery_with_otp(db: AsyncSession, user: User, order_id: uuid.UUID, code: str) -> Order:
    """Seller submits the buyer's code; a valid code completes delivery exactly once."""
    order = await order_service.lock_order(db, order_id)
    seller = await db.get(SellerProfile, order.seller_id)
    if seller is None or seller.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the order's seller can confirm delivery.")
    if order.status not in order_service.HANDOVER_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Delivery can only be confirmed once the order is out for delivery or ready for pickup "
            f"(current: '{order.status}').",
        )

    otp = (
        await db.execute(
            select(DeliveryOtp)
            .where(DeliveryOtp.order_id == order.id, DeliveryOtp.used_at.is_(None), DeliveryOtp.revoked_at.is_(None))
            .order_by(DeliveryOtp.created_at.desc())
            .with_for_update()
        )
    ).scalars().first()
    if otp is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active delivery code. Ask the buyer to generate one in the app.",
        )
    if _aware(otp.expires_at) <= _now():
        otp.revoked_at = _now()
        otp.revoked_reason = "expired"
        await db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The delivery code has expired. Ask the buyer for a new one.")

    if not hmac.compare_digest(otp.code_hash, _hash(order.id, code.strip())):
        otp.failed_attempts += 1
        remaining = settings.DELIVERY_OTP_MAX_ATTEMPTS - otp.failed_attempts
        if remaining <= 0:
            otp.revoked_at = _now()
            otp.revoked_reason = "max_attempts"
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incorrect delivery code."
            + (
                f" {remaining} attempt(s) left."
                if remaining > 0
                else " The code is now blocked; PakFind support must authorise a new code."
            ),
        )

    otp.used_at = _now()
    await _complete(db, order, method="buyer_otp", actor=user, otp_id=otp.id, reason=None)
    await db.commit()
    return await order_service.get_order_by_id(db, order_id)


async def admin_override_delivery(db: AsyncSession, admin: User, order_id: uuid.UUID, reason: str) -> Order:
    """Admin confirms delivery without a buyer code, e.g. after investigating a dispute. Always audited."""
    order = await order_service.lock_order(db, order_id)
    existing = await get_confirmation(db, order.id)
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Delivery is already confirmed for this order.")
    if order.status == "delivered":
        # Orders marked delivered before delivery codes existed have no evidence row.
        # An admin may attach an audited confirmation without changing the status.
        db.add(
            DeliveryConfirmation(
                order_id=order.id, method="admin_override", otp_id=None, confirmed_by_id=admin.id,
                reason=reason, confirmed_at=_now(),
            )
        )
    elif order.status in OVERRIDABLE_STATUSES:
        await _revoke_active(db, order.id, "admin_override")
        await _complete(db, order, method="admin_override", actor=admin, otp_id=None, reason=reason)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only shipped, out-for-delivery or ready-for-pickup orders can be marked delivered "
            f"(current: '{order.status}').",
        )
    seller = await db.get(SellerProfile, order.seller_id)
    if seller is not None:
        await notification_service.create_notification(
            db,
            user_id=seller.user_id,
            title="Delivery confirmed by admin",
            message=f"An admin confirmed delivery of order #{order.order_number}. Reason: {reason}",
            notification_type="order_update",
            reference_id=str(order.id),
        )
    await db.commit()
    return await order_service.get_order_by_id(db, order_id)


async def _complete(db: AsyncSession, order: Order, *, method: str, actor: User, otp_id, reason) -> None:
    now = _now()
    db.add(
        DeliveryConfirmation(
            order_id=order.id, method=method, otp_id=otp_id, confirmed_by_id=actor.id, reason=reason, confirmed_at=now
        )
    )
    note = "Delivery confirmed with buyer's code" if method == "buyer_otp" else f"Admin override: {reason}"
    order_service.record_status_change(db, order, "delivered", actor.id, note=note[:255])
    await notification_service.create_notification(
        db,
        user_id=order.buyer_id,
        title="Order delivered",
        message=f"Order #{order.order_number} was marked delivered ({'your code was used' if method == 'buyer_otp' else 'confirmed by an admin'}).",
        notification_type="order_update",
        reference_id=str(order.id),
    )


async def get_confirmation(db: AsyncSession, order_id: uuid.UUID):
    return (
        await db.execute(select(DeliveryConfirmation).where(DeliveryConfirmation.order_id == order_id))
    ).scalar_one_or_none()
