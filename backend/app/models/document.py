"""Seller Document ORM Model for Vendor Identity & Verification."""

import uuid
from typing import TYPE_CHECKING, Any, Optional
from sqlalchemy import BigInteger, ForeignKey, String, Text, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.seller import SellerProfile


class SellerDocument(Base, TimestampMixin):
    """Private verification document uploaded by a seller (e.g. CNIC, NTN, utility bill)."""

    __tablename__ = "seller_documents"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    seller_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seller_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    file_storage_key: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    mime_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    file_size_bytes: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    review_status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        nullable=False,
    )
    rejection_reason: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )

    # Relationship to SellerProfile
    seller_profile: Mapped["SellerProfile"] = relationship(
        "SellerProfile",
        back_populates="documents",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "review_status" not in kwargs:
            kwargs["review_status"] = "pending"
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return (
            f"<SellerDocument(id={self.id}, type='{self.document_type}', "
            f"status='{self.review_status}', seller_id={self.seller_id})>"
        )
