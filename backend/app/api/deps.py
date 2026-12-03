"""FastAPI Security and Authorization Dependency Guards.

Provides dependencies for:
- Current user resolution via secure HTTP-Only cookie or Bearer header (`get_current_user`).
- Active account status verification (`get_current_active_user`).
- Role-Based Access Control enforcement (`require_roles`).
"""

from dataclasses import dataclass
from typing import Callable, Optional
from uuid import UUID

from fastapi import Query, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.security import decode_token
from app.models.user import User
from app.services import session_service


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    """Extract, validate, and retrieve the current authenticated User entity.

    Checks HTTP-Only 'access_token' cookie first, falling back to 'Authorization: Bearer' header.
    Validates token signature, expiration, and session revocation.
    """
    token: Optional[str] = request.cookies.get("access_token")
    if not token:
        auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
        elif auth_header:
            token = auth_header.strip()

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_token(token)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Only short-lived access tokens may authenticate API calls. Refresh, email
    # verification and password-reset tokens share the signing key, so their
    # type claim must be enforced explicitly (audit C-7).
    if not payload.sub or payload.type != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Parse subject UUID
    try:
        user_uuid = UUID(payload.sub)
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Eager load user and associated roles
    query = select(User).options(selectinload(User.roles)).where(User.id == user_uuid)
    result = await db.execute(query)
    user = result.scalars().first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Persistent revocation (audit M-1): a logout blocks this token's jti, and a
    # password reset / reuse detection / suspension bumps the session version.
    if payload.sv != int(user.session_version or 0) or await session_service.is_token_revoked(db, payload.jti):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


async def get_optional_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    """Return the authenticated active User if a valid access token is present, else None."""
    try:
        user = await get_current_user(request, db)
        return await get_current_active_user(user)
    except HTTPException:
        return None


async def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Ensure the authenticated user account is in 'active' status."""
    if current_user.account_status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is not active",
        )
    return current_user


def require_roles(*allowed_roles: str) -> Callable:
    """Factory creating an authorization dependency requiring specified roles.

    Args:
        *allowed_roles: One or more role names permitted to access the endpoint.

    Returns:
        Callable dependency validating the active user's roles.
    """

    async def role_checker(
        current_user: User = Depends(get_current_active_user),
    ) -> User:
        user_role_names = [role.name for role in current_user.roles]
        if not any(role in allowed_roles for role in user_role_names):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this action",
            )
        return current_user

    return role_checker


@dataclass(frozen=True)
class Page:
    limit: int
    offset: int


def pagination(
    limit: int = Query(50, ge=1, le=200, description="Maximum items to return (1-200)"),
    offset: int = Query(0, ge=0, le=100_000, description="Items to skip"),
) -> Page:
    """Bounded list pagination shared by list endpoints (audit M-6)."""
    return Page(limit=limit, offset=offset)
