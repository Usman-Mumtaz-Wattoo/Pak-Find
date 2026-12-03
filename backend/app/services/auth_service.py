import logging
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from fastapi import status
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.errors import CodedHTTPException
from app.core.security import JWTError, hash_password, verify_password
from app.models.user import Role, User
from app.schemas.auth import UserRegisterRequest

logger = logging.getLogger(__name__)

# bcrypt hash of a random throw-away string, used to equalise timing for unknown e-mails.
_DUMMY_HASH = hash_password("pakfind-timing-equaliser-not-a-password")


async def get_user_by_email(db: AsyncSession, email: str) -> Optional[User]:
    """Retrieve user by normalized lowercase email with roles loaded."""
    stmt = (
        select(User)
        .options(selectinload(User.roles))
        .where(User.email == email.strip().lower())
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_user_by_id(db: AsyncSession, user_id: UUID) -> Optional[User]:
    """Retrieve user by primary key UUID with roles loaded."""
    stmt = (
        select(User)
        .options(selectinload(User.roles))
        .where(User.id == user_id)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def register_user(db: AsyncSession, schema: UserRegisterRequest) -> User:
    """Register a new user account with assigned role and password hashing."""
    existing = await get_user_by_email(db, schema.email)
    if existing:
        # Never create a second account or touch the existing password. Tell the person
        # what to do next: finish verification, or log in / reset the password.
        if not existing.is_email_verified:
            raise CodedHTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This e-mail address is already registered but not verified yet. "
                "Enter the code we sent, or request a new one.",
                error_code="email_unverified",
            )
        raise CodedHTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered. Log in, or reset your password if you forgot it.",
            error_code="email_taken",
        )

    # Resolve or create target role (buyer or seller)
    role_stmt = select(Role).where(Role.name == schema.role_name)
    role_res = await db.execute(role_stmt)
    role = role_res.scalar_one_or_none()

    if not role:
        role = Role(
            name=schema.role_name,
            description=f"{schema.role_name.capitalize()} account",
        )
        db.add(role)
        await db.flush()

    new_user = User(
        email=schema.email,
        hashed_password=hash_password(schema.password),
        full_name=schema.full_name,
        phone_number=schema.phone_number,
        account_status="active",
        is_email_verified=False,
    )
    new_user.roles.append(role)

    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)

    logger.info("Registered user %s with role %s", new_user.id, schema.role_name)
    return new_user


async def authenticate_user(
    db: AsyncSession,
    email: str,
    password: str,
) -> Optional[User]:
    """Verify credentials, then the account state.

    Returns None for an unknown e-mail or a wrong password (one generic message, so the
    response does not reveal which). Only after the correct password is the account state
    reported: suspended or closed accounts and unverified e-mail addresses are refused
    with a specific code so the user knows what to do (no session is issued).
    """
    user = await get_user_by_email(db, email)
    if not user:
        # Spend the same bcrypt time as a real check so response time does not reveal accounts.
        verify_password(password, _DUMMY_HASH)
        return None

    if not verify_password(password, user.hashed_password):
        return None

    if user.account_status != "active":
        logger.warning("Login refused: account %s status is %s", user.id, user.account_status)
        raise CodedHTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is suspended. Contact PakFind support.",
            error_code="account_suspended",
        )

    if not user.is_email_verified:
        raise CodedHTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Verify your e-mail address before logging in. Enter the code we sent you, or request a new one.",
            error_code="email_not_verified",
        )

    return user


def generate_verification_token(user_id: UUID) -> str:
    """Generate a short-lived signed JWT for email verification (valid 24h)."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "type": "email_verify",
        "exp": now + timedelta(hours=24),
        "iat": now,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def verify_email_token(token: str) -> Optional[UUID]:
    """Validate email verification token and extract user UUID."""
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
        if payload.get("type") != "email_verify":
            return None
        sub = payload.get("sub")
        return UUID(sub) if sub else None
    except (JWTError, ValueError):
        return None


def generate_password_reset_token(user_id: UUID, session_version: int = 0) -> str:
    """Generate a signed JWT for password reset verification (valid 30m).

    ``sv`` binds the token to the account's current session version so it
    stops working after one successful reset (audit H-8).
    """
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "type": "password_reset",
        "exp": now + timedelta(minutes=30),
        "iat": now,
        "sv": int(session_version or 0),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def verify_password_reset_token_claims(token: str) -> Optional[tuple[UUID, int]]:
    """Validate a reset token and return ``(user_id, session_version)``."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if payload.get("type") != "password_reset" or not payload.get("sub"):
            return None
        return UUID(payload["sub"]), int(payload.get("sv", 0) or 0)
    except (JWTError, ValueError, TypeError):
        return None


