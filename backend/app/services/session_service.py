"""Persistent session revocation and refresh-token rotation (audit M-1, H-8).

State lives in PostgreSQL (``revoked_tokens``, ``refresh_tokens`` and
``users.session_version``) so it survives restarts and is shared by every
worker process. Callers commit the surrounding transaction.
"""

from __future__ import annotations

import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import create_access_token, create_refresh_token, generate_csrf_token
from app.models.auth import RefreshToken, RevokedToken
from app.models.user import User

logger = logging.getLogger(__name__)


@dataclass
class IssuedSession:
    access_token: str
    refresh_token: str
    csrf_token: str


def _utc(ts: Optional[int | datetime]) -> Optional[datetime]:
    if ts is None:
        return None
    if isinstance(ts, (int, float)):
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


async def issue_session(db: AsyncSession, user: User, *, family_id: Optional[uuid.UUID] = None) -> IssuedSession:
    """Create an access/refresh pair and record the refresh token server-side."""
    version = int(user.session_version or 0)
    refresh_jti = secrets.token_urlsafe(24)
    expires_at = datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    db.add(
        RefreshToken(
            jti=refresh_jti,
            user_id=user.id,
            family_id=family_id or uuid.uuid4(),
            session_version=version,
            expires_at=expires_at,
        )
    )
    roles = [r.name for r in user.roles]
    return IssuedSession(
        access_token=create_access_token(subject=user.id, roles=roles, session_version=version),
        refresh_token=create_refresh_token(subject=user.id, jti=refresh_jti, session_version=version),
        csrf_token=generate_csrf_token(),
    )


async def revoke_token(
    db: AsyncSession,
    jti: str,
    *,
    expires_at: Optional[datetime],
    user_id: Optional[uuid.UUID] = None,
    token_type: str = "access",
    reason: str = "logout",
) -> None:
    """Block an access token identifier until it expires (idempotent)."""
    if not jti:
        return
    if await db.get(RevokedToken, jti) is not None:
        return
    db.add(
        RevokedToken(
            jti=jti,
            user_id=user_id,
            token_type=token_type,
            reason=reason,
            expires_at=expires_at or datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        )
    )


async def is_token_revoked(db: AsyncSession, jti: Optional[str]) -> bool:
    if not jti:
        return False
    found = await db.scalar(select(RevokedToken.jti).where(RevokedToken.jti == jti))
    return found is not None


async def revoke_refresh_token(db: AsyncSession, jti: Optional[str], *, reason: str) -> None:
    if not jti:
        return
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.jti == jti, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc), revoked_reason=reason)
    )


async def revoke_all_user_sessions(db: AsyncSession, user: User, *, reason: str) -> None:
    """End every session of ``user``: bump the session version and revoke refresh tokens."""
    user.session_version = int(user.session_version or 0) + 1
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc), revoked_reason=reason)
    )


class RefreshRejected(Exception):
    """Raised when a refresh token may not be exchanged."""


async def rotate_refresh_token(db: AsyncSession, *, jti: str, user: User, token_sv: int) -> IssuedSession:
    """Exchange a refresh token for a new pair. Reuse of a spent token revokes all sessions."""
    row = await db.scalar(select(RefreshToken).where(RefreshToken.jti == jti).with_for_update())
    now = datetime.now(timezone.utc)
    if row is None or row.user_id != user.id:
        raise RefreshRejected("unknown refresh token")
    if row.used_at is not None:
        # A spent token came back: either the client replayed it or it was stolen.
        logger.warning("Refresh token reuse detected for user %s; revoking all sessions", user.id)
        await revoke_all_user_sessions(db, user, reason="refresh_reuse")
        await db.commit()
        raise RefreshRejected("refresh token reuse detected")
    if row.revoked_at is not None or _utc(row.expires_at) <= now:
        raise RefreshRejected("refresh token revoked or expired")
    if token_sv != int(user.session_version or 0) or row.session_version != int(user.session_version or 0):
        raise RefreshRejected("session ended")
    issued = await issue_session(db, user, family_id=row.family_id)
    from app.core.security import decode_token  # local import to avoid a cycle at module load

    row.used_at = now
    row.replaced_by_jti = decode_token(issued.refresh_token).jti
    return issued


async def prune_expired(db: AsyncSession) -> int:
    """Delete revocation and refresh rows that can no longer matter. Returns rows removed."""
    now = datetime.now(timezone.utc)
    a = await db.execute(delete(RevokedToken).where(RevokedToken.expires_at < now))
    b = await db.execute(delete(RefreshToken).where(RefreshToken.expires_at < now))
    return (a.rowcount or 0) + (b.rowcount or 0)
