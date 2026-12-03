"""ORM models for hierarchical product categories and verified brands."""

from __future__ import annotations

import uuid
from typing import List, Optional

from sqlalchemy import Boolean, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.models.base import Base, TimestampMixin


class Category(Base, TimestampMixin):
    """Self-referencing hierarchical product category.

    Supports an unlimited depth tree where each category may have one
    optional parent and many children.  Slug is always stored lowercase.
    """

    __tablename__ = "categories"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    parent_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True
    )
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Relationships
    parent: Mapped[Optional["Category"]] = relationship(
        "Category",
        back_populates="children",
        remote_side="Category.id",
        foreign_keys=[parent_id],
    )
    children: Mapped[List["Category"]] = relationship(
        "Category",
        back_populates="parent",
        foreign_keys=[parent_id],
        cascade="all, delete-orphan",
    )

    @validates("slug")
    def _lowercase_slug(self, key: str, value: str) -> str:  # noqa: ARG002
        """Ensure slug is always stored in lowercase."""
        return value.lower() if value else value

    def __repr__(self) -> str:
        return f"<Category id={self.id} slug={self.slug!r}>"


class Brand(Base, TimestampMixin):
    """Official Pakistani brand with optional domain verification.

    Slug and official_domain are normalised on assignment.
    ``is_verified`` is set only by admin decision endpoints.
    """

    __tablename__ = "brands"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True
    )
    official_domain: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True
    )
    logo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Reserved for a future phase where a verified brand claims and manages its
    # own profile (decision D-7). Not used by any endpoint yet.
    managed_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    @validates("slug")
    def _lowercase_slug(self, key: str, value: str) -> str:  # noqa: ARG002
        """Ensure slug is always stored in lowercase."""
        return value.lower() if value else value

    def __repr__(self) -> str:
        return f"<Brand id={self.id} slug={self.slug!r}>"
