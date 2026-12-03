"""Admin console support (Batch 9): platform summary, product moderation, brand-listing review.

The summary only counts rows that exist. It never estimates or projects numbers.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import Page, pagination, require_roles
from app.core.database import get_db
from app.models.brand_listing import BrandListing
from app.models.catalog import Brand
from app.models.dispute import OrderDispute
from app.models.order import Order
from app.models.product import Product
from app.models.refund import Refund
from app.models.report import ProductReport
from app.models.review import ReviewReport
from app.models.seller import SellerProfile
from app.models.settlement import CommissionPayment, PlatformCommission
from app.models.user import Role, User, UserRole
from app.schemas.admin import ReasonRequest
from app.schemas.brand_listing import BrandListingResponse
from app.schemas.catalog import BrandResponse
from app.services import audit_service, brand_listing_service, commission_service
from app.services.search_service import escape_like

router = APIRouter()


class DayCount(BaseModel):
    day: date
    orders: int
    order_value_paisa: int


class AdminSummary(BaseModel):
    generated_at: datetime
    users_total: int
    users_by_role: Dict[str, int]
    users_suspended: int
    users_unverified_email: int
    sellers_by_status: Dict[str, int]
    products_active: int
    products_inactive: int
    brands_unverified: int
    orders_total: int
    orders_by_status: Dict[str, int]
    orders_by_payment_status: Dict[str, int]
    orders_last_14_days: List[DayCount]
    cod_collected_paisa: int
    disputes_open: int
    product_reports_open: int
    review_reports_open: int
    refunds_due_count: int
    refunds_due_paisa: int
    commission_outstanding_paisa: int
    commission_payments_to_review: int


async def _group_count(db: AsyncSession, column) -> Dict[str, int]:
    rows = (await db.execute(select(column, func.count()).group_by(column))).all()
    return {str(k): int(v) for k, v in rows}


async def _scalar(db: AsyncSession, stmt) -> int:
    return int((await db.execute(stmt)).scalar() or 0)


@router.get("/summary", response_model=AdminSummary, summary="Platform overview counts (Admin)")
async def platform_summary(
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> AdminSummary:
    roles = {
        name: int(n)
        for name, n in (
            await db.execute(
                select(Role.name, func.count(UserRole.user_id)).join(UserRole, UserRole.role_id == Role.id).group_by(Role.name)
            )
        ).all()
    }
    today = datetime.now(timezone.utc).date()
    start = datetime.combine(today - timedelta(days=13), time.min, tzinfo=timezone.utc)
    day_col = cast(func.timezone("UTC", Order.created_at), Date)
    per_day = {
        d: (int(n), int(v or 0))
        for d, n, v in (
            await db.execute(
                select(day_col, func.count(), func.sum(Order.total_amount_paisa))
                .where(Order.created_at >= start, Order.status != "cancelled")
                .group_by(day_col)
            )
        ).all()
    }
    days = [today - timedelta(days=i) for i in range(13, -1, -1)]
    return AdminSummary(
        generated_at=datetime.now(timezone.utc),
        users_total=await _scalar(db, select(func.count()).select_from(User)),
        users_by_role=roles,
        users_suspended=await _scalar(db, select(func.count()).select_from(User).where(User.account_status == "suspended")),
        users_unverified_email=await _scalar(
            db, select(func.count()).select_from(User).where(User.is_email_verified.is_(False))
        ),
        sellers_by_status=await _group_count(db, SellerProfile.verification_status),
        products_active=await _scalar(db, select(func.count()).select_from(Product).where(Product.is_active.is_(True))),
        products_inactive=await _scalar(db, select(func.count()).select_from(Product).where(Product.is_active.is_(False))),
        brands_unverified=await _scalar(
            db, select(func.count()).select_from(Brand).where(Brand.is_verified.is_(False), Brand.is_active.is_(True))
        ),
        orders_total=await _scalar(db, select(func.count()).select_from(Order)),
        orders_by_status=await _group_count(db, Order.status),
        orders_by_payment_status=await _group_count(db, Order.payment_status),
        orders_last_14_days=[
            DayCount(day=d, orders=per_day.get(d, (0, 0))[0], order_value_paisa=per_day.get(d, (0, 0))[1]) for d in days
        ],
        cod_collected_paisa=await _scalar(
            db, select(func.coalesce(func.sum(Order.total_amount_paisa), 0)).where(Order.payment_status == "collected")
        ),
        disputes_open=await _scalar(
            db, select(func.count()).select_from(OrderDispute).where(OrderDispute.status.in_(("open", "under_review")))
        ),
        product_reports_open=await _scalar(
            db, select(func.count()).select_from(ProductReport).where(ProductReport.status == "open")
        ),
        review_reports_open=await _scalar(
            db, select(func.count()).select_from(ReviewReport).where(ReviewReport.status == "open")
        ),
        refunds_due_count=await _scalar(db, select(func.count()).select_from(Refund).where(Refund.status == "due")),
        refunds_due_paisa=await _scalar(
            db, select(func.coalesce(func.sum(Refund.amount_paisa), 0)).where(Refund.status == "due")
        ),
        commission_outstanding_paisa=await _scalar(
            db,
            select(func.coalesce(func.sum(PlatformCommission.commission_amount_paisa), 0)).where(
                PlatformCommission.status == commission_service.RECEIVABLE
            ),
        ),
        commission_payments_to_review=await _scalar(
            db, select(func.count()).select_from(CommissionPayment).where(CommissionPayment.status == "submitted")
        ),
    )


class AdminProductRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    slug: str
    base_price_paisa: int
    is_active: bool
    is_published: bool
    seller_id: UUID
    seller_name: Optional[str] = None
    seller_status: Optional[str] = None
    category_name: Optional[str] = None
    stock_total: int = 0
    created_at: Optional[datetime] = None


@router.get("/products", response_model=List[AdminProductRow], summary="Browse all products (Admin)")
async def list_products(
    q: Optional[str] = Query(None, max_length=120),
    is_active: Optional[bool] = Query(None),
    seller_id: Optional[UUID] = Query(None),
    page: Page = Depends(pagination),
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[AdminProductRow]:
    stmt = select(Product).options(
        selectinload(Product.seller_profile), selectinload(Product.category), selectinload(Product.variants)
    )
    if q:
        stmt = stmt.where(Product.title.ilike("%" + escape_like(q.strip()) + "%", escape="\\"))
    if is_active is not None:
        stmt = stmt.where(Product.is_active.is_(is_active))
    if seller_id:
        stmt = stmt.where(Product.seller_id == seller_id)
    stmt = stmt.order_by(Product.created_at.desc(), Product.id).limit(page.limit).offset(page.offset)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        AdminProductRow(
            id=p.id, title=p.title, slug=p.slug, base_price_paisa=p.base_price_paisa, is_active=p.is_active,
            is_published=p.is_published, seller_id=p.seller_id,
            seller_name=p.seller_profile.business_name if p.seller_profile else None,
            seller_status=p.seller_profile.verification_status if p.seller_profile else None,
            category_name=p.category.name if p.category else None,
            stock_total=sum(v.stock_quantity for v in p.variants if v.is_active),
            created_at=p.created_at,
        )
        for p in rows
    ]


class ProductModeration(ReasonRequest):
    is_active: bool


@router.patch("/products/{product_id}/status", response_model=AdminProductRow, summary="Take a product down or restore it (Admin)")
async def moderate_product(
    product_id: UUID,
    payload: ProductModeration,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> AdminProductRow:
    product = (
        await db.execute(
            select(Product)
            .where(Product.id == product_id)
            .options(selectinload(Product.seller_profile), selectinload(Product.category), selectinload(Product.variants))
            .with_for_update(of=Product)
        )
    ).scalar_one_or_none()
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    if product.is_active == payload.is_active:
        raise HTTPException(status_code=409, detail="Product already has this status")
    previous = product.is_active
    product.is_active = payload.is_active
    audit_service.record_request(
        db, request, current_user, "product.moderation", "product", product.id,
        previous_active=previous, new_active=payload.is_active, reason=payload.reason,
    )
    await db.commit()
    return AdminProductRow(
        id=product.id, title=product.title, slug=product.slug, base_price_paisa=product.base_price_paisa,
        is_active=product.is_active, is_published=product.is_published, seller_id=product.seller_id,
        seller_name=product.seller_profile.business_name if product.seller_profile else None,
        seller_status=product.seller_profile.verification_status if product.seller_profile else None,
        category_name=product.category.name if product.category else None,
        stock_total=sum(v.stock_quantity for v in product.variants if v.is_active),
        created_at=product.created_at,
    )


@router.get("/brand-listings", response_model=List[BrandListingResponse], summary="All brand listings incl. inactive (Admin)")
async def list_brand_listings(
    is_active: Optional[bool] = Query(None),
    page: Page = Depends(pagination),
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[BrandListingResponse]:
    stmt = select(BrandListing)
    if is_active is not None:
        stmt = stmt.where(BrandListing.is_active.is_(is_active))
    stmt = stmt.order_by(BrandListing.last_verified_at.desc(), BrandListing.id).limit(page.limit).offset(page.offset)
    rows = (await db.execute(stmt)).scalars().all()
    return [brand_listing_service._to_response(r) for r in rows]


class AdminCategoryRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    description: Optional[str] = None
    parent_id: Optional[UUID] = None
    is_active: bool
    product_count: int = 0


@router.get("/categories", response_model=List[AdminCategoryRow], summary="All categories incl. inactive (Admin)")
async def list_all_categories(
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[AdminCategoryRow]:
    from app.models.catalog import Category

    counts = dict(
        (await db.execute(select(Product.category_id, func.count()).group_by(Product.category_id))).all()
    )
    rows = (await db.execute(select(Category).order_by(Category.name))).scalars().all()
    return [
        AdminCategoryRow(
            id=c.id, name=c.name, slug=c.slug, description=c.description, parent_id=c.parent_id,
            is_active=c.is_active, product_count=int(counts.get(c.id, 0)),
        )
        for c in rows
    ]


@router.get("/brands", response_model=List[BrandResponse], summary="All brands incl. inactive (Admin)")
async def list_all_brands(
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[BrandResponse]:
    return list((await db.execute(select(Brand).order_by(Brand.name))).scalars().all())


class BrandVerifyRequest(BaseModel):
    is_verified: bool
    official_domain: Optional[str] = None
    reason: Optional[str] = None


@router.patch("/brands/{brand_id}/verify", response_model=BrandResponse, summary="Verify brand and official domain (Admin)")
async def verify_brand_domain(
    brand_id: UUID,
    payload: BrandVerifyRequest,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> BrandResponse:
    brand = await db.get(Brand, brand_id)
    if not brand:
        raise HTTPException(status_code=404, detail="Brand not found.")
    brand.is_verified = payload.is_verified
    if payload.official_domain is not None:
        brand.official_domain = payload.official_domain.strip().lower() or None
    await audit_service.log_event(
        db,
        action="admin.brand.verify",
        actor=current_user,
        target_type="brand",
        target_id=brand.id,
        detail={"is_verified": brand.is_verified, "official_domain": brand.official_domain, "reason": payload.reason},
        request=request,
    )
    await db.commit()
    await db.refresh(brand)
    return brand
