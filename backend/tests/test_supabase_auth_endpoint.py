from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.database import get_db
from app.main import create_application
from app.services import auth_service, rate_limit_service, session_service, supabase_auth_service


class QueryResult:
    def scalar_one_or_none(self):
        return None


class FakeDatabase:
    def __init__(self):
        self.added = []
        self.execute = AsyncMock(side_effect=[QueryResult(), QueryResult()])
        self.flush = AsyncMock()
        self.commit = AsyncMock()

    def add(self, value):
        self.added.append(value)


@pytest.mark.asyncio
async def test_supabase_session_creates_a_local_buyer_session(monkeypatch):
    database = FakeDatabase()
    identity_id = UUID("b1e2babc-364d-4efb-902a-8fd0176e018a")

    async def provide_db():
        yield database

    application = create_application()
    application.dependency_overrides[get_db] = provide_db
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://project.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "public-key")
    monkeypatch.setattr(
        supabase_auth_service,
        "verify_access_token",
        AsyncMock(
            return_value=supabase_auth_service.SupabaseIdentity(
                id=identity_id,
                email="buyer@example.pk",
                user_metadata={"full_name": "A Buyer", "role_name": "buyer"},
            )
        ),
    )
    monkeypatch.setattr(auth_service, "get_user_by_email", AsyncMock(return_value=None))
    monkeypatch.setattr(rate_limit_service, "hit", AsyncMock())
    monkeypatch.setattr(
        session_service,
        "issue_session",
        AsyncMock(return_value=SimpleNamespace(access_token="access", refresh_token="refresh", csrf_token="csrf")),
    )

    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/auth/supabase/session",
            headers={"Authorization": "Bearer confirmed-token"},
        )

    assert response.status_code == 200, response.text
    assert response.json()["email"] == "buyer@example.pk"
    assert response.json()["is_email_verified"] is True
    assert response.json()["roles"] == ["buyer"]
    assert response.cookies.get("access_token") == "access"
    assert response.cookies.get("refresh_token") == "refresh"
    assert any(getattr(row, "name", None) == "buyer" for row in database.added)
    assert any(getattr(row, "auth_user_id", None) == identity_id for row in database.added)
