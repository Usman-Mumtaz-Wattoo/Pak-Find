from uuid import UUID

import pytest

from app.core.config import settings
from app.services import supabase_auth_service


@pytest.mark.asyncio
async def test_supabase_session_creates_verified_profile(api, monkeypatch):
    identity_id = UUID("b1e2babc-364d-4efb-902a-8fd0176e018a")

    async def verify_access_token(access_token: str):
        assert access_token == "confirmed-supabase-token"
        return supabase_auth_service.SupabaseIdentity(
            id=identity_id,
            email="new-user@test.pk",
            user_metadata={"full_name": "New User", "phone_number": "03001234567", "role_name": "buyer"},
        )

    monkeypatch.setattr(settings, "AUTH_PROVIDER", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "public-test-key")
    monkeypatch.setattr(supabase_auth_service, "verify_access_token", verify_access_token)

    response = await api.post(
        "/api/v1/auth/supabase/session",
        headers={"Authorization": "Bearer confirmed-supabase-token"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["email"] == "new-user@test.pk"
    assert response.json()["is_email_verified"] is True
    assert response.json()["roles"] == ["buyer"]
    assert response.cookies.get("access_token")
    assert response.cookies.get("refresh_token")
    assert (await api.get("/api/v1/auth/me")).status_code == 200


@pytest.mark.asyncio
async def test_supabase_session_links_existing_account_without_role_escalation(api, monkeypatch):
    registration = await api.post(
        "/api/v1/auth/register",
        json={
            "email": "existing-user@test.pk",
            "password": "StrongPass123",
            "full_name": "Existing User",
            "role_name": "buyer",
        },
    )
    assert registration.status_code == 201, registration.text

    identity_id = UUID("c2f3cabc-475e-4efb-a13b-9fe1287f129b")

    async def verify_access_token(_access_token: str):
        return supabase_auth_service.SupabaseIdentity(
            id=identity_id,
            email="existing-user@test.pk",
            user_metadata={"full_name": "Changed Name", "role_name": "seller"},
        )

    monkeypatch.setattr(settings, "AUTH_PROVIDER", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "public-test-key")
    monkeypatch.setattr(supabase_auth_service, "verify_access_token", verify_access_token)

    response = await api.post(
        "/api/v1/auth/supabase/session",
        headers={"Authorization": "Bearer confirmed-supabase-token"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["roles"] == ["buyer"]
    assert response.json()["is_email_verified"] is True
    assert response.json()["full_name"] == "Existing User"

    legacy_register = await api.post(
        "/api/v1/auth/register",
        json={
            "email": "legacy-register@test.pk",
            "password": "StrongPass123",
            "full_name": "Legacy Register",
            "role_name": "buyer",
        },
    )
    assert legacy_register.status_code == 410
