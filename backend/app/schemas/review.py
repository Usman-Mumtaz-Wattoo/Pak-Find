"""Product review and rating schemas (Batch 5)."""

import uuid
from datetime import datetime
from typing import Dict, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ReviewCreate(BaseModel):
    order_item_id: uuid.UUID = Field(..., description="The delivered order line being reviewed")
    rating: int = Field(..., ge=1, le=5)
    body: Optional[str] = Field(default=None, max_length=2000)


class ReviewUpdate(BaseModel):
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    body: Optional[str] = Field(default=None, max_length=2000)


class ReviewReply(BaseModel):
    reply: str = Field(..., min_length=2, max_length=1000)


class ReviewResponse(BaseModel):
    """Public view: the reviewer is shown only as a verified buyer, never by name or id."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    seller_id: uuid.UUID
    rating: int
    body: Optional[str] = None
    verified_purchase: bool = True
    seller_reply: Optional[str] = None
    seller_replied_at: Optional[datetime] = None
    created_at: datetime
    updated_at: Optional[datetime] = None


class OwnReviewResponse(ReviewResponse):
    order_item_id: uuid.UUID
    status: str
    moderation_note: Optional[str] = None


class AdminReviewResponse(OwnReviewResponse):
    buyer_id: Optional[uuid.UUID] = None
    order_id: uuid.UUID


class RatingSummary(BaseModel):
    average: Optional[float] = None
    count: int = 0
    distribution: Dict[int, int] = Field(default_factory=dict)


class ReviewReportCreate(BaseModel):
    reason: Literal["abusive", "fake", "contact_details", "irrelevant", "other"]
    details: Optional[str] = Field(default=None, max_length=1000)


class ReviewReportReview(BaseModel):
    action: Literal["dismiss", "hide_review"]
    note: str = Field(..., min_length=10, max_length=2000)


class ReviewReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    review_id: uuid.UUID
    reporter_id: Optional[uuid.UUID] = None
    reason: str
    details: Optional[str] = None
    status: str
    review_action: Optional[str] = None
    review_note: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime


class ReviewStatusUpdate(BaseModel):
    status: Literal["published", "hidden"]
    note: str = Field(..., min_length=10, max_length=2000)
