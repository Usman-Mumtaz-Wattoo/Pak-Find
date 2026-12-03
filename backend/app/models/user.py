import uuid
from typing import TYPE_CHECKING, Any, List, Optional
from sqlalchemy import Boolean, ForeignKey, Integer, String, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.seller import SellerProfile


class Role(Base):
    """Role model representing RBAC permissions (e.g. buyer, seller, admin)."""

    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(
        String(30),
        unique=True,
        nullable=False,
        index=True,
    )
    description: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )

    # Many-to-Many back-reference to users
    users: Mapped[List["User"]] = relationship(
        "User",
        secondary="user_roles",
        back_populates="roles",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<Role(id={self.id}, name='{self.name}')>"


class UserRole(Base):
    """Junction model mapping Users to Roles."""

    __tablename__ = "user_roles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,  # "users with role X" lookups (admin user filter)
    )

    def __repr__(self) -> str:
        return f"<UserRole(user_id={self.user_id}, role_id={self.role_id})>"


class User(Base, TimestampMixin):
    """User account model for PakFind platform authentication and identity."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True,
    )
    auth_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        unique=True,
        index=True,
        nullable=True,
    )
    hashed_password: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    full_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    phone_number: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
        index=True,
    )
    is_email_verified: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    # Set only after the user enters a code sent by SMS to phone_number (Batch 9);
    # reset whenever the number changes.
    is_phone_verified: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        nullable=False,
    )
    account_status: Mapped[str] = mapped_column(
        String(20),
        default="active",
        nullable=False,
    )

    # Incremented whenever every existing session must end (password reset,
    # refresh-token reuse, admin suspension). Tokens carry the value in "sv".
    session_version: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )

    # Many-to-Many relationship with Role
    roles: Mapped[List["Role"]] = relationship(
        "Role",
        secondary="user_roles",
        back_populates="users",
        lazy="selectin",
    )

    # 1-to-1 relationship with SellerProfile
    seller_profile: Mapped[Optional["SellerProfile"]] = relationship(
        "SellerProfile",
        uselist=False,
        back_populates="user",
        lazy="selectin",
    )

    def __init__(self, **kwargs: Any) -> None:
        if "id" not in kwargs:
            kwargs["id"] = uuid.uuid4()
        if "account_status" not in kwargs:
            kwargs["account_status"] = "active"
        if "is_email_verified" not in kwargs:
            kwargs["is_email_verified"] = False
        if "is_phone_verified" not in kwargs:
            kwargs["is_phone_verified"] = False
        if "session_version" not in kwargs:
            kwargs["session_version"] = 0
        super().__init__(**kwargs)

    @validates("email")
    def validate_email(self, key: str, email: str) -> str:
        """Ensure email is trimmed and normalized to lowercase."""
        if email:
            return email.strip().lower()
        return email

    def __repr__(self) -> str:
        return f"<User(id={self.id}, email='{self.email}', status='{self.account_status}')>"
