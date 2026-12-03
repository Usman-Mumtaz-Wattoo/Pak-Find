import uuid
from datetime import timedelta
import pytest
from fastapi import Response
from app.core.security import JWTError

from app.core.security import (
    clear_auth_cookies,
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_csrf_token,
    hash_password,
    set_auth_cookies,
    verify_csrf_token,
    verify_password,
)


def test_password_hash_and_verification():
    """Verify password hashing, correct verification, and rejection of invalid passwords."""
    plain = "MySecretPass_2026!"
    hashed = hash_password(plain)

    # Must be valid bcrypt hash format
    assert hashed.startswith("$2b$") or hashed.startswith("$2a$")
    assert hashed != plain

    # Successful verification
    assert verify_password(plain, hashed) is True

    # Failed verification
    assert verify_password("WrongPassword!", hashed) is False
    assert verify_password("", hashed) is False


def test_long_password_hashing():
    """Verify that passwords exceeding 72 bytes are safely hashed without crashing."""
    long_pass = "SuperSecureLongPassword123!" + "X" * 60
    diff_long_pass = "DifferentLongPassword123!" + "X" * 60
    hashed = hash_password(long_pass)
    assert verify_password(long_pass, hashed) is True
    assert verify_password(diff_long_pass, hashed) is False


def test_jwt_access_token_creation_and_decoding():
    """Verify JWT access token encoding, payload claims decoding, and expiration."""
    user_id = uuid.uuid4()
    roles = ["buyer", "seller"]
    token = create_access_token(subject=user_id, roles=roles)

    assert isinstance(token, str)
    payload = decode_token(token)

    assert payload.sub == str(user_id)
    assert payload.type == "access"
    assert payload.extra_claims["roles"] == roles
    assert payload.exp is not None


def test_jwt_refresh_token_creation_and_decoding():
    """Verify JWT refresh token encoding and claims."""
    user_id = uuid.uuid4()
    token = create_refresh_token(subject=user_id)

    assert isinstance(token, str)
    payload = decode_token(token)

    assert payload.sub == str(user_id)
    assert payload.type == "refresh"
    assert payload.exp is not None


def test_jwt_token_expiration_handling():
    """Verify that expired JWT tokens raise JWTError upon decoding."""
    user_id = uuid.uuid4()
    expired_token = create_access_token(
        subject=user_id,
        roles=["admin"],
        expires_delta=timedelta(seconds=-10),
    )

    with pytest.raises(JWTError):
        decode_token(expired_token)


def test_jwt_invalid_signature_handling():
    """Verify that malformed or forged JWT tokens raise JWTError."""
    with pytest.raises(JWTError):
        decode_token("invalid.token.string.format")


def test_csrf_token_generation_and_verification():
    """Verify CSRF token uniqueness and constant-time comparison validation."""
    csrf1 = generate_csrf_token()
    csrf2 = generate_csrf_token()

    assert csrf1 != csrf2
    assert len(csrf1) >= 32

    # Verification checks
    assert verify_csrf_token(csrf1, csrf1) is True
    assert verify_csrf_token(csrf1, csrf2) is False
    assert verify_csrf_token("", csrf1) is False
    assert verify_csrf_token(csrf1, "") is False
    assert verify_csrf_token("", "") is False


def test_set_auth_cookies_attributes():
    """Verify that auth cookies configure HttpOnly, SameSite, and path attributes correctly."""
    response = Response()
    access = "test_access_token_val"
    refresh = "test_refresh_token_val"
    csrf = "test_csrf_token_val"

    set_auth_cookies(
        response=response,
        access_token=access,
        refresh_token=refresh,
        csrf_token=csrf,
    )

    cookie_headers = [h.decode("latin-1") for k, h in response.raw_headers if k.lower() == b"set-cookie"]
    assert len(cookie_headers) == 3

    access_cookie = next(h for h in cookie_headers if "access_token" in h)
    refresh_cookie = next(h for h in cookie_headers if "refresh_token" in h)
    csrf_cookie = next(h for h in cookie_headers if "csrf_token" in h)

    # Access Token must be HttpOnly and SameSite=lax
    assert "access_token=test_access_token_val" in access_cookie
    assert "httponly" in access_cookie.lower()
    assert "samesite=lax" in access_cookie.lower()
    assert "path=/" in access_cookie.lower()

    # Refresh Token must be HttpOnly and SameSite=lax
    assert "refresh_token=test_refresh_token_val" in refresh_cookie
    assert "httponly" in refresh_cookie.lower()
    assert "samesite=lax" in refresh_cookie.lower()

    # CSRF Token must be readable by JavaScript client (NOT HttpOnly) for Double Submit Cookie
    assert "csrf_token=test_csrf_token_val" in csrf_cookie
    assert "httponly" not in csrf_cookie.lower()
    assert "samesite=lax" in csrf_cookie.lower()


def test_clear_auth_cookies():
    """Verify that clear_auth_cookies sets expired deletion headers for all auth cookies."""
    response = Response()
    clear_auth_cookies(response)

    cookie_headers = [h.decode("latin-1") for k, h in response.raw_headers if k.lower() == b"set-cookie"]
    assert len(cookie_headers) == 3

    for cookie_header in cookie_headers:
        assert 'max-age=0' in cookie_header.lower() or 'expires=' in cookie_header.lower()
