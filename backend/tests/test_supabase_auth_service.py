from uuid import UUID

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.services import supabase_auth_service


class SupabaseAuthResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self.payload = payload
        self.is_error = status_code >= 400

    def json(self):
        return self.payload


class SupabaseAuthClient:
    response: SupabaseAuthResponse
    requested_url: str | None = None
    requested_headers: dict[str, str] | None = None

    def __init__(self, *, timeout: float):
        assert timeout == 8.0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def get(self, url: str, *, headers: dict[str, str]):
        type(self).requested_url = url
        type(self).requested_headers = headers
        return self.response


@pytest.mark.asyncio
async def test_supabase_access_token_requires_confirmed_email(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://project.supabase.co/")
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "public-key")
    monkeypatch.setattr(supabase_auth_service.httpx, "AsyncClient", SupabaseAuthClient)

    SupabaseAuthClient.response = SupabaseAuthResponse(
        200,
        {
            "id": "72035b7a-b940-4e8d-92db-8915d6eeb7bd",
            "email": "buyer@example.pk",
            "email_confirmed_at": "2026-12-01T10:00:00Z",
            "user_metadata": {"full_name": "A Buyer"},
        },
    )
    identity = await supabase_auth_service.verify_access_token("token")

    assert identity.id == UUID("72035b7a-b940-4e8d-92db-8915d6eeb7bd")
    assert identity.email == "buyer@example.pk"
    assert SupabaseAuthClient.requested_url == "https://project.supabase.co/auth/v1/user"
    assert SupabaseAuthClient.requested_headers == {
        "apikey": "public-key",
        "Authorization": "Bearer token",
    }

    SupabaseAuthClient.response = SupabaseAuthResponse(
        200,
        {
            "id": "72035b7a-b940-4e8d-92db-8915d6eeb7bd",
            "email": "buyer@example.pk",
            "user_metadata": {"full_name": "A Buyer"},
        },
    )
    with pytest.raises(HTTPException) as result:
        await supabase_auth_service.verify_access_token("unconfirmed-token")
    assert result.value.status_code == 403


@pytest.mark.asyncio
async def test_supabase_auth_rejects_invalid_access_token(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://project.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "public-key")
    monkeypatch.setattr(supabase_auth_service.httpx, "AsyncClient", SupabaseAuthClient)
    SupabaseAuthClient.response = SupabaseAuthResponse(401, {})

    with pytest.raises(HTTPException) as result:
        await supabase_auth_service.verify_access_token("invalid-token")
    assert result.value.status_code == 401
