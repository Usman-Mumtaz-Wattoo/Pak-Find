"""Security, Cryptographic, and Session Cookie Utilities.

This module provides production-grade security utilities for PakFind:
- Password hashing and verification via Passlib/Bcrypt.
- JWT Access and Refresh token generation and payload verification.
- Cryptographic CSRF token generation and constant-time verification.
- Host-only, HTTP-only, and SameSite cookie lifecycle helpers.
"""

import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Union
from uuid import UUID

from fastapi import Response
import jwt

# One name for every JWT failure (bad signature, expired, malformed), used across the app.
JWTError = jwt.PyJWTError
from pydantic import BaseModel, Field

from app.core.config import settings

# ---------------------------------------------------------------------------
# Compatibility Shim: Passlib 1.7.4 with modern Bcrypt (>= 4.1.2)
# ---------------------------------------------------------------------------
import bcrypt

# Ensure __about__ version string is available for passlib introspection
if not hasattr(bcrypt, "__about__"):
    bcrypt.__about__ = type("About", (), {"__version__": getattr(bcrypt, "__version__", "4.1.2")})()

# Truncate passwords exceeding bcrypt's 72-byte limit to prevent ValueErrors
_orig_bcrypt_hashpw = bcrypt.hashpw


def _safe_bcrypt_hashpw(password: Union[str, bytes], salt: bytes) -> bytes:
    if isinstance(password, str):
        password = password.encode("utf-8")
    if len(password) > 72:
        password = password[:72]
    return _orig_bcrypt_hashpw(password, salt)


bcrypt.hashpw = _safe_bcrypt_hashpw

from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class TokenPayload(BaseModel):
    """Schema representing decoded authentication token claims."""

    sub: Optional[str] = Field(default=None, description="Subject (User ID)")
    exp: Optional[int] = Field(default=None, description="Expiration UNIX timestamp")
    iat: Optional[int] = Field(default=None, description="Issued-at UNIX timestamp")
    jti: Optional[str] = Field(default=None, description="JWT Unique Token ID")
    type: Optional[str] = Field(default="access", description="Token type (access/refresh)")
    sv: int = Field(default=0, description="User session version at issue time")
    extra_claims: Dict[str, Any] = Field(
        default_factory=dict, description="Additional role and authorization claims"
    )


# ---------------------------------------------------------------------------
# Password Security Utilities
# ---------------------------------------------------------------------------
def hash_password(plain_password: str) -> str:
    """Hash a plain text password using bcrypt."""
    return pwd_context.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against a stored bcrypt hash."""
    return pwd_context.verify(plain_password, hashed_password)


# ---------------------------------------------------------------------------
# JWT Token Management Utilities
# ---------------------------------------------------------------------------
def create_access_token(
    subject: Union[str, UUID],
    roles: List[str],
    expires_delta: Optional[timedelta] = None,
    jti: Optional[str] = None,
    session_version: int = 0,
) -> str:
    """Generate a signed JWT access token with user roles, expiration, and unique JTI."""
    now = datetime.now(timezone.utc)
    if expires_delta is not None:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    if jti is None:
        jti = str(secrets.token_urlsafe(16))

    to_encode: Dict[str, Any] = {
        "sub": str(subject),
        "roles": roles,
        "type": "access",
        "exp": expire,
        "iat": now,
        "jti": jti,
        "sv": int(session_version or 0),
    }
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(
    subject: Union[str, UUID],
    expires_delta: Optional[timedelta] = None,
    jti: Optional[str] = None,
    session_version: int = 0,
) -> str:
    """Generate a signed JWT refresh token with extended validity."""
    now = datetime.now(timezone.utc)
    if expires_delta is not None:
        expire = now + expires_delta
    else:
        expire = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    if jti is None:
        jti = str(secrets.token_urlsafe(16))

    to_encode: Dict[str, Any] = {
        "sub": str(subject),
        "type": "refresh",
        "exp": expire,
        "iat": now,
        "jti": jti,
        "sv": int(session_version or 0),
    }
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> TokenPayload:
    """Decode and validate a JWT access or refresh token.

    Raises:
        JWTError: If token is malformed, has invalid signature, or is expired.
    """
    payload = jwt.decode(
        token,
        settings.SECRET_KEY,
        algorithms=[settings.ALGORITHM],
    )
    sub: Optional[str] = payload.get("sub")
    exp: Optional[int] = payload.get("exp")
    iat: Optional[int] = payload.get("iat")
    jti: Optional[str] = payload.get("jti")
    token_type: str = payload.get("type", "access")
    roles: List[str] = payload.get("roles", [])

    return TokenPayload(
        sub=sub,
        exp=exp,
        iat=iat,
        jti=jti,
        type=token_type,
        sv=int(payload.get("sv", 0) or 0),
        extra_claims={"roles": roles},
    )


# ---------------------------------------------------------------------------
# CSRF Protection Utilities
# ---------------------------------------------------------------------------
def generate_csrf_token() -> str:
    """Generate a cryptographically secure URL-safe CSRF token."""
    return secrets.token_urlsafe(32)


def verify_csrf_token(token: str, expected_token: str) -> bool:
    """Verify CSRF token using constant-time string comparison."""
    if not token or not expected_token:
        return False
    return hmac.compare_digest(token, expected_token)


# ---------------------------------------------------------------------------
# Host-Only & HTTP-Only Cookie Helpers
# ---------------------------------------------------------------------------
def set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
) -> None:
    """Configure secure authentication and double-submit CSRF cookies on a response."""
    # Access Token (HTTP-Only, short-lived)
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        domain=settings.COOKIE_DOMAIN,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )

    # Refresh Token (HTTP-Only, long-lived)
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        domain=settings.COOKIE_DOMAIN,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/",
    )

    # CSRF Token (Readable by frontend client for Double Submit Cookie pattern)
    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        httponly=False,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        domain=settings.COOKIE_DOMAIN,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/",
    )
    # Also returned as a header so a frontend on another subdomain (which cannot read
    # the API's cookie) can send it back in X-CSRF-Token.
    response.headers["X-CSRF-Token"] = csrf_token


def clear_auth_cookies(response: Response) -> None:
    """Clear all authentication and CSRF cookies on the client."""
    response.delete_cookie(
        key="access_token",
        domain=settings.COOKIE_DOMAIN,
        path="/",
    )
    response.delete_cookie(
        key="refresh_token",
        domain=settings.COOKIE_DOMAIN,
        path="/",
    )
    response.delete_cookie(
        key="csrf_token",
        domain=settings.COOKIE_DOMAIN,
        path="/",
    )
