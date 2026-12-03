"""AI Bargaining Assistant Service (Phase 2).

Helps buyers and sellers evaluate offers, understand catalog price context,
plan negotiation strategy, and draft polite English / Roman Urdu messages.

Safety & Integrity Rules:
- Never invents market prices (uses real PakFind catalog comparables only).
- Never reveals a seller's private ``min_bargain_price_paisa`` to a buyer.
- Never claims an offer is guaranteed to be accepted.
- Never autonomously submits, accepts, rejects, or finalizes any offer.
- Reports ``ai_capability_status="pending_external_ai"`` when no external LLM
  credentials are configured, using deterministic catalog-backed logic.
"""

from __future__ import annotations

import statistics
import uuid
from typing import List, Literal, Optional

from fastapi import HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.models.bargain import BargainSession
from app.models.product import Product
from app.models.seller import SellerProfile
from app.models.user import User
from app.services.llm_client import generate_completion, is_llm_configured
from app.schemas.limits import MAX_PAISA
from app.services import bargain_service, product_service


class BargainAdviseRequest(BaseModel):
    role: Literal["buyer", "seller"]
    product_id: uuid.UUID
    variant_id: Optional[uuid.UUID] = None
    session_id: Optional[uuid.UUID] = None
    quantity: int = Field(default=1, ge=1, le=20)
    buyer_budget_paisa: Optional[int] = Field(default=None, ge=1, le=MAX_PAISA)
    incoming_offer_paisa: Optional[int] = Field(default=None, ge=1, le=MAX_PAISA)
    tone: Literal["polite", "firm", "friendly"] = "polite"


class BargainAdviseResponse(BaseModel):
    role: Literal["buyer", "seller"]
    product_id: uuid.UUID
    product_title: str
    listed_price_paisa: int
    quantity: int
    comparable_listings_count: int
    comparable_min_paisa: Optional[int] = None
    comparable_median_paisa: Optional[int] = None
    price_assessment: str
    suggested_offer_paisa: Optional[int] = None
    strategy_explanation: str
    draft_messages: List[str] = Field(default_factory=list)
    acceptance_guaranteed: bool = False
    autonomous_action_taken: bool = False
    provider_name: str
    ai_capability_status: str


def _fmt_pkr(paisa: int) -> str:
    return f"Rs {paisa // 100:,}"


def _provider_meta() -> tuple[str, str]:
    if settings.LLM_PROVIDER != "none" and settings.LLM_API_KEY:
        return f"{settings.LLM_PROVIDER}_bargain_assistant", "configured_external_ai"
    return "deterministic_bargain_advisor", "pending_external_ai"


async def advise_bargain(
    db: AsyncSession,
    user: User,
    payload: BargainAdviseRequest,
) -> BargainAdviseResponse:
    product = (
        await db.execute(
            select(Product)
            .where(Product.id == payload.product_id)
            .options(selectinload(Product.seller_profile), selectinload(Product.variants))
        )
    ).scalar_one_or_none()
    product_service.ensure_purchasable(product)
    variant = await product_service.resolve_variant(db, product, payload.variant_id)
    listed_price = variant.price_paisa

    session: Optional[BargainSession] = None
    if payload.session_id is not None:
        session = await bargain_service.get_bargain_session_by_id(db, payload.session_id)
        if session.product_id != product.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Session does not belong to the specified product.",
            )

    # Real comparable listings in the same category (excluding this product)
    comp_stmt = (
        select(Product.base_price_paisa)
        .join(SellerProfile, Product.seller_id == SellerProfile.id)
        .where(
            Product.category_id == product.category_id,
            Product.id != product.id,
            Product.is_published.is_(True),
            Product.is_active.is_(True),
            SellerProfile.verification_status == "verified",
        )
        .limit(50)
    )
    comp_prices = [int(p) for p in (await db.execute(comp_stmt)).scalars().all() if p and p > 0]
    comp_count = len(comp_prices)
    comp_min = min(comp_prices) if comp_prices else None
    comp_median = int(statistics.median(comp_prices)) if comp_prices else None

    provider_name, capability_status = _provider_meta()

    if payload.role == "buyer":
        if session is not None and session.buyer_id != user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your bargain session.")
        if product.seller_profile and product.seller_profile.user_id == user.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Store owners cannot request buyer bargaining advice on their own products.",
            )
        if not product.bargaining_enabled:
            return BargainAdviseResponse(
                role="buyer",
                product_id=product.id,
                product_title=product.title,
                listed_price_paisa=listed_price,
                quantity=payload.quantity,
                comparable_listings_count=comp_count,
                comparable_min_paisa=comp_min,
                comparable_median_paisa=comp_median,
                price_assessment="Bargaining is disabled by the seller on this product.",
                suggested_offer_paisa=None,
                strategy_explanation="This seller sells at a fixed listed price. Consider comparing other sellers if needed.",
                draft_messages=[],
                provider_name=provider_name,
                ai_capability_status=capability_status,
            )

        if comp_median is not None:
            if listed_price <= comp_median:
                assessment = (
                    f"Listed at {_fmt_pkr(listed_price)}, which is at or below the PakFind category "
                    f"median ({_fmt_pkr(comp_median)} across {comp_count} listings)."
                )
            else:
                assessment = (
                    f"Listed at {_fmt_pkr(listed_price)}, above the PakFind category median "
                    f"({_fmt_pkr(comp_median)} across {comp_count} listings)."
                )
        else:
            assessment = (
                f"Listed at {_fmt_pkr(listed_price)}. No comparable active listings were found in this "
                "category on PakFind to benchmark against."
            )

        # Sensible initial/counter offer: 85%-90% of listed price, capped by buyer budget if provided
        base_target = int(round(listed_price * (0.85 if payload.quantity >= 2 else 0.88)))
        if session and session.offers:
            latest = session.offers[-1].offered_price_paisa
            # Split the difference between latest offer and listed price
            base_target = int(round((latest + listed_price) / 2))
        if payload.buyer_budget_paisa is not None and payload.buyer_budget_paisa < listed_price:
            suggested = min(base_target, payload.buyer_budget_paisa)
        else:
            suggested = min(base_target, listed_price - 100) if listed_price > 100 else listed_price
        suggested = max(100, suggested)

        strategy = (
            f"For {payload.quantity} unit(s), starting around {_fmt_pkr(suggested)} leaves room for a "
            "respectful counteroffer without anchoring too low. Sellers are not obligated to accept any offer."
        )
        if is_llm_configured():
            llm_res = await generate_completion(
                system_prompt="You are PakFind's advisory-only Bargaining Assistant. Give a 1-2 sentence polite negotiation tip. Never promise seller acceptance.",
                user_prompt=f"Product: {product.title}, Listed: {_fmt_pkr(listed_price)}, Suggested offer: {_fmt_pkr(suggested)}, Tone: {payload.tone}",
                max_tokens=120,
            )
            if llm_res and llm_res.text.strip():
                strategy = llm_res.text.strip()
            else:
                provider_name, capability_status = "deterministic_bargain_advisor", "pending_external_ai"
        drafts = [
            f"Assalam-o-Alaikum, I am interested in {payload.quantity}x '{product.title}'. Would you consider {_fmt_pkr(suggested)} per unit? Thank you!",
            f"Salam, kya aap '{product.title}' {_fmt_pkr(suggested)} mein de sakte hain? Main {payload.quantity} piece lena chahta hoon.",
        ]
        return BargainAdviseResponse(
            role="buyer",
            product_id=product.id,
            product_title=product.title,
            listed_price_paisa=listed_price,
            quantity=payload.quantity,
            comparable_listings_count=comp_count,
            comparable_min_paisa=comp_min,
            comparable_median_paisa=comp_median,
            price_assessment=assessment,
            suggested_offer_paisa=suggested,
            strategy_explanation=strategy,
            draft_messages=drafts,
            provider_name=provider_name,
            ai_capability_status=capability_status,
        )

    # Seller role
    if not product.seller_profile or product.seller_profile.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owning seller can request seller-side bargaining advice.",
        )
    if session is not None and session.seller_id != product.seller_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Session does not belong to your storefront.")

    offer_paisa = payload.incoming_offer_paisa
    if offer_paisa is None and session and session.offers:
        offer_paisa = session.offers[-1].offered_price_paisa
    if offer_paisa is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide incoming_offer_paisa or a session_id with an existing offer.",
        )

    discount_paisa = listed_price - offer_paisa
    discount_pct = round((discount_paisa / listed_price) * 100, 1) if listed_price > 0 else 0.0
    floor = variant.min_bargain_price_paisa

    if floor is not None and offer_paisa < floor:
        assessment = (
            f"Buyer offered {_fmt_pkr(offer_paisa)} ({discount_pct}% off {_fmt_pkr(listed_price)}), "
            f"which is below your configured minimum ({_fmt_pkr(floor)})."
        )
        suggested_counter = max(floor, int(round((offer_paisa + listed_price) / 2)))
    else:
        assessment = (
            f"Buyer offered {_fmt_pkr(offer_paisa)} ({discount_pct}% off your listed {_fmt_pkr(listed_price)}, "
            f"a reduction of {_fmt_pkr(max(0, discount_paisa))} per unit)."
        )
        suggested_counter = int(round((offer_paisa + listed_price) / 2))

    strategy = (
        f"Accepting reduces per-unit revenue by {_fmt_pkr(max(0, discount_paisa))} ({discount_pct}%). "
        f"If you prefer to preserve margin, you can counter around {_fmt_pkr(suggested_counter)}. "
        "Review and confirm your chosen action manually."
    )
    drafts = [
        f"Wa Alaikum Assalam, thank you for your offer on '{product.title}'. The best price I can offer is {_fmt_pkr(suggested_counter)} per unit.",
        f"Salam, '{product.title}' par aapki offer ka shukriya. Final {_fmt_pkr(suggested_counter)} tak ho sakta hai.",
    ]
    return BargainAdviseResponse(
        role="seller",
        product_id=product.id,
        product_title=product.title,
        listed_price_paisa=listed_price,
        quantity=payload.quantity,
        comparable_listings_count=comp_count,
        comparable_min_paisa=comp_min,
        comparable_median_paisa=comp_median,
        price_assessment=assessment,
        suggested_offer_paisa=suggested_counter,
        strategy_explanation=strategy,
        draft_messages=drafts,
        provider_name=provider_name,
        ai_capability_status=capability_status,
    )
