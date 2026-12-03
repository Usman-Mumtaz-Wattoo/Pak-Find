"""PostgreSQL-backed fixed-window rate limiting (audit H-11).

Uses one atomic ``INSERT ... ON CONFLICT DO UPDATE ... RETURNING`` per check,
so concurrent requests across workers share the same counter. No Redis is
required (owner decision D-10 is still open). The counter row is committed
immediately on its own connection-level transaction so a rejected or failed
request still counts.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from fastapi import HTTPException, Request
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.auth import RateLimitBucket


def client_ip(request: Request) -> str:
    """Client address. ``X-Forwarded-For`` is honoured only when explicitly trusted."""
    if settings.TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "unknown")[:64]


def _subject_key(value: str) -> str:
    # Emails are hashed so the table does not become a list of addresses.
    return hashlib.sha256(value.strip().lower().encode()).hexdigest()[:32]


async def hit(db: AsyncSession, action: str, subject: str, *, limit: int, window_seconds: int, hashed: bool = False) -> int:
    """Count one event and raise HTTP 429 when ``limit`` is exceeded within the window."""
    if not settings.RATE_LIMIT_ENABLED:
        return 0
    now = datetime.now(timezone.utc)
    epoch = int(now.timestamp())
    window_start = datetime.fromtimestamp(epoch - epoch % window_seconds, tz=timezone.utc)
    key = f"{action}:{_subject_key(subject) if hashed else subject}"
    stmt = (
        insert(RateLimitBucket)
        .values(key=key, window_start=window_start, count=1)
        .on_conflict_do_update(
            index_elements=[RateLimitBucket.key, RateLimitBucket.window_start],
            set_={"count": RateLimitBucket.count + 1},
        )
        .returning(RateLimitBucket.count)
    )
    count = (await db.execute(stmt)).scalar_one()
    await db.commit()
    if count > limit:
        retry_after = window_seconds - (epoch % window_seconds)
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    return count


async def check(db: AsyncSession, action: str, subject: str, *, limit: int, window_seconds: int, hashed: bool = False) -> None:
    """Raise HTTP 429 if ``limit`` events were already counted in the current window (no increment)."""
    if not settings.RATE_LIMIT_ENABLED:
        return
    from sqlalchemy import select

    now = datetime.now(timezone.utc)
    epoch = int(now.timestamp())
    window_start = datetime.fromtimestamp(epoch - epoch % window_seconds, tz=timezone.utc)
    key = f"{action}:{_subject_key(subject) if hashed else subject}"
    count = await db.scalar(
        select(RateLimitBucket.count).where(RateLimitBucket.key == key, RateLimitBucket.window_start == window_start)
    )
    if count is not None and count >= limit:
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please try again later.",
            headers={"Retry-After": str(window_seconds - (epoch % window_seconds))},
        )


async def prune(db: AsyncSession, older_than_seconds: int = 86400) -> int:
    cutoff = datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() - older_than_seconds, tz=timezone.utc)
    result = await db.execute(delete(RateLimitBucket).where(RateLimitBucket.window_start < cutoff))
    return result.rowcount or 0
