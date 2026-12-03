"""Product report (suspected counterfeit etc.) schemas — owner decision D-Brand."""

import uuid
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ProductReportCreate(BaseModel):
    reason: Literal["counterfeit", "misleading_brand", "prohibited_item", "other"]
    details: str = Field(..., min_length=10, max_length=2000)


class ProductReportReview(BaseModel):
    action: Literal["dismiss", "remove_brand_tag", "unpublish"]
    note: str = Field(..., min_length=10, max_length=2000)


class ProductReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    reporter_id: Optional[uuid.UUID] = None
    reason: str
    details: str
    brand_id_at_report: Optional[uuid.UUID] = None
    status: str
    review_action: Optional[str] = None
    review_note: Optional[str] = None
    reviewed_by_id: Optional[uuid.UUID] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime
