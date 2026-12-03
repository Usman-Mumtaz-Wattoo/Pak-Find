"""Domain service layer for multi-faceted product search and embeddings."""

from __future__ import annotations

import math
import re
import uuid
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.brand_listing import BrandListing
from app.models.catalog import Brand, Category
from app.models.product import Product, ProductVariant
from app.models.search import ProductEmbedding
from app.models.seller import SellerProfile
from app.schemas.product import brand_disclaimer
from app.services import availability_service
from app.services.query_parser import ParsedSearchIntent, parse_natural_query
from app.schemas.search import (
    DeliveryAreaSummary,
    PaginatedSearchResponse,
    ParsedQuerySummary,
    ProductSearchSummary,
    SearchFilterParams,
)


_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
MAX_QUERY_TOKENS = 8


def escape_like(value: str) -> str:
    """Escape LIKE wildcards so user input is matched literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def build_tsquery(text: Optional[str]):
    """Turn free text into a safe prefix tsquery: 'red lawn' -> red:* & lawn:*.

    Only word characters are kept, so tsquery operators typed by users cannot
    change the query (and malformed input cannot raise a syntax error).
    """
    if not text:
        return None
    tokens = [t.lower() for t in _TOKEN_RE.findall(text)][:MAX_QUERY_TOKENS]
    if not tokens:
        return None
    return func.to_tsquery("simple", " & ".join(f"{t}:*" for t in tokens))


def _compute_delivery_summary(
    delivery_areas: List[DeliveryAreaSummary],
    pickup_available: bool,
    base_price_paisa: Optional[int],
    city: Optional[str],
    area: Optional[str],
) -> tuple[Optional[int], Optional[int], str]:
    """Compute delivery fee and estimated total cost from actual seller zones.

    Never invents a delivery fee when none is configured.
    """
    matched_fees: List[int] = []
    if delivery_areas:
        if city:
            c_lower = city.strip().lower()
            a_lower = area.strip().lower() if area else None
            if a_lower:
                matched_fees = [
                    d.fee_paisa
                    for d in delivery_areas
                    if d.city.lower() == c_lower and d.area.lower() == a_lower
                ]
            if not matched_fees:
                matched_fees = [d.fee_paisa for d in delivery_areas if d.city.lower() == c_lower]
        if not matched_fees:
            matched_fees = [d.fee_paisa for d in delivery_areas]

    if matched_fees:
        fee = min(matched_fees)
        total = (base_price_paisa + fee) if base_price_paisa is not None else None
        return fee, total, "known"
    if pickup_available:
        return 0, base_price_paisa, "pickup_only"
    return None, None, "unknown"


async def _search_brand_listings(
    db: AsyncSession,
    *,
    params: SearchFilterParams,
    effective_query: Optional[str],
    category_ids: Optional[List[uuid.UUID]],
    effective_min_price: Optional[int],
    effective_max_price: Optional[int],
    effective_size: Optional[str],
    effective_color: Optional[str],
    effective_occasion: Optional[str],
    effective_style: Optional[str],
) -> List[ProductSearchSummary]:
    """Fetch active official Pakistani brand listings matching the search filters."""
    if params.listing_type == "local_shop":
        return []
    # Storefront-specific or bargaining-only filters apply exclusively to local shops.
    if params.seller_slug or params.bargaining_only:
        return []
    # When a local city/area filter is active in unified mode, exclude non-localized brand links
    # unless the caller explicitly asked for official_brand listings.
    if (params.city or params.area) and params.listing_type != "official_brand":
        return []

    bq = (
        select(BrandListing)
        .join(Brand, BrandListing.brand_id == Brand.id)
        .join(Category, BrandListing.category_id == Category.id)
        .where(BrandListing.is_active.is_(True))
        .options(selectinload(BrandListing.brand), selectinload(BrandListing.category))
    )

    if effective_query and effective_query.strip():
        tokens = [t.lower() for t in _TOKEN_RE.findall(effective_query)][:MAX_QUERY_TOKENS]
        if tokens:
            for tok in tokens:
                pat = "%" + escape_like(tok) + "%"
                bq = bq.where(
                    or_(
                        func.lower(BrandListing.title).like(pat, escape="\\"),
                        func.lower(func.coalesce(BrandListing.description, "")).like(pat, escape="\\"),
                        func.lower(Brand.name).like(pat, escape="\\"),
                        func.lower(Category.name).like(pat, escape="\\"),
                    )
                )
        else:
            return []

    if category_ids is not None:
        if not category_ids:
            return []
        bq = bq.where(BrandListing.category_id.in_(category_ids))

    if params.brand_slug:
        bq = bq.where(Brand.slug == params.brand_slug.strip().lower())

    if effective_min_price is not None:
        bq = bq.where(BrandListing.price_paisa.is_not(None), BrandListing.price_paisa >= effective_min_price)
    if effective_max_price is not None:
        bq = bq.where(BrandListing.price_paisa.is_not(None), BrandListing.price_paisa <= effective_max_price)

    for attr_val in (effective_size, effective_color, effective_occasion, effective_style):
        if attr_val:
            pat = "%" + escape_like(attr_val.strip().lower()) + "%"
            bq = bq.where(
                or_(
                    func.lower(BrandListing.title).like(pat, escape="\\"),
                    func.lower(func.coalesce(BrandListing.description, "")).like(pat, escape="\\"),
                )
            )

    res = await db.execute(bq.limit(100))
    listings = res.scalars().all()

    brand_items: List[ProductSearchSummary] = []
    for bl in listings:
        avail = availability_service.compute_brand_availability(bl)
        brand_name = bl.brand.name if bl.brand else "Official Brand"
        brand_items.append(
            ProductSearchSummary(
                id=bl.id,
                listing_type="official_brand",
                purchase_mode="external_brand_site",
                title=bl.title,
                slug=bl.slug,
                base_price_paisa=bl.price_paisa,
                seller_name=brand_name,
                seller_city="Official Brand",
                seller_area="Pakistan",
                seller_verification_status="verified",
                seller_slug=None,
                in_stock=avail.in_stock,
                availability_status=avail.status,
                availability_confirmed_at=avail.confirmed_at,
                availability_source=avail.source,
                available_sizes=[],
                available_colors=[],
                is_sample=False,
                source="official_brand",
                external_url=bl.external_url,
                source_type=bl.source_type,
                pickup_available=False,
                delivery_areas=[],
                estimated_delivery_paisa=None,
                estimated_total_paisa=None,
                delivery_status="external_brand",
                category_name=bl.category.name if bl.category else "",
                brand_name=brand_name,
                brand_relationship=None,
                brand_disclaimer=None,
                primary_image_url=bl.image_url,
                price_status="external_price" if bl.price_paisa is not None else "unavailable",
                created_at=bl.created_at,
            )
        )
    return brand_items


def compute_relevance_score(
    item: ProductSearchSummary,
    *,
    query: Optional[str],
    parsed: Optional[ParsedSearchIntent],
    effective_city: Optional[str],
    effective_max_price: Optional[int],
    effective_color: Optional[str],
    effective_size: Optional[str],
) -> float:
    """Compute a deterministic multi-signal relevance score for ranking results.

    Never prioritizes paid/sponsored placement. Rewards exact/keyword matches,
    attribute/budget/location compatibility, stock confirmation, and completeness.
    """
    score = 0.0
    title_l = (item.title or "").lower()
    cat_l = (item.category_name or "").lower()
    brand_l = (item.brand_name or "").lower()

    q_text = (parsed.residual_query if parsed else query) or ""
    q_l = q_text.strip().lower()
    if q_l:
        if title_l == q_l:
            score += 50.0
        elif title_l.startswith(q_l):
            score += 35.0
        elif q_l in title_l:
            score += 25.0
        tokens = [t.lower() for t in _TOKEN_RE.findall(q_l)][:MAX_QUERY_TOKENS]
        if tokens:
            matched = sum(1 for t in tokens if t in title_l or t in cat_l or t in brand_l)
            score += 20.0 * (matched / len(tokens))

    if parsed:
        if parsed.brand_hint and parsed.brand_hint.replace("-", " ") in brand_l:
            score += 15.0
        if parsed.category_hint and parsed.category_hint.split("-")[0] in cat_l:
            score += 10.0

    if effective_color and (
        effective_color.lower() in title_l
        or any(c.lower() == effective_color.lower() for c in item.available_colors)
    ):
        score += 10.0

    if effective_size and (
        effective_size.lower() in title_l
        or any(s.lower() == effective_size.lower() for s in item.available_sizes)
    ):
        score += 8.0

    if effective_city and item.seller_city.lower() == effective_city.strip().lower():
        score += 10.0

    if effective_max_price is not None and item.base_price_paisa is not None:
        if item.base_price_paisa <= effective_max_price:
            score += 8.0

    if item.availability_status == "recently_confirmed":
        score += 12.0
    elif item.in_stock:
        score += 6.0
    elif item.availability_status == "confirmed_unavailable":
        score -= 10.0

    if item.seller_verification_status == "verified":
        score += 5.0
    if item.primary_image_url:
        score += 4.0
    if item.is_sample:
        score -= 2.0

    return round(score, 2)


async def search_products(
    db: AsyncSession,
    params: SearchFilterParams,
) -> PaginatedSearchResponse:
    """Execute dynamic multi-faceted search on active, published products."""
    parsed: Optional[ParsedSearchIntent] = (
        parse_natural_query(params.query) if (params.smart_parse and params.query) else None
    )
    effective_query = parsed.residual_query if parsed else params.query
    effective_min_price = params.min_price_paisa if params.min_price_paisa is not None else (parsed.min_price_paisa if parsed else None)
    effective_max_price = params.max_price_paisa if params.max_price_paisa is not None else (parsed.max_price_paisa if parsed else None)
    effective_city = params.city or (parsed.city if parsed else None)
    effective_size = params.size or (parsed.size if parsed else None)
    effective_color = params.color or (parsed.color if parsed else None)
    effective_occasion = params.occasion or (parsed.occasion if parsed else None)
    effective_style = params.style or (parsed.style if parsed else None)
    effective_gender = params.gender or (parsed.gender if parsed else None)
    effective_material = params.material or (parsed.material if parsed else None)
    effective_sort = (
        "price_asc"
        if (parsed and parsed.budget_preference == "affordable" and params.sort_by == "newest")
        else params.sort_by
    )

    # Base query joining Product, SellerProfile, Category, and optional Brand
    query = (
        select(Product)
        .join(SellerProfile, Product.seller_id == SellerProfile.id)
        .join(Category, Product.category_id == Category.id)
        .outerjoin(Brand, Product.brand_id == Brand.id)
        .where(
            Product.is_published.is_(True),
            Product.is_active.is_(True),
            SellerProfile.verification_status == "verified",
        )
        .options(
            selectinload(Product.seller_profile).selectinload(SellerProfile.delivery_zones),
            selectinload(Product.category),
            selectinload(Product.brand),
            selectinload(Product.images),
            selectinload(Product.variants),
        )
    )

    # 1. Full-text search (audit M-5): GIN-indexed tsvector with prefix matching,
    #    plus an escaped substring match on brand/category names (small tables).
    rank = None
    tsquery = build_tsquery(effective_query)
    if tsquery is not None:
        name_pattern = "%" + escape_like(effective_query.strip().lower()) + "%"
        query = query.where(
            or_(
                Product.search_vector.op("@@")(tsquery),
                func.lower(Category.name).like(name_pattern, escape="\\"),
                func.lower(Brand.name).like(name_pattern, escape="\\"),
            )
        )
        rank = func.ts_rank_cd(Product.search_vector, tsquery)
    elif params.query and params.query.strip():
        has_structured = bool(
            parsed
            and any(
                (
                    parsed.min_price_paisa is not None,
                    parsed.max_price_paisa is not None,
                    parsed.city,
                    parsed.color,
                    parsed.size,
                    parsed.occasion,
                    parsed.style,
                    parsed.gender,
                    parsed.material,
                    parsed.brand_hint,
                )
            )
        )
        if not has_structured:
            # Only punctuation or non-matching symbols were typed: nothing can match.
            query = query.where(False)

    # 2. Category filter includes every sub-category of the chosen one.
    category_ids: Optional[List[uuid.UUID]] = None
    if params.category_slug:
        category = (
            await db.execute(select(Category).where(Category.slug == params.category_slug.strip().lower()))
        ).scalar_one_or_none()
        if category is None:
            category_ids = []
            query = query.where(False)
        else:
            from app.services import catalog_service

            category_ids = await catalog_service.descendant_ids(db, category.id)
            query = query.where(Product.category_id.in_(category_ids))

    # 3. Brand Slug Filter
    if params.brand_slug:
        query = query.where(Brand.slug == params.brand_slug.strip().lower())

    # 4. Price Filters (in Paisa)
    if effective_min_price is not None:
        query = query.where(Product.base_price_paisa >= effective_min_price)
    if effective_max_price is not None:
        query = query.where(Product.base_price_paisa <= effective_max_price)

    # 5. City and Area Filters
    if effective_city:
        query = query.where(func.lower(SellerProfile.city) == effective_city.strip().lower())
    if params.area:
        query = query.where(func.lower(SellerProfile.primary_area) == params.area.strip().lower())

    # 5b. Variant & attribute filters (size, color, occasion, style)
    if effective_size:
        sz_pattern = "%" + escape_like(effective_size.strip().lower()) + "%"
        query = query.where(
            or_(
                exists().where(
                    ProductVariant.product_id == Product.id,
                    ProductVariant.is_active.is_(True),
                    func.lower(ProductVariant.title).like(sz_pattern, escape="\\"),
                ),
                func.lower(Product.title).like(sz_pattern, escape="\\"),
                func.lower(Product.description).like(sz_pattern, escape="\\"),
            )
        )
    if effective_color:
        col_pattern = "%" + escape_like(effective_color.strip().lower()) + "%"
        query = query.where(
            or_(
                exists().where(
                    ProductVariant.product_id == Product.id,
                    ProductVariant.is_active.is_(True),
                    func.lower(ProductVariant.title).like(col_pattern, escape="\\"),
                ),
                func.lower(Product.title).like(col_pattern, escape="\\"),
                func.lower(Product.description).like(col_pattern, escape="\\"),
            )
        )
    if effective_occasion:
        occ_pattern = "%" + escape_like(effective_occasion.strip().lower()) + "%"
        query = query.where(
            or_(
                func.lower(Product.title).like(occ_pattern, escape="\\"),
                func.lower(Product.description).like(occ_pattern, escape="\\"),
            )
        )
    if effective_style:
        sty_pattern = "%" + escape_like(effective_style.strip().lower()) + "%"
        query = query.where(
            or_(
                func.lower(Product.title).like(sty_pattern, escape="\\"),
                func.lower(Product.description).like(sty_pattern, escape="\\"),
            )
        )
    if effective_gender:
        gen_pattern = "%" + escape_like(effective_gender.strip().lower()) + "%"
        query = query.where(
            or_(
                func.lower(Product.title).like(gen_pattern, escape="\\"),
                func.lower(Product.description).like(gen_pattern, escape="\\"),
                func.lower(Category.name).like(gen_pattern, escape="\\"),
            )
        )
    if effective_material:
        mat_pattern = "%" + escape_like(effective_material.strip().lower()) + "%"
        query = query.where(
            or_(
                func.lower(Product.title).like(mat_pattern, escape="\\"),
                func.lower(Product.description).like(mat_pattern, escape="\\"),
            )
        )
    if params.min_rating is not None:
        from app.models.review import ProductReview

        avg_rating_sq = (
            select(func.avg(ProductReview.rating))
            .where(ProductReview.product_id == Product.id, ProductReview.is_visible.is_(True))
            .correlate(Product)
            .scalar_subquery()
        )
        query = query.where(avg_rating_sq >= params.min_rating)

    # 6. Verified Seller Filter (all public results are verified; kept for API compatibility)
    if params.is_verified_seller is True:
        query = query.where(SellerProfile.verification_status == "verified")

    # 6b. One storefront (seller page)
    if params.seller_slug:
        query = query.where(SellerProfile.slug == params.seller_slug.strip().lower())

    # 7. Only products with purchasable stock
    if params.in_stock_only:
        query = query.where(
            exists().where(
                ProductVariant.product_id == Product.id,
                ProductVariant.is_active.is_(True),
                ProductVariant.stock_quantity > 0,
            )
        )

    # 8. Bargaining available
    if params.bargaining_only:
        query = query.where(Product.bargaining_enabled.is_(True))

    brand_items = await _search_brand_listings(
        db,
        params=params,
        effective_query=effective_query,
        category_ids=category_ids,
        effective_min_price=effective_min_price,
        effective_max_price=effective_max_price,
        effective_size=effective_size,
        effective_color=effective_color,
        effective_occasion=effective_occasion,
        effective_style=effective_style,
    )

    offset = (params.page - 1) * params.page_size
    if params.listing_type == "official_brand":
        products = []
        total_local = 0
    else:
        # Sorting
        if effective_sort == "price_asc":
            query = query.order_by(Product.base_price_paisa.asc(), Product.created_at.desc(), Product.id)
        elif effective_sort == "price_desc":
            query = query.order_by(Product.base_price_paisa.desc(), Product.created_at.desc(), Product.id)
        elif effective_sort == "relevance" and rank is not None:
            query = query.order_by(rank.desc(), Product.created_at.desc(), Product.id)
        else:  # "newest", and "relevance" without a text query
            query = query.order_by(Product.created_at.desc(), Product.id)

        if brand_items or params.availability_status:
            # Fetch up to offset + page_size (or broader window when post-filtering availability_status)
            count_query = query.with_only_columns(func.count(Product.id), maintain_column_froms=True).order_by(None)
            total_local = (await db.execute(count_query)).scalar_one() or 0
            fetch_limit = max(offset + params.page_size, 200) if params.availability_status else (offset + params.page_size)
            results = await db.execute(query.limit(fetch_limit))
            products = results.scalars().all()
        else:
            count_query = query.with_only_columns(func.count(Product.id), maintain_column_froms=True).order_by(None)
            total_local = (await db.execute(count_query)).scalar_one() or 0
            results = await db.execute(query.offset(offset).limit(params.page_size))
            products = results.scalars().all()

    # Build response summaries
    local_items: List[ProductSearchSummary] = []
    for prod in products:
        primary_img = None
        if prod.images:
            for img in prod.images:
                if img.is_primary:
                    primary_img = img.image_url
                    break
            if not primary_img and prod.images:
                primary_img = prod.images[0].image_url

        avail = availability_service.compute_product_availability(prod)
        avail_sizes, avail_colors = availability_service.extract_variant_attributes(prod.variants)
        pickup_avail = bool(prod.seller_profile and prod.seller_profile.pickup_enabled and prod.seller_profile.pickup_address)
        del_areas = _delivery_areas(prod.seller_profile)
        est_del, est_tot, del_status = _compute_delivery_summary(
            del_areas, pickup_avail, prod.base_price_paisa, effective_city, params.area
        )

        local_items.append(
            ProductSearchSummary(
                id=prod.id,
                title=prod.title,
                slug=prod.slug,
                base_price_paisa=prod.base_price_paisa,
                seller_name=prod.seller_profile.business_name if prod.seller_profile else "Unknown",
                seller_city=prod.seller_profile.city if prod.seller_profile else "",
                seller_area=prod.seller_profile.primary_area if prod.seller_profile else "",
                seller_verification_status=prod.seller_profile.verification_status if prod.seller_profile else "draft",
                seller_slug=prod.seller_profile.slug if prod.seller_profile else None,
                in_stock=avail.in_stock,
                availability_status=avail.status,
                availability_confirmed_at=avail.confirmed_at,
                availability_source=avail.source,
                available_sizes=avail_sizes,
                available_colors=avail_colors,
                is_sample=(prod.description or "").startswith("Sample listing"),
                pickup_available=pickup_avail,
                delivery_areas=del_areas,
                estimated_delivery_paisa=est_del,
                estimated_total_paisa=est_tot,
                delivery_status=del_status,
                category_name=prod.category.name if prod.category else "",
                brand_name=prod.brand.name if prod.brand else None,
                brand_relationship="independent_reseller" if prod.brand else None,
                brand_disclaimer=(
                    brand_disclaimer(prod.seller_profile.business_name, prod.brand.name)
                    if prod.brand and prod.seller_profile
                    else None
                ),
                primary_image_url=primary_img,
                price_status="seller_reported",
                created_at=prod.created_at,
            )
        )

    for it in local_items:
        it.relevance_score = compute_relevance_score(
            it,
            query=params.query,
            parsed=parsed,
            effective_city=effective_city,
            effective_max_price=effective_max_price,
            effective_color=effective_color,
            effective_size=effective_size,
        )
    for it in brand_items:
        it.relevance_score = compute_relevance_score(
            it,
            query=params.query,
            parsed=parsed,
            effective_city=effective_city,
            effective_max_price=effective_max_price,
            effective_color=effective_color,
            effective_size=effective_size,
        )

    if params.availability_status:
        local_items = [it for it in local_items if it.availability_status == params.availability_status]
        brand_items = [it for it in brand_items if it.availability_status == params.availability_status]

    if brand_items or params.availability_status:
        combined = local_items + brand_items
        total = (total_local + len(brand_items)) if not params.availability_status else len(combined)
        if effective_sort == "price_asc":
            combined.sort(key=lambda x: (x.base_price_paisa is None, x.base_price_paisa or 0))
        elif effective_sort == "price_desc":
            combined.sort(key=lambda x: (x.base_price_paisa is None, -(x.base_price_paisa or 0)))
        elif effective_sort == "relevance":
            combined.sort(key=lambda x: (x.relevance_score or 0.0, x.created_at.timestamp() if x.created_at else 0.0), reverse=True)
        elif effective_sort == "newest":
            combined.sort(key=lambda x: x.created_at.timestamp() if x.created_at else 0.0, reverse=True)
        items = combined[offset : offset + params.page_size]
    else:
        total = total_local
        items = local_items

    # Aggregated Facets: available cities and available brands for active products
    cities_query = (
        select(SellerProfile.city).distinct()
        .join(Product, Product.seller_id == SellerProfile.id)
        .where(
            Product.is_published.is_(True),
            Product.is_active.is_(True),
            SellerProfile.verification_status == "verified",
        )
        .order_by(SellerProfile.city)
    )
    cities_res = await db.execute(cities_query)
    available_cities = [c for c in cities_res.scalars().all() if c]

    brands_query = (
        select(Brand.name).distinct()
        .join(Product, Product.brand_id == Brand.id)
        .join(SellerProfile, Product.seller_id == SellerProfile.id)
        .where(
            Product.is_published.is_(True),
            Product.is_active.is_(True),
            SellerProfile.verification_status == "verified",
        )
        .order_by(Brand.name)
    )
    brands_res = await db.execute(brands_query)
    available_brands = [b for b in brands_res.scalars().all() if b]

    total_pages = math.ceil(total / params.page_size) if total > 0 else 0

    applied_filters = (
        ParsedQuerySummary(
            parser_mode=parsed.parser_mode,
            residual_query=parsed.residual_query,
            product_type=parsed.product_type,
            category_hint=parsed.category_hint,
            brand_hint=parsed.brand_hint,
            gender=effective_gender,
            material=effective_material,
            recipient=parsed.recipient,
            use_case=parsed.use_case,
            availability_intent=parsed.availability_intent,
            seller_type_hint=parsed.seller_type_hint,
            min_price_paisa=effective_min_price,
            max_price_paisa=effective_max_price,
            budget_preference=parsed.budget_preference,
            color=effective_color,
            size=effective_size,
            city=effective_city,
            occasion=effective_occasion,
            style=effective_style,
            specifications=parsed.specifications,
        )
        if parsed
        else None
    )

    return PaginatedSearchResponse(
        items=items,
        total=total,
        page=params.page,
        page_size=params.page_size,
        total_pages=total_pages,
        available_cities=available_cities,
        available_brands=available_brands,
        applied_filters=applied_filters,
    )


async def get_active_seller_cities(db: AsyncSession) -> List[str]:
    """Retrieve unique cities from active seller profiles."""
    stmt = (
        select(SellerProfile.city).distinct()
        .where(SellerProfile.verification_status == "verified")
        .order_by(SellerProfile.city)
    )
    res = await db.execute(stmt)
    return [c for c in res.scalars().all() if c]


async def sync_product_embedding(
    db: AsyncSession,
    product_id: uuid.UUID,
) -> ProductEmbedding:
    """Generate or update the searchable text chunk and baseline embedding for a product."""
    stmt = (
        select(Product)
        .where(Product.id == product_id)
        .options(
            selectinload(Product.seller_profile),
            selectinload(Product.category),
            selectinload(Product.brand),
        )
    )
    res = await db.execute(stmt)
    product = res.scalar_one_or_none()
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product {product_id} not found.",
        )

    # Compose rich textual representation chunk
    category_name = product.category.name if product.category else ""
    brand_name = product.brand.name if product.brand else ""
    seller_city = product.seller_profile.city if product.seller_profile else ""
    seller_area = product.seller_profile.primary_area if product.seller_profile else ""

    text_chunk = (
        f"Title: {product.title}. "
        f"Category: {category_name}. "
        f"Brand: {brand_name}. "
        f"Location: {seller_area}, {seller_city}. "
        f"Description: {product.description}."
    )

    # Check existing embedding
    emb_stmt = select(ProductEmbedding).where(ProductEmbedding.product_id == product_id)
    emb_res = await db.execute(emb_stmt)
    embedding = emb_res.scalar_one_or_none()

    if embedding:
        embedding.embedding_text = text_chunk
    else:
        embedding = ProductEmbedding(
            product_id=product_id,
            embedding_text=text_chunk,
            vector_data=None,  # Placeholder for future vector model integration
        )
        db.add(embedding)

    await db.commit()
    await db.refresh(embedding)
    return embedding


def _delivery_areas(seller: Optional[SellerProfile]) -> list[DeliveryAreaSummary]:
    """The seller's own delivery areas and fees (at most 30, cheapest first) for comparing offers."""
    if seller is None:
        return []
    zones = sorted(seller.delivery_zones, key=lambda z: (z.delivery_fee_paisa, z.city.lower(), z.area_name.lower()))
    return [
        DeliveryAreaSummary(city=z.city, area=z.area_name, fee_paisa=z.delivery_fee_paisa, estimated_days=z.estimated_delivery_days)
        for z in zones[:30]
    ]
