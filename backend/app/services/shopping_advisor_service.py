"""Personal Shopping Advisor (AI Assistant B) Service Layer.

Completely separate from Assistant A (Buyer-Seller Communication Assistant).
Helps buyers narrow down requirements (budget, city, color, size, occasion),
searches PakFind's real catalog, explains why items match, and generates
buyer-confirmed cart drafts. Never invents products, prices, or stock.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.services.llm_client import generate_completion, is_llm_configured
from app.models.product import Product
from app.models.shopping_advisor import ShoppingAdvisorMessage, ShoppingAdvisorSession
from app.models.user import User
from app.schemas.order import CartItemCreate
from app.schemas.search import ProductSearchSummary, SearchFilterParams
from app.schemas.shopping_advisor import (
    AdvisorCartDraftLine,
    AdvisorCartDraftRequest,
    AdvisorCartDraftResponse,
    AdvisorGuestTurnRequest,
    AdvisorMessageRequest,
    AdvisorRecommendationItem,
    AdvisorSessionCreateRequest,
    AdvisorTurnResponse,
)
from app.services import cart_service, product_service, query_parser, search_service


def _provider_status() -> Tuple[str, str]:
    """Return (provider_name, ai_capability_status) based on real LLM configuration."""
    if settings.LLM_PROVIDER != "none" and settings.LLM_API_KEY:
        return f"{settings.LLM_PROVIDER}_shopping_advisor", "configured_external_ai"
    return "deterministic_catalog_advisor", "pending_external_ai"


def _format_pkr(paisa: Optional[int]) -> str:
    if paisa is None:
        return "Price on brand site"
    return f"Rs {paisa // 100:,}"


def _build_reason(item: ProductSearchSummary, prefs: dict[str, Any]) -> str:
    reasons: List[str] = []
    if item.base_price_paisa is not None:
        if prefs.get("budget_max_paisa") and item.base_price_paisa <= prefs["budget_max_paisa"]:
            reasons.append(f"Within your {_format_pkr(prefs['budget_max_paisa'])} budget ({_format_pkr(item.base_price_paisa)})")
        else:
            reasons.append(f"Listed at {_format_pkr(item.base_price_paisa)}")
    if prefs.get("city") and item.seller_city.lower() == str(prefs["city"]).lower():
        reasons.append(f"Local seller in {item.seller_city}")
    elif item.seller_city:
        reasons.append(f"From {item.seller_name} ({item.seller_city})")
    if item.in_stock:
        reasons.append(f"Stock status: {item.availability_status.replace('_', ' ')}")
    else:
        reasons.append("Currently out of stock / unconfirmed")
    return "; ".join(reasons) + "."


@dataclass
class _GuestAdvisorState:
    """In-memory stand-in for a session when a visitor is not signed in (nothing is stored)."""

    id: Optional[uuid.UUID] = None
    budget_min_paisa: Optional[int] = None
    budget_max_paisa: Optional[int] = None
    preferred_city: Optional[str] = None
    extracted_preferences: dict[str, Any] = field(default_factory=dict)


# Preference keys a guest client may send back between turns (anything else is dropped).
GUEST_PREFERENCE_KEYS = frozenset({"color", "size", "occasion", "style", "brand_hint", "category_hint", "last_query"})


async def _run_advisor_turn(
    db: AsyncSession,
    session: ShoppingAdvisorSession | _GuestAdvisorState,
    user_message: str,
    *,
    budget_min_paisa: Optional[int] = None,
    budget_max_paisa: Optional[int] = None,
    preferred_city: Optional[str] = None,
    persist: bool = True,
) -> AdvisorTurnResponse:
    parsed = query_parser.parse_natural_query(user_message)

    prefs: dict[str, Any] = dict(session.extracted_preferences or {})
    if budget_min_paisa is not None:
        session.budget_min_paisa = budget_min_paisa
    elif parsed.min_price_paisa is not None:
        session.budget_min_paisa = parsed.min_price_paisa

    if budget_max_paisa is not None:
        session.budget_max_paisa = budget_max_paisa
    elif parsed.max_price_paisa is not None:
        session.budget_max_paisa = parsed.max_price_paisa

    if preferred_city:
        session.preferred_city = preferred_city.strip()
    elif parsed.city:
        session.preferred_city = parsed.city

    for k, v in (
        ("color", parsed.color),
        ("size", parsed.size),
        ("occasion", parsed.occasion),
        ("style", parsed.style),
        ("brand_hint", parsed.brand_hint),
        ("category_hint", parsed.category_hint),
        ("last_query", parsed.residual_query or user_message),
    ):
        if v:
            prefs[k] = v
    if session.budget_min_paisa is not None:
        prefs["budget_min_paisa"] = session.budget_min_paisa
    if session.budget_max_paisa is not None:
        prefs["budget_max_paisa"] = session.budget_max_paisa
    if session.preferred_city:
        prefs["city"] = session.preferred_city
    session.extracted_preferences = prefs

    # Search real catalog
    search_params = SearchFilterParams(
        query=parsed.residual_query or user_message,
        min_price_paisa=session.budget_min_paisa,
        max_price_paisa=session.budget_max_paisa,
        city=session.preferred_city,
        color=prefs.get("color"),
        size=prefs.get("size"),
        occasion=prefs.get("occasion"),
        style=prefs.get("style"),
        smart_parse=True,
        in_stock_only=False,
        sort_by="price_asc" if parsed.budget_preference == "affordable" else "relevance",
        page=1,
        page_size=5,
    )
    search_res = await search_service.search_products(db, search_params)

    recommendations = [
        AdvisorRecommendationItem(
            product_id=item.id,
            title=item.title,
            slug=item.slug,
            price_paisa=item.base_price_paisa,
            seller_name=item.seller_name,
            seller_city=item.seller_city,
            in_stock=item.in_stock,
            availability_status=item.availability_status,
            listing_type=item.listing_type,
            reason=_build_reason(item, prefs),
            primary_image_url=item.primary_image_url,
            external_url=item.external_url,
        )
        for item in search_res.items
    ]

    follow_ups: List[str] = []
    if session.budget_max_paisa is None:
        follow_ups.append("What is your maximum budget in PKR?")
    if not session.preferred_city:
        follow_ups.append("Which city are you shopping in (e.g., Lahore, Karachi, Islamabad)?")
    if not prefs.get("size") and not prefs.get("color"):
        follow_ups.append("Do you have a preferred size or color?")

    provider_name, capability_status = _provider_status()

    if recommendations:
        top_titles = ", ".join(r.title for r in recommendations[:3])
        reply = (
            f"I found {search_res.total} matching product(s) in PakFind's verified catalog. "
            f"Top options include: {top_titles}. "
            "Review the recommendations below and confirm if you would like to draft any into your cart."
        )
    else:
        reply = (
            "I could not find exact matches in the current PakFind catalog for those filters. "
            "Try broadening your budget, removing the city filter, or describing the product differently."
        )

    if is_llm_configured():
        catalog_ctx = "\n".join(
            f"- {r.title} ({_format_pkr(r.price_paisa)}, {r.seller_city}, in_stock={r.in_stock})"
            for r in recommendations[:5]
        ) or "No exact catalog matches."
        llm_res = await generate_completion(
            system_prompt=(
                "You are PakFind's Personal Shopping Advisor. Summarize ONLY the verified catalog items provided. "
                "Never invent prices, stock, or delivery details. Remind the buyer they must confirm before adding to cart."
            ),
            user_prompt=f"User request: {user_message}\nVerified matches:\n{catalog_ctx}",
            max_tokens=220,
        )
        if llm_res and llm_res.text.strip():
            reply = llm_res.text.strip()
        else:
            provider_name, capability_status = "deterministic_catalog_advisor", "pending_external_ai"

    if persist:
        db.add(
            ShoppingAdvisorMessage(
                session_id=session.id,
                role="user",
                content=user_message,
                recommended_product_ids=None,
            )
        )
        db.add(
            ShoppingAdvisorMessage(
                session_id=session.id,
                role="assistant",
                content=reply,
                recommended_product_ids=[str(r.product_id) for r in recommendations],
            )
        )
        await db.commit()

    return AdvisorTurnResponse(
        session_id=session.id,
        reply=reply,
        provider_name=provider_name,
        ai_capability_status=capability_status,
        extracted_preferences=prefs,
        recommendations=recommendations,
        follow_up_questions=follow_ups,
    )


async def create_session(
    db: AsyncSession,
    buyer: User,
    payload: AdvisorSessionCreateRequest,
) -> tuple[ShoppingAdvisorSession, Optional[AdvisorTurnResponse]]:
    title = (payload.title or (payload.initial_message[:80] if payload.initial_message else "Shopping Advice Session")).strip()
    session = ShoppingAdvisorSession(
        user_id=buyer.id,
        title=title,
        budget_min_paisa=payload.budget_min_paisa,
        budget_max_paisa=payload.budget_max_paisa,
        preferred_city=payload.preferred_city.strip() if payload.preferred_city else None,
    )
    db.add(session)
    await db.flush()

    turn: Optional[AdvisorTurnResponse] = None
    if payload.initial_message:
        turn = await _run_advisor_turn(
            db,
            session,
            payload.initial_message,
            budget_min_paisa=payload.budget_min_paisa,
            budget_max_paisa=payload.budget_max_paisa,
            preferred_city=payload.preferred_city,
        )
    else:
        await db.commit()

    refetched = await get_session(db, buyer, session.id)
    return refetched, turn


async def list_sessions(
    db: AsyncSession,
    buyer: User,
    limit: int = 20,
    offset: int = 0,
) -> List[ShoppingAdvisorSession]:
    stmt = (
        select(ShoppingAdvisorSession)
        .where(ShoppingAdvisorSession.user_id == buyer.id)
        .options(selectinload(ShoppingAdvisorSession.messages))
        .order_by(ShoppingAdvisorSession.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list((await db.execute(stmt)).scalars().all())


async def get_session(
    db: AsyncSession,
    buyer: User,
    session_id: uuid.UUID,
) -> ShoppingAdvisorSession:
    stmt = (
        select(ShoppingAdvisorSession)
        .where(
            ShoppingAdvisorSession.id == session_id,
            ShoppingAdvisorSession.user_id == buyer.id,
        )
        .options(selectinload(ShoppingAdvisorSession.messages))
        .execution_options(populate_existing=True)
    )
    session = (await db.execute(stmt)).scalar_one_or_none()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Shopping advisor session not found.",
        )
    return session


async def send_message(
    db: AsyncSession,
    buyer: User,
    session_id: uuid.UUID,
    payload: AdvisorMessageRequest,
) -> AdvisorTurnResponse:
    session = await get_session(db, buyer, session_id)
    return await _run_advisor_turn(
        db,
        session,
        payload.message,
        budget_min_paisa=payload.budget_min_paisa,
        budget_max_paisa=payload.budget_max_paisa,
        preferred_city=payload.preferred_city,
    )


async def create_cart_draft(
    db: AsyncSession,
    buyer: User,
    session_id: uuid.UUID,
    payload: AdvisorCartDraftRequest,
) -> AdvisorCartDraftResponse:
    """Validate recommended items against live stock and only add to cart if buyer_confirmed=True."""
    await get_session(db, buyer, session_id)

    lines: List[AdvisorCartDraftLine] = []
    subtotal = 0

    for item in payload.items:
        product = (
            await db.execute(
                select(Product)
                .where(Product.id == item.product_id)
                .options(selectinload(Product.seller_profile), selectinload(Product.variants))
            )
        ).scalar_one_or_none()
        product_service.ensure_purchasable(product)
        variant = await product_service.resolve_variant(db, product, item.variant_id)
        in_stock = variant.is_active and variant.stock_quantity >= item.quantity
        unit_price = variant.price_paisa
        line_total = unit_price * item.quantity
        subtotal += line_total

        added = False
        if payload.buyer_confirmed:
            await cart_service.add_item_to_cart(
                db,
                buyer,
                CartItemCreate(
                    product_id=product.id,
                    variant_id=variant.id,
                    quantity=item.quantity,
                ),
            )
            added = True

        lines.append(
            AdvisorCartDraftLine(
                product_id=product.id,
                variant_id=variant.id,
                title=product.title,
                unit_price_paisa=unit_price,
                quantity=item.quantity,
                line_total_paisa=line_total,
                in_stock=in_stock,
                added_to_cart=added,
            )
        )

    msg = (
        f"Added {len(lines)} confirmed item(s) to your shopping cart."
        if payload.buyer_confirmed
        else "Cart draft prepared. Set buyer_confirmed=true to add these items to your cart."
    )
    return AdvisorCartDraftResponse(
        session_id=session_id,
        buyer_confirmed=payload.buyer_confirmed,
        lines=lines,
        estimated_subtotal_paisa=subtotal,
        message=msg,
    )


async def guest_turn(db: AsyncSession, payload: AdvisorGuestTurnRequest) -> AdvisorTurnResponse:
    """One advisor turn for a visitor who is not signed in.

    Same catalogue-only logic as a saved session, but nothing is written to the database: the client
    sends back the preferences from the previous turn. Cart drafts still require an account.
    """
    prefs = {
        k: str(v)[:120]
        for k, v in (payload.preferences or {}).items()
        if k in GUEST_PREFERENCE_KEYS and isinstance(v, (str, int, float)) and str(v).strip()
    }
    state = _GuestAdvisorState(
        budget_min_paisa=payload.budget_min_paisa,
        budget_max_paisa=payload.budget_max_paisa,
        preferred_city=payload.preferred_city.strip() if payload.preferred_city else None,
        extracted_preferences=prefs,
    )
    return await _run_advisor_turn(
        db,
        state,
        payload.message,
        budget_min_paisa=payload.budget_min_paisa,
        budget_max_paisa=payload.budget_max_paisa,
        preferred_city=payload.preferred_city,
        persist=False,
    )
