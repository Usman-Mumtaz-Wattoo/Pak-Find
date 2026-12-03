"""Payment initiation and verification domain services.

Only payment methods with a real integration may be used. Today that is Cash on
Delivery. Card, JazzCash and EasyPaisa need a contracted provider, credentials and
the provider's documented signature scheme; until those exist the gateways are
refused rather than simulated (audit C-1: the previous unsigned, unauthenticated
"verify" endpoint let anyone mark any order as paid).
"""

from __future__ import annotations

import uuid
from typing import FrozenSet

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.order import Order
from app.models.payment import PaymentTransaction
from app.models.seller import SellerProfile
from app.models.user import User
from app.schemas.payment import PaymentInitiateRequest, PaymentVerifyRequest
from app.services import notification_service, order_service

KNOWN_GATEWAYS: FrozenSet[str] = frozenset({"card", "jazzcash", "easypaisa", "cod"})

# Gateways for which this codebase contains a real, verifiable integration.
INTEGRATED_GATEWAYS: FrozenSet[str] = frozenset({"cod"})


def enabled_gateways() -> FrozenSet[str]:
    """Gateways that are both switched on in configuration and actually integrated."""
    configured = {g.strip().lower() for g in settings.ENABLED_PAYMENT_GATEWAYS.split(",") if g.strip()}
    return frozenset(configured) & INTEGRATED_GATEWAYS


async def initiate_payment(
    db: AsyncSession,
    buyer: User,
    schema: PaymentInitiateRequest,
) -> PaymentTransaction:
    """Initiate payment for the buyer's own order in ``pending_payment`` state."""
    gateway = schema.payment_gateway.strip().lower()
    if gateway not in KNOWN_GATEWAYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported payment gateway: '{schema.payment_gateway}'.",
        )
    if gateway not in enabled_gateways():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Payment method '{gateway}' is not available yet. "
                f"Available: {sorted(enabled_gateways())}."
            ),
        )

    order = (
        await db.execute(select(Order).where(Order.id == schema.order_id).with_for_update())
    ).scalar_one_or_none()
    if not order or order.buyer_id != buyer.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if order.status != "pending_payment":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Order status '{order.status}' cannot accept payment.",
        )

    # Cash on Delivery (owner decision, 2026-11-10): choosing COD confirms the order
    # for fulfilment but records NO payment. payment_status stays "pending" until a
    # seller or admin explicitly records cash collection (order_service.record_cod_collection).
    # No commission is created here because no money has been received.
    transaction = PaymentTransaction(
        order_id=order.id,
        user_id=buyer.id,
        payment_gateway=gateway,
        gateway_transaction_id=f"COD-{uuid.uuid4().hex[:12].upper()}",
        amount_paisa=order.total_amount_paisa,
        status="pending",
        payment_metadata="Cash on delivery selected; awaiting cash collection",
    )
    db.add(transaction)
    order.payment_method = "cod"
    order.payment_status = "pending"
    order_service.record_status_change(db, order, "confirmed", buyer.id, note="Cash on delivery selected")
    seller = await db.get(SellerProfile, order.seller_id)
    if seller is not None:
        await notification_service.create_notification(
            db,
            user_id=seller.user_id,
            title="Order confirmed (Cash on Delivery)",
            message=f"Order #{order.order_number} is confirmed for Cash on Delivery. No payment has been collected yet.",
            notification_type="order_update",
            reference_id=str(order.id),
        )
    await db.commit()
    await db.refresh(transaction)
    return transaction


async def verify_and_process_payment(
    db: AsyncSession,
    schema: PaymentVerifyRequest,
) -> PaymentTransaction:
    """Provider webhook entry point.

    No online provider is integrated, so there is no signature this endpoint could
    verify. It therefore refuses every callback instead of trusting the payload.
    """
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=(
            f"No signed webhook integration exists for gateway '{schema.payment_gateway}'. "
            "Online payment confirmation is disabled."
        ),
    )
