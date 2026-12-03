"""One-time 6-digit codes for e-mail verification, phone verification and password reset (Batch 9).

Rules (configurable in settings):

* A code is valid for VERIFICATION_CODE_TTL_MINUTES, works once, and only for the
  e-mail address / phone number it was sent to.
* Issuing a new code invalidates the previous open code of the same purpose.
* A new code can be requested at most once per VERIFICATION_RESEND_COOLDOWN_SECONDS
  and VERIFICATION_SENDS_PER_HOUR times per hour (per account and purpose).
* VERIFICATION_CODE_MAX_ATTEMPTS wrong entries block the code; a new one must be requested.
* Only an HMAC-SHA256 of the code (keyed with SECRET_KEY) is stored.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.user import User
from app.models.verification import VerificationCode
from app.services import rate_limit_service


def _hash(purpose: str, user_id, code: str) -> str:
    message = f"{purpose}:{user_id}:{code}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _latest(db: AsyncSession, user: User, purpose: str, *, lock: bool = False) -> VerificationCode | None:
    stmt = (
        select(VerificationCode)
        .where(VerificationCode.user_id == user.id, VerificationCode.purpose == purpose)
        .order_by(VerificationCode.created_at.desc())
        .limit(1)
    )
    if lock:
        stmt = stmt.with_for_update()
    return (await db.execute(stmt)).scalar_one_or_none()


async def seconds_until_resend(db: AsyncSession, user: User, purpose: str) -> int:
    latest = await _latest(db, user, purpose)
    if latest is None:
        return 0
    elapsed = (_now() - latest.created_at).total_seconds()
    return max(0, math.ceil(settings.VERIFICATION_RESEND_COOLDOWN_SECONDS - elapsed))


async def issue(db: AsyncSession, user: User, purpose: str, target: str) -> str:
    """Create a new code (caller commits and delivers it). Enforces cooldown and hourly limit."""
    wait = await seconds_until_resend(db, user, purpose)
    if wait > 0:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait {wait} seconds before requesting another code.",
            headers={"Retry-After": str(wait)},
        )
    await rate_limit_service.hit(
        db, f"code_{purpose}", str(user.id), limit=settings.VERIFICATION_SENDS_PER_HOUR, window_seconds=3600
    )
    now = _now()
    await db.execute(
        update(VerificationCode)
        .where(
            VerificationCode.user_id == user.id,
            VerificationCode.purpose == purpose,
            VerificationCode.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.add(
        VerificationCode(
            user_id=user.id,
            purpose=purpose,
            target=target,
            code_hash=_hash(purpose, user.id, code),
            attempts=0,
            expires_at=now + timedelta(minutes=settings.VERIFICATION_CODE_TTL_MINUTES),
            created_at=now,
        )
    )
    await db.flush()
    return code


async def cancel_open(db: AsyncSession, user: User, purpose: str) -> None:
    """Invalidate the open code, e.g. when it could not be delivered."""
    await db.execute(
        update(VerificationCode)
        .where(
            VerificationCode.user_id == user.id,
            VerificationCode.purpose == purpose,
            VerificationCode.consumed_at.is_(None),
        )
        .values(consumed_at=_now())
    )


class CodeRejected(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


async def check(db: AsyncSession, user: User, purpose: str, code: str, target: str, *, consume: bool) -> None:
    """Validate a code under a row lock. Wrong entries are counted (caller must commit either way).

    Raises ``CodeRejected``; the caller commits the attempt counter and then turns it
    into an HTTP error, so failed attempts are never rolled back.
    """
    row = await _latest(db, user, purpose, lock=True)
    generic = "The code is incorrect or has expired. Request a new code."
    if row is None or row.consumed_at is not None or row.target != target:
        raise CodeRejected(status.HTTP_400_BAD_REQUEST, generic)
    if row.expires_at <= _now():
        raise CodeRejected(status.HTTP_400_BAD_REQUEST, "The code has expired. Request a new code.")
    if row.attempts >= settings.VERIFICATION_CODE_MAX_ATTEMPTS:
        raise CodeRejected(status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong attempts. Request a new code.")
    if not hmac.compare_digest(row.code_hash, _hash(purpose, user.id, (code or "").strip())):
        row.attempts += 1
        left = settings.VERIFICATION_CODE_MAX_ATTEMPTS - row.attempts
        if left <= 0:
            raise CodeRejected(status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong attempts. Request a new code.")
        raise CodeRejected(status.HTTP_400_BAD_REQUEST, f"The code is incorrect. {left} attempt(s) left.")
    if consume:
        row.consumed_at = _now()
