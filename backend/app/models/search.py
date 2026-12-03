"""Search Embedding and Vector Baseline ORM Model."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any, Optional
from sqlalchemy import ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.product import Product


class ProductEmbedding(Base, TimestampMixin):
    """Searchable text chunk and lightweight vector data placeholder for a product."""

    __tablename__ = "product_embeddings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    embedding_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    vector_data: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    image_vector_json: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )

    # Relationship
    product: Mapped["Product"] = relationship(
        "Product",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return f"<ProductEmbedding(product_id={self.product_id})>"
