"""Pydantic schemas for Saved Addresses, Recent Searches, and Recently Viewed Products."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SavedAddressCreate(BaseModel):
    label: str = Field(..., min_length=1, max_length=60, description="Address label such as Home or Office")
    recipient_name: str = Field(..., min_length=2, max_length=120)
    phone_number: str = Field(..., min_length=7, max_length=25)
    city: str = Field(..., min_length=2, max_length=100)
    area: str = Field(..., min_length=2, max_length=120)
    address_line: str = Field(..., min_length=5, max_length=500)
    postal_code: Optional[str] = Field(None, max_length=20)
    delivery_notes: Optional[str] = Field(None, max_length=300)
    is_default: bool = False

    @field_validator("label", "recipient_name", "phone_number", "city", "area", "address_line")
    @classmethod
    def _strip_required(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned


class SavedAddressUpdate(BaseModel):
    label: Optional[str] = Field(None, min_length=1, max_length=60)
    recipient_name: Optional[str] = Field(None, min_length=2, max_length=120)
    phone_number: Optional[str] = Field(None, min_length=7, max_length=25)
    city: Optional[str] = Field(None, min_length=2, max_length=100)
    area: Optional[str] = Field(None, min_length=2, max_length=120)
    address_line: Optional[str] = Field(None, min_length=5, max_length=500)
    postal_code: Optional[str] = Field(None, max_length=20)
    delivery_notes: Optional[str] = Field(None, max_length=300)
    is_default: Optional[bool] = None


class SavedAddressResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    label: str
    recipient_name: str
    phone_number: str
    city: str
    area: str
    address_line: str
    postal_code: Optional[str] = None
    delivery_notes: Optional[str] = None
    is_default: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class RecentSearchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    query_text: str
    city: Optional[str] = None
    category_slug: Optional[str] = None
    result_count: int
    searched_at: datetime


class RecentlyViewedResponse(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    product_title: str
    product_slug: str
    base_price_paisa: int
    primary_image_url: Optional[str] = None
    in_stock: bool
    viewed_at: datetime
