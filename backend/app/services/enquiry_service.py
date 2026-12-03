"""Domain service layer for customer enquiries and buyer-seller messaging threads."""

from __future__ import annotations

import uuid
from typing import Sequence

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.enquiry import EnquiryMessage, ProductEnquiry
from app.models.product import Product
from app.models.user import User
from app.schemas.enquiry import ProductEnquiryCreateRequest
from app.services import notification_service, privacy_service


async def create_enquiry(
    db: AsyncSession,
    buyer: User,
    schema: ProductEnquiryCreateRequest,
) -> ProductEnquiry:
    """Submit a new product enquiry and initialize the conversation thread."""
    # 1. Fetch product and seller
    product_stmt = (
        select(Product)
        .where(Product.id == schema.product_id)
        .options(selectinload(Product.seller_profile))
    )
    prod_res = await db.execute(product_stmt)
    product = prod_res.scalar_one_or_none()
    from app.services import product_service  # local import avoids a cycle

    product_service.ensure_purchasable(product)  # verified sellers only (audit H-7)

    # 2. Prevent seller from enquiring on their own product
    if product.seller_profile and product.seller_profile.user_id == buyer.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot submit an enquiry for your own product.",
        )

    # Contact details are removed from enquiry text (privacy default, audit M-10).
    subject, _ = privacy_service.mask_contact_details(schema.subject)
    initial_message, _ = privacy_service.mask_contact_details(schema.initial_message)

    # 3. Create enquiry thread
    enquiry = ProductEnquiry(
        product_id=product.id,
        buyer_id=buyer.id,
        seller_id=product.seller_id,
        subject=subject,
        status="open",
    )
    db.add(enquiry)
    await db.flush()

    # 4. Attach initial message
    first_message = EnquiryMessage(
        enquiry_id=enquiry.id,
        sender_id=buyer.id,
        message_body=initial_message,
        is_read=False,
    )
    db.add(first_message)
    if product.seller_profile is not None:
        await notification_service.create_notification(
            db,
            user_id=product.seller_profile.user_id,
            title="New product enquiry",
            message=f"A buyer asked about '{product.title}': {subject}",
            notification_type="enquiry",
            reference_id=str(enquiry.id),
        )
    await db.commit()

    # Re-fetch full enquiry with messages
    return await get_enquiry_by_id(db, enquiry.id)


async def get_enquiry_by_id(
    db: AsyncSession,
    enquiry_id: uuid.UUID,
) -> ProductEnquiry:
    """Fetch enquiry by ID with messages and participant profiles."""
    stmt = (
        select(ProductEnquiry)
        .where(ProductEnquiry.id == enquiry_id)
        .options(
            selectinload(ProductEnquiry.messages),
            selectinload(ProductEnquiry.product),
            selectinload(ProductEnquiry.seller),
            selectinload(ProductEnquiry.buyer),
        )
    )
    res = await db.execute(stmt)
    enquiry = res.scalar_one_or_none()
    if not enquiry:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Enquiry {enquiry_id} not found.",
        )
    return enquiry


async def reply_to_enquiry(
    db: AsyncSession,
    user: User,
    enquiry_id: uuid.UUID,
    message_body: str,
) -> EnquiryMessage:
    """Append a response message to an existing enquiry thread.

    Enforces participant boundaries: only the buyer or the seller store owner can reply.
    """
    enquiry = await get_enquiry_by_id(db, enquiry_id)

    # Determine participant access
    is_buyer = (enquiry.buyer_id == user.id)
    is_seller = (enquiry.seller and enquiry.seller.user_id == user.id)

    if not is_buyer and not is_seller:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to participate in this enquiry thread.",
        )

    # Add message
    msg = EnquiryMessage(
        enquiry_id=enquiry.id,
        sender_id=user.id,
        message_body=privacy_service.mask_contact_details(message_body)[0],
        is_read=False,
    )
    db.add(msg)

    # If seller replied, update status
    if is_seller:
        enquiry.status = "replied"

    recipient_id = enquiry.buyer_id if is_seller else (enquiry.seller.user_id if enquiry.seller else None)
    if recipient_id is not None:
        await notification_service.create_notification(
            db,
            user_id=recipient_id,
            title="New reply to enquiry",
            message=f"New message on enquiry '{enquiry.subject}'.",
            notification_type="enquiry",
            reference_id=str(enquiry.id),
        )

    await db.commit()
    await db.refresh(msg)
    return msg


async def list_buyer_enquiries(
    db: AsyncSession,
    buyer_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[ProductEnquiry]:
    """Retrieve all enquiries initiated by a buyer."""
    stmt = (
        select(ProductEnquiry)
        .where(ProductEnquiry.buyer_id == buyer_id)
        .options(
            selectinload(ProductEnquiry.messages),
            selectinload(ProductEnquiry.product),
        )
        .order_by(ProductEnquiry.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    res = await db.execute(stmt)
    return res.scalars().all()


async def list_seller_enquiries(
    db: AsyncSession,
    seller_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[ProductEnquiry]:
    """Retrieve all enquiries received by a seller storefront."""
    stmt = (
        select(ProductEnquiry)
        .where(ProductEnquiry.seller_id == seller_id)
        .options(
            selectinload(ProductEnquiry.messages),
            selectinload(ProductEnquiry.product),
        )
        .order_by(ProductEnquiry.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    res = await db.execute(stmt)
    return res.scalars().all()


async def mark_enquiry_messages_read(
    db: AsyncSession,
    user: User,
    enquiry_id: uuid.UUID,
) -> int:
    """Mark all unread messages from the other participant as read."""
    from sqlalchemy import update

    enquiry = await get_enquiry_by_id(db, enquiry_id)
    is_buyer = enquiry.buyer_id == user.id
    is_seller = enquiry.seller is not None and enquiry.seller.user_id == user.id
    if not is_buyer and not is_seller:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this enquiry thread.",
        )

    stmt = (
        update(EnquiryMessage)
        .where(
            EnquiryMessage.enquiry_id == enquiry_id,
            EnquiryMessage.sender_id != user.id,
            EnquiryMessage.is_read.is_(False),
        )
        .values(is_read=True)
    )
    res = await db.execute(stmt)
    await db.commit()
    return int(res.rowcount or 0)
