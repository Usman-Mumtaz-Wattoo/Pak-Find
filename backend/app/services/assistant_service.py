"""Buyer-Seller Communication Assistant & Seller Confirmation Workflow (Milestone E)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, undefer

from app.models.enquiry import EnquiryMessage, ProductEnquiry
from app.models.product import Product
from app.models.seller import SellerProfile
from app.models.user import User
from app.schemas.enquiry import ProductAvailabilityConfirmRequest, SellerEnquiryConfirmRequest
from app.services import (
    ai_provider,
    availability_service,
    notification_service,
    privacy_service,
    product_service,
)


class AssistantAskRequest(BaseModel):
    """Buyer question submitted to the Buyer-Seller Communication Assistant."""

    product_id: Optional[uuid.UUID] = None
    product_slug: Optional[str] = Field(default=None, max_length=220)
    question: str = Field(..., min_length=3, max_length=1000)


class AssistantAskResponse(BaseModel):
    """Structured response from the Buyer-Seller Communication Assistant."""

    product_id: uuid.UUID
    product_title: str
    question_topic: str
    resolution_status: str  # "answered_from_verified_listing" | "awaiting_seller_confirmation" | "confirmed_unavailable"
    answer: str
    availability_status: str
    availability_confirmed_at: Optional[datetime] = None
    availability_source: Optional[str] = None
    available_sizes: List[str] = []
    available_colors: List[str] = []
    seller_confirmation_requested: bool = False
    duplicate_prevented: bool = False
    enquiry_id: Optional[uuid.UUID] = None
    provider_name: str
    ai_capability_status: str


async def _has_confirmation_columns(db: AsyncSession) -> bool:
    """True when migration b3c4d5e6f7a8 columns exist on this database."""
    from sqlalchemy import text

    res = await db.execute(
        text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'products' AND column_name = 'stock_confirmed_at' LIMIT 1"
        )
    )
    return res.scalar_one_or_none() is not None


async def _load_product(
    db: AsyncSession,
    *,
    product_id: Optional[uuid.UUID],
    product_slug: Optional[str],
) -> Product:
    if not product_id and not product_slug:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Either product_id or product_slug is required.",
        )
    opts = [
        selectinload(Product.variants),
        selectinload(Product.seller_profile).selectinload(SellerProfile.delivery_zones),
    ]
    if await _has_confirmation_columns(db):
        opts.extend([undefer(Product.stock_confirmed_at), undefer(Product.stock_confirmed_source)])
    stmt = select(Product).options(*opts)
    if product_id:
        stmt = stmt.where(Product.id == product_id)
    else:
        stmt = stmt.where(Product.slug == (product_slug or "").strip().lower())
    product = (await db.execute(stmt)).scalar_one_or_none()
    product_service.ensure_purchasable(product)
    return product


def _format_pkr(paisa: int) -> str:
    return f"Rs {paisa // 100:,}"


async def ask_product_assistant(
    db: AsyncSession,
    buyer: User,
    payload: AssistantAskRequest,
) -> AssistantAskResponse:
    """Handle buyer product question: check verified data first, else request seller confirmation."""
    product = await _load_product(db, product_id=payload.product_id, product_slug=payload.product_slug)
    if product.seller_profile and product.seller_profile.user_id == buyer.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Sellers cannot submit assistant confirmation requests on their own products.",
        )

    provider = ai_provider.get_ai_provider()
    analysis = provider.classify_question(payload.question)
    avail = availability_service.compute_product_availability(product)
    sizes, colors = availability_service.extract_variant_attributes(product.variants)

    # Check if verified listing data directly answers the question without needing seller confirmation
    answered_answer: Optional[str] = None
    resolution_status = "awaiting_seller_confirmation"

    if avail.status == "confirmed_unavailable" and analysis.topic in ("availability", "size", "color", "variants"):
        resolution_status = "confirmed_unavailable"
        answered_answer = (
            f"'{product.title}' is currently marked unavailable by the seller/inventory "
            f"(source: {avail.source or 'inventory'})."
        )
    elif analysis.topic == "price":
        bargain_note = " Bargaining is enabled on this product." if product.bargaining_enabled else ""
        answered_answer = f"The listed price for '{product.title}' is {_format_pkr(product.base_price_paisa)}.{bargain_note}"
        resolution_status = "answered_from_verified_listing"
    elif analysis.topic == "delivery" and product.seller_profile and product.seller_profile.delivery_zones:
        zones = product.seller_profile.delivery_zones
        matched = (
            [z for z in zones if analysis.requested_city and z.city.lower() == analysis.requested_city.lower()]
            if analysis.requested_city
            else zones
        )
        if matched:
            fees = ", ".join(f"{z.city} ({z.area}): {_format_pkr(z.fee_paisa)}" for z in matched[:3])
            answered_answer = f"Seller delivery rates: {fees}."
            resolution_status = "answered_from_verified_listing"
    elif analysis.topic == "availability" and avail.status == "recently_confirmed":
        ts = avail.confirmed_at.strftime("%Y-%m-%d %H:%M UTC") if avail.confirmed_at else "recently"
        answered_answer = (
            f"'{product.title}' is in stock and was recently confirmed on {ts} "
            f"(source: {avail.source or 'seller'})."
        )
        resolution_status = "answered_from_verified_listing"
    elif analysis.topic == "size" and avail.status == "recently_confirmed":
        if analysis.requested_size and analysis.requested_size in sizes:
            answered_answer = f"Size {analysis.requested_size} is in stock and recently confirmed."
            resolution_status = "answered_from_verified_listing"
        elif sizes and not analysis.requested_size:
            answered_answer = f"Recently confirmed sizes in stock: {', '.join(sizes)}."
            resolution_status = "answered_from_verified_listing"
    elif analysis.topic == "color" and avail.status == "recently_confirmed":
        if analysis.requested_color and analysis.requested_color in colors:
            answered_answer = f"Color {analysis.requested_color} is in stock and recently confirmed."
            resolution_status = "answered_from_verified_listing"
        elif colors and not analysis.requested_color:
            answered_answer = f"Recently confirmed colors in stock: {', '.join(colors)}."
            resolution_status = "answered_from_verified_listing"

    if answered_answer is not None:
        return AssistantAskResponse(
            product_id=product.id,
            product_title=product.title,
            question_topic=analysis.topic,
            resolution_status=resolution_status,
            answer=answered_answer,
            availability_status=avail.status,
            availability_confirmed_at=avail.confirmed_at,
            availability_source=avail.source,
            available_sizes=sizes,
            available_colors=colors,
            seller_confirmation_requested=False,
            duplicate_prevented=False,
            enquiry_id=None,
            provider_name=analysis.provider_name,
            ai_capability_status=analysis.ai_capability_status,
        )

    # Information is missing, unconfirmed, or outdated -> initiate seller confirmation request
    # Prevent duplicate pending confirmation requests from the same buyer on the same product + topic
    existing_stmt = select(ProductEnquiry).where(
        ProductEnquiry.product_id == product.id,
        ProductEnquiry.buyer_id == buyer.id,
        ProductEnquiry.question_topic == analysis.topic,
        ProductEnquiry.status.in_(("open", "awaiting_seller")),
    )
    existing = (await db.execute(existing_stmt)).scalar_one_or_none()
    if existing is not None:
        return AssistantAskResponse(
            product_id=product.id,
            product_title=product.title,
            question_topic=analysis.topic,
            resolution_status="awaiting_seller_confirmation",
            answer=(
                "A confirmation request for this topic is already pending with the seller. "
                "You will be notified as soon as the seller replies."
            ),
            availability_status=avail.status,
            availability_confirmed_at=avail.confirmed_at,
            availability_source=avail.source,
            available_sizes=sizes,
            available_colors=colors,
            seller_confirmation_requested=True,
            duplicate_prevented=True,
            enquiry_id=existing.id,
            provider_name=analysis.provider_name,
            ai_capability_status=analysis.ai_capability_status,
        )

    masked_q, _ = privacy_service.mask_contact_details(payload.question)
    attr_parts = [p for p in (analysis.requested_size, analysis.requested_color, analysis.requested_city) if p]
    requested_attr = ", ".join(attr_parts) if attr_parts else None
    subject = f"Confirmation request ({analysis.topic}): {product.title}"[:200]

    enquiry = ProductEnquiry(
        product_id=product.id,
        buyer_id=buyer.id,
        seller_id=product.seller_id,
        subject=subject,
        status="awaiting_seller",
        enquiry_type="availability_confirmation",
        question_topic=analysis.topic,
        requested_attribute=requested_attr,
    )
    db.add(enquiry)
    await db.flush()

    msg = EnquiryMessage(
        enquiry_id=enquiry.id,
        sender_id=buyer.id,
        message_body=masked_q,
        is_read=False,
    )
    db.add(msg)

    if product.seller_profile is not None:
        await notification_service.create_notification(
            db,
            user_id=product.seller_profile.user_id,
            title="Availability / product confirmation requested",
            message=f"A buyer asked about '{product.title}' ({analysis.topic}): {masked_q[:120]}",
            notification_type="enquiry",
            reference_id=str(enquiry.id),
        )
    await db.commit()

    return AssistantAskResponse(
        product_id=product.id,
        product_title=product.title,
        question_topic=analysis.topic,
        resolution_status="awaiting_seller_confirmation",
        answer=(
            "The listing information is currently unconfirmed or missing that detail. "
            "I have sent a confirmation request to the seller and will notify you once they respond."
        ),
        availability_status=avail.status,
        availability_confirmed_at=avail.confirmed_at,
        availability_source=avail.source,
        available_sizes=sizes,
        available_colors=colors,
        seller_confirmation_requested=True,
        duplicate_prevented=False,
        enquiry_id=enquiry.id,
        provider_name=analysis.provider_name,
        ai_capability_status=analysis.ai_capability_status,
    )


async def seller_confirm_enquiry(
    db: AsyncSession,
    seller_user: User,
    enquiry_id: uuid.UUID,
    payload: SellerEnquiryConfirmRequest,
) -> ProductEnquiry:
    """Record seller's actual confirmation + message reply and notify the buyer."""
    stmt = (
        select(ProductEnquiry)
        .where(ProductEnquiry.id == enquiry_id)
        .options(
            selectinload(ProductEnquiry.seller),
            selectinload(ProductEnquiry.product),
            selectinload(ProductEnquiry.messages),
        )
    )
    enquiry = (await db.execute(stmt)).scalar_one_or_none()
    if not enquiry:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Enquiry not found.")
    if not enquiry.seller or enquiry.seller.user_id != seller_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owning seller can confirm this enquiry.",
        )

    now = datetime.now(timezone.utc)
    masked_body, _ = privacy_service.mask_contact_details(payload.message_body)

    msg = EnquiryMessage(
        enquiry_id=enquiry.id,
        sender_id=seller_user.id,
        message_body=masked_body,
        is_read=False,
    )
    db.add(msg)

    enquiry.confirmed_available = payload.confirmed_available
    enquiry.confirmed_at = now
    enquiry.confirmation_source = "seller_dashboard"
    if payload.confirmed_available is True:
        enquiry.status = "confirmed"
    elif payload.confirmed_available is False:
        enquiry.status = "unavailable"
    else:
        enquiry.status = "confirmed"

    if enquiry.product is not None and payload.confirmed_available is not None:
        enquiry.product.stock_confirmed_at = now
        enquiry.product.stock_confirmed_source = "seller_enquiry_reply"

    await notification_service.create_notification(
        db,
        user_id=enquiry.buyer_id,
        title="Seller confirmed your product question",
        message=f"Seller replied on '{enquiry.product.title if enquiry.product else 'product'}': {masked_body[:120]}",
        notification_type="enquiry",
        reference_id=str(enquiry.id),
    )
    await db.commit()

    refetched = (
        await db.execute(
            select(ProductEnquiry)
            .where(ProductEnquiry.id == enquiry.id)
            .options(
                selectinload(ProductEnquiry.messages),
                selectinload(ProductEnquiry.product),
                selectinload(ProductEnquiry.seller),
                selectinload(ProductEnquiry.buyer),
                undefer(ProductEnquiry.enquiry_type),
                undefer(ProductEnquiry.question_topic),
                undefer(ProductEnquiry.requested_attribute),
                undefer(ProductEnquiry.confirmed_available),
                undefer(ProductEnquiry.confirmed_at),
                undefer(ProductEnquiry.confirmation_source),
            )
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    return refetched


async def seller_confirm_product_availability(
    db: AsyncSession,
    seller_user: User,
    product_id: uuid.UUID,
    payload: ProductAvailabilityConfirmRequest,
) -> dict:
    """Direct seller dashboard confirmation of product stock availability."""
    stmt = (
        select(Product)
        .where(Product.id == product_id)
        .options(selectinload(Product.seller_profile), selectinload(Product.variants))
    )
    product = (await db.execute(stmt)).scalar_one_or_none()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    if not product.seller_profile or product.seller_profile.user_id != seller_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owning seller can confirm availability for this product.",
        )

    now = datetime.now(timezone.utc)
    product.stock_confirmed_at = now
    product.stock_confirmed_source = "seller_dashboard"

    if not payload.in_stock:
        for v in product.variants:
            if v.is_active:
                v.stock_quantity = 0
    elif not any(v.is_active and v.stock_quantity > 0 for v in product.variants):
        # If seller confirms in_stock when variants were 0, set default/first active variant to 1
        for v in product.variants:
            if v.is_active:
                v.stock_quantity = 1
                break

    avail = availability_service.compute_product_availability(product, now=now)
    await db.commit()
    return {
        "product_id": str(product.id),
        "in_stock": avail.in_stock,
        "availability_status": avail.status,
        "availability_confirmed_at": avail.confirmed_at.isoformat() if avail.confirmed_at else None,
        "availability_source": avail.source,
    }
