"""Smart Bargaining Domain Service Layer."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional, Sequence

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.bargain import BargainOffer, BargainSession
from app.models.product import Product
from app.models.user import User
from app.schemas.bargain import BargainRespondRequest, BargainSessionCreateRequest
from app.services import notification_service, privacy_service


FINAL_STATUSES = ("accepted", "rejected", "expired", "used", "cancelled")
OPEN_STATUSES = ("pending", "countered")


def is_redeemable(session: BargainSession, buyer_id: uuid.UUID) -> bool:
    """True when an accepted bargain may still price a cart line for this buyer.

    An agreed price is valid only for the buyer who negotiated it, only until the
    session expires, and only once (it becomes ``used`` at checkout) — audit C-3.
    """
    return (
        session is not None
        and session.status == "accepted"
        and session.buyer_id == buyer_id
        and session.final_agreed_price_paisa is not None
        and session.expires_at > datetime.now(timezone.utc)
    )


def _check_floor(variant, offered_price_paisa: int) -> None:
    """Automatic minimum-price rule (roadmap M13). The minimum itself is never revealed."""
    floor = variant.min_bargain_price_paisa
    if floor is not None and offered_price_paisa < floor:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This offer is below the lowest price the seller accepts. Please offer more.",
        )


async def expire_stale_sessions(
    db: AsyncSession,
    *,
    buyer_id: Optional[uuid.UUID] = None,
    seller_id: Optional[uuid.UUID] = None,
    variant_id: Optional[uuid.UUID] = None,
) -> int:
    """Mark open sessions whose 24 h window has passed as 'expired' (no scheduler needed)."""
    stmt = update(BargainSession).where(
        BargainSession.status.in_(OPEN_STATUSES),
        BargainSession.expires_at <= datetime.now(timezone.utc),
    )
    if buyer_id is not None:
        stmt = stmt.where(BargainSession.buyer_id == buyer_id)
    if seller_id is not None:
        stmt = stmt.where(BargainSession.seller_id == seller_id)
    if variant_id is not None:
        stmt = stmt.where(BargainSession.variant_id == variant_id)
    result = await db.execute(stmt.values(status="expired").execution_options(synchronize_session=False))
    return result.rowcount or 0


async def create_bargain_session(
    db: AsyncSession,
    buyer: User,
    schema: BargainSessionCreateRequest,
) -> BargainSession:
    """Initiate a new bargaining session on a product or variant."""
    # 1. Fetch product with seller profile
    prod_stmt = (
        select(Product)
        .where(Product.id == schema.product_id)
        .options(selectinload(Product.seller_profile))
    )
    res = await db.execute(prod_stmt)
    product = res.scalar_one_or_none()
    from app.services import product_service  # local import avoids a cycle

    product_service.ensure_purchasable(product)

    # 2. Prevent seller from bargaining on their own product
    if product.seller_profile and product.seller_profile.user_id == buyer.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Store owners cannot initiate a bargain on their own products.",
        )

    if not product.bargaining_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The seller does not accept price offers for this product.",
        )

    # 3. Resolve the variant (default variant for simple products) and its price
    variant = await product_service.resolve_variant(db, product, schema.variant_id)
    if variant.stock_quantity < schema.quantity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Requested quantity ({schema.quantity}) exceeds available stock ({variant.stock_quantity}).",
        )
    original_price_paisa = variant.price_paisa
    _check_floor(variant, schema.offered_price_paisa)

    # 4. Validate offer amount
    if schema.offered_price_paisa >= original_price_paisa:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Offered price must be strictly lower than original price ({original_price_paisa} Paisa).",
        )

    # 5. Sessions past their 24 h window are closed first, so they never block a new one.
    await expire_stale_sessions(db, buyer_id=buyer.id, variant_id=variant.id)
    active_stmt = select(BargainSession).where(
        BargainSession.product_id == product.id,
        BargainSession.variant_id == variant.id,
        BargainSession.buyer_id == buyer.id,
        BargainSession.status.in_(["pending", "countered"]),
        BargainSession.expires_at > datetime.now(timezone.utc),
    )
    active_res = await db.execute(active_stmt)
    if active_res.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An active bargaining session already exists for this product.",
        )

    # 6. Create session (and auto-approve if within seller's automatic discount allowance
    #    while strictly above min_bargain_price_paisa)
    allowance = getattr(variant, "auto_bargain_allowance_paisa", None)
    auto_approved = False
    if allowance is not None and allowance > 0:
        auto_floor = original_price_paisa - allowance
        if variant.min_bargain_price_paisa is not None:
            auto_floor = max(auto_floor, variant.min_bargain_price_paisa)
        if schema.offered_price_paisa >= auto_floor:
            auto_approved = True

    session = BargainSession(
        product_id=product.id,
        variant_id=variant.id,
        buyer_id=buyer.id,
        seller_id=product.seller_id,
        original_price_paisa=original_price_paisa,
        status="accepted" if auto_approved else "pending",
        final_agreed_price_paisa=schema.offered_price_paisa if auto_approved else None,
    )
    db.add(session)
    try:
        await db.flush()
    except IntegrityError:
        # A concurrent request created the active session first (unique partial index).
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An active bargaining session already exists for this product.",
        )

    # 7. Add initial offer
    offer = BargainOffer(
        session_id=session.id,
        sender_id=buyer.id,
        offered_price_paisa=schema.offered_price_paisa,
        note=privacy_service.mask_contact_details(schema.note)[0],
    )
    db.add(offer)
    if auto_approved:
        await notification_service.create_notification(
            db,
            user_id=buyer.id,
            title="Offer automatically accepted",
            message=(
                f"Your offer of {schema.offered_price_paisa / 100:,.2f} PKR for '{product.title}' "
                "was automatically accepted within the seller's discount allowance."
            ),
            notification_type="bargain",
            reference_id=str(session.id),
        )
    if product.seller_profile is not None:
        await notification_service.create_notification(
            db,
            user_id=product.seller_profile.user_id,
            title="Offer auto-accepted" if auto_approved else "New price offer",
            message=(
                f"A buyer's offer of {schema.offered_price_paisa / 100:,.2f} PKR for '{product.title}' "
                + ("was auto-accepted by your discount allowance." if auto_approved else "awaits your decision.")
            ),
            notification_type="bargain",
            reference_id=str(session.id),
        )
    await db.commit()

    return await get_bargain_session_by_id(db, session.id)


async def get_bargain_session_by_id(
    db: AsyncSession,
    session_id: uuid.UUID,
    refresh: bool = False,
) -> BargainSession:
    """Fetch session with offers and participants."""
    stmt = (
        select(BargainSession)
        .where(BargainSession.id == session_id)
        .options(
            selectinload(BargainSession.offers),
            selectinload(BargainSession.product),
            selectinload(BargainSession.variant),
            selectinload(BargainSession.seller),
            selectinload(BargainSession.buyer),
        )
    )
    if refresh:
        stmt = stmt.execution_options(populate_existing=True)
    res = await db.execute(stmt)
    session = res.scalar_one_or_none()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bargain session {session_id} not found.",
        )
    return session


async def respond_to_bargain(
    db: AsyncSession,
    user: User,
    session_id: uuid.UUID,
    schema: BargainRespondRequest,
) -> BargainSession:
    """Respond to an active bargain session (accept, counter, or reject)."""
    # Row lock: two simultaneous responses (e.g. accept + counter) cannot both apply.
    locked = await db.scalar(select(BargainSession.id).where(BargainSession.id == session_id).with_for_update())
    if locked is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Bargain session {session_id} not found.")
    session = await get_bargain_session_by_id(db, session_id, refresh=True)

    # Check expiration
    if session.expires_at < datetime.now(timezone.utc):
        if session.status in OPEN_STATUSES:
            session.status = "expired"
            await notification_service.create_notification(
                db,
                user_id=session.buyer_id,
                title="Bargain offer expired",
                message="Your bargaining session expired after 24 hours without agreement.",
                notification_type="bargain",
                reference_id=str(session.id),
            )
            if session.seller and session.seller.user_id is not None:
                await notification_service.create_notification(
                    db,
                    user_id=session.seller.user_id,
                    title="Bargain offer expired",
                    message="A bargaining session expired after 24 hours.",
                    notification_type="bargain",
                    reference_id=str(session.id),
                )
            await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This bargaining session has expired.",
        )

    if session.status in FINAL_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Bargain session is already finalized with status '{session.status}'.",
        )

    # Participant verification
    is_buyer = (session.buyer_id == user.id)
    is_seller = (session.seller and session.seller.user_id == user.id)

    if not is_buyer and not is_seller:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a participant in this bargaining session.",
        )

    if not session.offers:
        raise HTTPException(status_code=400, detail="No offers found in this session.")
    latest_offer = session.offers[-1]

    # Negotiation alternates: only the party who did NOT make the latest offer may
    # accept it or answer it with a counter-offer (audit C-2). Either party may reject.
    if schema.action in ("accept", "counter") and latest_offer.sender_id == user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot accept or counter your own latest offer; wait for the other party.",
        )

    if schema.action == "accept":
        session.final_agreed_price_paisa = latest_offer.offered_price_paisa
        session.status = "accepted"

    elif schema.action == "counter":
        if not schema.counter_price_paisa:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A counter price must be provided when countering.",
            )
        if schema.counter_price_paisa >= session.original_price_paisa:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Counter price must be lower than original price.",
            )
        if is_buyer and session.variant is not None:
            _check_floor(session.variant, schema.counter_price_paisa)

        counter_offer = BargainOffer(
            session_id=session.id,
            sender_id=user.id,
            offered_price_paisa=schema.counter_price_paisa,
            note=privacy_service.mask_contact_details(schema.note)[0],
        )
        db.add(counter_offer)
        session.status = "countered"

    elif schema.action == "reject":
        session.status = "rejected"

    elif schema.action == "cancel":
        if not is_buyer:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the buyer who initiated this offer can cancel it.",
            )
        session.status = "cancelled"

    recipient_id = session.seller.user_id if is_buyer else session.buyer_id
    if recipient_id is not None:
        verb = {
            "accept": "accepted",
            "counter": "countered",
            "reject": "rejected",
            "cancel": "cancelled",
        }[schema.action]
        await notification_service.create_notification(
            db,
            user_id=recipient_id,
            title=f"Offer {verb}",
            message=f"Your bargaining session was {verb}.",
            notification_type="bargain",
            reference_id=str(session.id),
        )

    await db.commit()
    return await get_bargain_session_by_id(db, session.id)


async def list_buyer_bargains(
    db: AsyncSession,
    buyer_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[BargainSession]:
    """Retrieve all bargaining sessions started by a buyer."""
    if await expire_stale_sessions(db, buyer_id=buyer_id):
        await db.commit()
    stmt = (
        select(BargainSession)
        .where(BargainSession.buyer_id == buyer_id)
        .options(selectinload(BargainSession.offers))
        .order_by(BargainSession.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    res = await db.execute(stmt)
    return res.scalars().all()


async def list_seller_bargains(
    db: AsyncSession,
    seller_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[BargainSession]:
    """Retrieve all bargaining sessions received by a seller storefront."""
    if await expire_stale_sessions(db, seller_id=seller_id):
        await db.commit()
    stmt = (
        select(BargainSession)
        .where(BargainSession.seller_id == seller_id)
        .options(selectinload(BargainSession.offers))
        .order_by(BargainSession.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    res = await db.execute(stmt)
    return res.scalars().all()
