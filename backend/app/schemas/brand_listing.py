"""DTOs for external brand listings (decisions D-5, D-7)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field
from app.schemas.limits import MAX_PAISA

SourceType = Literal["official_website", "official_catalogue", "brand_provided", "authorized_feed"]


class BrandListingCreate(BaseModel):
    brand_id: uuid.UUID
    category_id: uuid.UUID
    title: str = Field(..., min_length=3, max_length=200)
    description: Optional[str] = Field(default=None, max_length=5000)
    price_paisa: Optional[int] = Field(default=None, le=MAX_PAISA, ge=0, description="Price as published by the brand; omit if not shown")
    image_url: Optional[str] = Field(default=None, max_length=500, description="https URL")
    external_url: str = Field(..., max_length=1000, description="https URL on the brand's official domain")
    source_type: SourceType
    source_reference: str = Field(..., min_length=3, max_length=500, description="Page URL, catalogue name/edition or feed ID")


class BrandListingUpdate(BaseModel):
    category_id: Optional[uuid.UUID] = None
    title: Optional[str] = Field(default=None, min_length=3, max_length=200)
    description: Optional[str] = Field(default=None, max_length=5000)
    price_paisa: Optional[int] = Field(default=None, le=MAX_PAISA, ge=0)
    image_url: Optional[str] = Field(default=None, max_length=500)
    external_url: Optional[str] = Field(default=None, max_length=1000)
    source_type: Optional[SourceType] = None
    source_reference: Optional[str] = Field(default=None, min_length=3, max_length=500)
    is_active: Optional[bool] = None
    mark_verified: bool = Field(
        default=False,
        description="Set true only after re-checking the listing against its source; updates last_verified_at",
    )


class BrandListingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    listing_type: Literal["brand_external"] = "brand_external"
    purchase_mode: Literal["external_redirect"] = "external_redirect"
    brand_id: uuid.UUID
    brand_name: str
    brand_slug: str
    category_id: uuid.UUID
    title: str
    slug: str
    description: Optional[str] = None
    price_paisa: Optional[int] = None
    image_url: Optional[str] = None
    external_url: str
    visit_url: str
    source_type: str
    source_reference: str
    last_verified_at: datetime
    is_active: bool


class PaginatedBrandListings(BaseModel):
    items: List[BrandListingResponse]
    total: int
    page: int
    page_size: int
