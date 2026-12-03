"""Buyer/user reports about products, e.g. suspected counterfeits (owner decision D-Brand)."""

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import TIMESTAMP, ForeignKey, Index, String, Text, UUID, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin

REPORT_REASONS = ("counterfeit", "misleading_brand", "prohibited_item", "other")
REPORT_STATUSES = ("open", "dismissed", "actioned")
REVIEW_ACTIONS = ("dismiss", "remove_brand_tag", "unpublish")


class ProductReport(Base, TimestampMixin):
    __tablename__ = "product_reports"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reporter_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[str] = mapped_column(String(30), nullable=False)
    details: Mapped[str] = mapped_column(Text, nullable=False)
    # Brand on the product when the report was filed (the tag may be removed later).
    brand_id_at_report: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open", server_default="open")
    review_action: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    review_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewed_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), nullable=True)

    __table_args__ = (
        # One open report per reporter per product (duplicates are rejected).
        Index(
            "uq_product_reports_open_per_reporter",
            "product_id",
            "reporter_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
        Index("ix_product_reports_status", "status"),
    )
