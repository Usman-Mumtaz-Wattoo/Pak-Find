"""Personal Shopping Advisor (AI Assistant B) ORM Models."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any, List, Optional

from sqlalchemy import BigInteger, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User


class ShoppingAdvisorSession(Base, TimestampMixin):
    """Multi-turn Personal Shopping Advisor session for a buyer."""

    __tablename__ = "shopping_advisor_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(
        String(200),
        default="Shopping Advice Session",
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="active",
        nullable=False,
    )
    budget_min_paisa: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    budget_max_paisa: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    preferred_city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    extracted_preferences: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    user: Mapped["User"] = relationship("User")
    messages: Mapped[List["ShoppingAdvisorMessage"]] = relationship(
        "ShoppingAdvisorMessage",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ShoppingAdvisorMessage.created_at",
        lazy="selectin",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "status" not in kwargs:
            kwargs["status"] = "active"
        if "title" not in kwargs:
            kwargs["title"] = "Shopping Advice Session"
        super().__init__(**kwargs)


class ShoppingAdvisorMessage(Base, TimestampMixin):
    """Individual turn message inside a Personal Shopping Advisor session."""

    __tablename__ = "shopping_advisor_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("shopping_advisor_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,  # "user" | "assistant"
    )
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    recommended_product_ids: Mapped[Optional[List[str]]] = mapped_column(JSONB, nullable=True)

    session: Mapped["ShoppingAdvisorSession"] = relationship(
        "ShoppingAdvisorSession",
        back_populates="messages",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        super().__init__(**kwargs)
