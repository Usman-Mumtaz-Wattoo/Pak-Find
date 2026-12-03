"""Pydantic DTOs for category and brand resources."""

from __future__ import annotations

import uuid
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Category schemas
# ---------------------------------------------------------------------------


class CategoryCreate(BaseModel):
    """Payload for creating a new category (admin only)."""

    name: str = Field(..., min_length=2, max_length=100)
    parent_id: Optional[uuid.UUID] = None
    description: Optional[str] = None
    is_active: bool = True


class CategoryUpdate(BaseModel):
    """Partial-update payload for an existing category (admin only)."""

    name: Optional[str] = Field(None, min_length=2, max_length=100)
    parent_id: Optional[uuid.UUID] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None


class CategoryResponse(BaseModel):
    """Public category representation with recursive children tree."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    parent_id: Optional[uuid.UUID] = None
    name: str
    slug: str
    description: Optional[str] = None
    is_active: bool
    children: List["CategoryResponse"] = []


# Pydantic v2 requires explicit rebuild for self-referencing models
CategoryResponse.model_rebuild()


# ---------------------------------------------------------------------------
# Brand schemas
# ---------------------------------------------------------------------------


class BrandCreate(BaseModel):
    """Payload for creating a new brand (admin only)."""

    name: str = Field(..., min_length=2, max_length=100)
    official_domain: Optional[str] = None
    logo_url: Optional[str] = None
    is_verified: bool = False
    is_active: bool = True


class BrandUpdate(BaseModel):
    """Partial-update payload for an existing brand (admin only)."""

    name: Optional[str] = Field(None, min_length=2, max_length=100)
    official_domain: Optional[str] = None
    logo_url: Optional[str] = None
    is_verified: Optional[bool] = None
    is_active: Optional[bool] = None


class BrandResponse(BaseModel):
    """Public brand representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    official_domain: Optional[str] = None
    logo_url: Optional[str] = None
    is_verified: bool
    is_active: bool
