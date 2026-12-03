"""Pydantic schemas for Buyer Wishlist / Saved Products."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


class WishlistAddRequest(BaseModel):
    product_id: uuid.UUID


class WishlistItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    product_title: str
    product_slug: str
    base_price_paisa: int
    seller_name: str
    seller_city: str
    in_stock: bool
    primary_image_url: Optional[str] = None
    created_at: datetime


class WishlistListResponse(BaseModel):
    items: List[WishlistItemResponse]
    total: int
