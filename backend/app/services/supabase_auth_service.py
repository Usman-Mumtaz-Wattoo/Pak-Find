from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
from fastapi import HTTPException, status

from app.core.config import settings


@dataclass(frozen=True)
class SupabaseIdentity:
    id: UUID
    email: str
    user_metadata: dict[str, Any]


async def verify_access_token(access_token: str) -> SupabaseIdentity:
    """Validate a Supabase access token against Auth and return its verified identity."""
    base_url = settings.SUPABASE_URL
    anon_key = settings.SUPABASE_ANON_KEY
    if settings.AUTH_PROVIDER != "supabase" or not base_url or not anon_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase authentication is not configured.",
        )

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.get(
                f"{base_url.rstrip('/')}/auth/v1/user",
                headers={
                    "apikey": anon_key,
                    "Authorization": f"Bearer {access_token}",
                },
            )
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase authentication is temporarily unavailable.",
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not reach Supabase authentication.",
        ) from exc

    if response.status_code in {400, 401, 403}:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired Supabase session.")
    if response.is_error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase authentication is temporarily unavailable.",
        )

    try:
        payload = response.json()
        identity_id = UUID(payload["id"])
        raw_email = payload["email"]
        if not isinstance(raw_email, str):
            raise ValueError("Supabase user response has no e-mail")
        email = raw_email.strip().lower()
        confirmed = bool(payload.get("email_confirmed_at") or payload.get("confirmed_at")) or payload.get("email_verified") is True
        user_metadata = payload.get("user_metadata")
        if not email or not isinstance(user_metadata, dict):
            raise ValueError("Supabase user response is incomplete")
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase returned an invalid user response.",
        ) from exc

    if not confirmed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Confirm your e-mail address before continuing.",
        )

    return SupabaseIdentity(
        id=identity_id,
        email=email,
        user_metadata=user_metadata,
    )
