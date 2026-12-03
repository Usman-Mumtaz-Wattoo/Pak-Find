"""Pydantic schemas and DTOs for multi-facet search and product discovery."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.limits import MAX_PAISA


class SearchFilterParams(BaseModel):
    """Query parameters for multi-faceted product search."""

    query: Optional[str] = Field(default=None, max_length=200)
    category_slug: Optional[str] = None
    brand_slug: Optional[str] = None
    min_price_paisa: Optional[int] = Field(default=None, le=MAX_PAISA, ge=0)
    max_price_paisa: Optional[int] = Field(default=None, le=MAX_PAISA, ge=0)
    city: Optional[str] = None
    area: Optional[str] = None
    is_verified_seller: Optional[bool] = None
    seller_slug: Optional[str] = Field(default=None, max_length=120)
    size: Optional[str] = Field(default=None, max_length=40)
    color: Optional[str] = Field(default=None, max_length=40)
    occasion: Optional[str] = Field(default=None, max_length=40)
    style: Optional[str] = Field(default=None, max_length=40)
    gender: Optional[str] = Field(default=None, max_length=20)
    material: Optional[str] = Field(default=None, max_length=40)
    min_rating: Optional[float] = Field(default=None, ge=1.0, le=5.0)
    availability_status: Optional[
        Literal["recently_confirmed", "confirmed_unavailable", "unconfirmed", "outdated"]
    ] = None
    smart_parse: bool = True
    listing_type: Literal["all", "local_shop", "official_brand"] = "all"
    in_stock_only: bool = False
    bargaining_only: bool = False
    sort_by: Literal["newest", "price_asc", "price_desc", "relevance"] = "newest"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class DeliveryAreaSummary(BaseModel):
    """One area the seller delivers to, with the seller's own fee (from their delivery settings)."""

    city: str
    area: str
    fee_paisa: int
    estimated_days: Optional[int] = None


class ProductSearchSummary(BaseModel):
    """Summary item representation in search results."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    listing_type: Literal["local_shop", "official_brand"] = "local_shop"
    purchase_mode: Literal["pakfind_checkout", "external_brand_site"] = "pakfind_checkout"
    title: str
    slug: str
    base_price_paisa: Optional[int] = None
    seller_name: str
    seller_city: str
    seller_area: str
    seller_verification_status: str
    seller_slug: Optional[str] = None
    # True when at least one active option has stock; the exact count stays on the product page.
    in_stock: bool = False
    availability_status: Literal[
        "recently_confirmed",
        "confirmed_unavailable",
        "unconfirmed",
        "outdated",
    ] = "unconfirmed"
    availability_confirmed_at: Optional[datetime] = None
    availability_source: Optional[str] = None
    available_sizes: List[str] = Field(default_factory=list)
    available_colors: List[str] = Field(default_factory=list)
    # Development sample data (description starts with "Sample listing"): the card shows a Demo label.
    is_sample: bool = False
    source: Literal["pakfind", "official_brand"] = "pakfind"
    external_url: Optional[str] = None
    source_type: Optional[str] = None
    pickup_available: bool = False
    delivery_areas: List[DeliveryAreaSummary] = Field(default_factory=list)
    estimated_delivery_paisa: Optional[int] = None
    estimated_total_paisa: Optional[int] = None
    delivery_status: Literal["known", "pickup_only", "unknown", "external_brand"] = "unknown"
    category_name: str
    brand_name: Optional[str] = None
    # D-Brand: a brand tag on a local-shop product is never an official store.
    brand_relationship: Optional[Literal["independent_reseller"]] = None
    brand_disclaimer: Optional[str] = None
    primary_image_url: Optional[str] = None
    price_status: Literal["verified_price", "seller_reported", "external_price", "unavailable"] = "seller_reported"
    relevance_score: Optional[float] = None
    created_at: Optional[datetime] = None


class ParsedQuerySummary(BaseModel):
    """Structured filters extracted from a natural-language search query."""

    parser_mode: str = "rule_based"
    residual_query: str = ""
    product_type: Optional[str] = None
    category_hint: Optional[str] = None
    brand_hint: Optional[str] = None
    gender: Optional[str] = None
    material: Optional[str] = None
    recipient: Optional[str] = None
    use_case: Optional[str] = None
    availability_intent: Optional[str] = None
    seller_type_hint: Optional[str] = None
    min_price_paisa: Optional[int] = None
    max_price_paisa: Optional[int] = None
    budget_preference: Optional[str] = None
    color: Optional[str] = None
    size: Optional[str] = None
    city: Optional[str] = None
    occasion: Optional[str] = None
    style: Optional[str] = None
    specifications: List[str] = Field(default_factory=list)


class PaginatedSearchResponse(BaseModel):
    """Paginated search response with aggregated filter facets."""

    items: List[ProductSearchSummary]
    total: int
    page: int
    page_size: int
    total_pages: int
    available_cities: List[str]
    available_brands: List[str]
    applied_filters: Optional[ParsedQuerySummary] = None
