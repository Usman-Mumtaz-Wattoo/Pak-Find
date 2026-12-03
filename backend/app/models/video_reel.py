"""Video & Reel Product Discovery ORM Model."""

from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class VideoReel(Base, TimestampMixin):
    """Short product discovery video/reel linked to a seller's published product."""

    __tablename__ = "video_reels"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    seller_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("seller_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    caption: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    video_url: Mapped[str] = mapped_column(String(500), nullable=False)
    thumbnail_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    moderation_status: Mapped[str] = mapped_column(
        String(30),
        default="approved",
        server_default="approved",
        nullable=False,
        index=True,
    )
    moderation_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    view_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)

    product = relationship("Product", lazy="selectin")
    seller = relationship("SellerProfile", lazy="selectin")

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "moderation_status" not in kwargs:
            kwargs["moderation_status"] = "approved"
        if "view_count" not in kwargs:
            kwargs["view_count"] = 0
        if "is_active" not in kwargs:
            kwargs["is_active"] = True
        super().__init__(**kwargs)
