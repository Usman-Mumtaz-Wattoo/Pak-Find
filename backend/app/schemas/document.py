"""Pydantic schemas and DTOs for Seller Verification Documents and Admin Decisions."""

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SellerDocumentResponse(BaseModel):
    """Serialized representation of an uploaded seller verification document."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    seller_id: UUID
    document_type: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    review_status: str
    rejection_reason: Optional[str] = None
    created_at: Optional[datetime] = None


class SellerVerificationDecisionRequest(BaseModel):
    """Payload for admin verification review decisions."""

    status: str = Field(
        ...,
        pattern="^(verified|rejected|suspended)$",
        description="Updated verification status: 'verified', 'rejected', or 'suspended'",
    )
    rejection_reason: Optional[str] = Field(
        default=None,
        description="Explanation required if status is 'rejected'",
    )

    @model_validator(mode="after")
    def validate_rejection_reason(self) -> "SellerVerificationDecisionRequest":
        """Ensure rejection_reason is provided when status is 'rejected'."""
        if self.status == "rejected" and (not self.rejection_reason or not self.rejection_reason.strip()):
            raise ValueError("rejection_reason is required when rejecting verification")
        return self
