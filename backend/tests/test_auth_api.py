import uuid
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.core.database import get_db
from app.core.security import hash_password
from app.models.user import Role, User
from app.services import auth_service


@pytest.fixture
def dummy_user():
    """Create a mock user with buyer role for testing."""
    role = Role(id=1, name="buyer", description="Shopper account")
    user = User(
        id=uuid.uuid4(),
        email="testbuyer@pakfind.pk",
        hashed_password=hash_password("Password123!"),
        full_name="Ahmad Bilal",
        account_status="active",
        is_email_verified=False,
    )
    user.roles.append(role)
    return user


@pytest.fixture
def mock_db_session():
    """Create an AsyncMock session for route dependency injection."""
    session = AsyncMock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    session.add = MagicMock()  # Session.add is synchronous
    return session


@pytest.mark.asyncio
async def test_register_user_success(client: AsyncClient, app, mock_db_session, dummy_user):
    """Test user registration returns HTTP 201 and omits password hashes."""
    app.dependency_overrides[get_db] = lambda: mock_db_session

    with patch.object(auth_service, "register_user", new_callable=AsyncMock) as mock_reg:
        mock_reg.return_value = dummy_user

        payload = {
            "email": "testbuyer@pakfind.pk",
            "password": "SecurePassword123!",
            "full_name": "Ahmad Bilal",
            "role_name": "buyer",
        }
        response = await client.post("/api/v1/auth/register", json=payload)

        assert response.status_code == 201
        data = response.json()
        assert data["email"] == "testbuyer@pakfind.pk"
        assert data["full_name"] == "Ahmad Bilal"
        assert data["roles"] == ["buyer"]
        assert "hashed_password" not in data
        assert "password" not in data

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_register_duplicate_email(client: AsyncClient, app, mock_db_session):
    """Test registration with existing email returns HTTP 400."""
    from fastapi import HTTPException

    app.dependency_overrides[get_db] = lambda: mock_db_session

    with patch.object(
        auth_service,
        "register_user",
        side_effect=HTTPException(status_code=400, detail="Email already registered"),
    ):
        payload = {
            "email": "testbuyer@pakfind.pk",
            "password": "SecurePassword123!",
            "full_name": "Ahmad Bilal",
            "role_name": "buyer",
        }
        response = await client.post("/api/v1/auth/register", json=payload)

        assert response.status_code == 400
        assert response.json()["detail"] == "Email already registered"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_register_validation_errors(client: AsyncClient):
    """Test that invalid payload formats return HTTP 422 Unprocessable Entity."""
    # Invalid email and short password
    invalid_payload = {
        "email": "not-a-valid-email",
        "password": "short",
        "full_name": "A",
        "role_name": "invalid_role",
    }
    response = await client.post("/api/v1/auth/register", json=invalid_payload)
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_login_success(client: AsyncClient, app, mock_db_session, dummy_user):
    """Test user login returns HTTP 200 and sets access, refresh, and csrf cookies."""
    app.dependency_overrides[get_db] = lambda: mock_db_session

    with patch.object(auth_service, "authenticate_user", new_callable=AsyncMock) as mock_auth:
        mock_auth.return_value = dummy_user

        payload = {
            "email": "testbuyer@pakfind.pk",
            "password": "Password123!",
        }
        response = await client.post("/api/v1/auth/login", json=payload)

        assert response.status_code == 200
        data = response.json()
        assert data["email"] == "testbuyer@pakfind.pk"
        assert data["roles"] == ["buyer"]

        # Verify Set-Cookie headers
        cookie_headers = [h for k, h in response.headers.raw if k.lower() == b"set-cookie"]
        cookie_str = " ".join([c.decode("latin-1") for c in cookie_headers])

        assert "access_token=" in cookie_str
        assert "refresh_token=" in cookie_str
        assert "csrf_token=" in cookie_str
        assert "httponly" in cookie_str.lower()
        assert "samesite=lax" in cookie_str.lower()

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_login_invalid_credentials(client: AsyncClient, app, mock_db_session):
    """Test user login with incorrect password returns HTTP 401."""
    app.dependency_overrides[get_db] = lambda: mock_db_session

    with patch.object(auth_service, "authenticate_user", new_callable=AsyncMock) as mock_auth:
        mock_auth.return_value = None

        payload = {
            "email": "testbuyer@pakfind.pk",
            "password": "WrongPassword!",
        }
        response = await client.post("/api/v1/auth/login", json=payload)

        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid email or password"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_logout(client: AsyncClient):
    """Test logout returns HTTP 200 and expires cookies."""
    response = await client.post("/api/v1/auth/logout")

    assert response.status_code == 200
    assert response.json() == {"message": "Successfully logged out"}

    # Verify cookies have expired/deletion headers
    cookie_headers = [h for k, h in response.headers.raw if k.lower() == b"set-cookie"]
    cookie_str = " ".join([c.decode("latin-1") for c in cookie_headers])
    assert "max-age=0" in cookie_str.lower() or "expires=" in cookie_str.lower()


@pytest.mark.asyncio
async def test_verify_email_flow(client: AsyncClient, app, mock_db_session, dummy_user):
    """Test email verification with valid and invalid tokens."""
    app.dependency_overrides[get_db] = lambda: mock_db_session

    valid_token = auth_service.generate_verification_token(dummy_user.id)

    with patch.object(auth_service, "get_user_by_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = dummy_user

        # Valid token test
        response = await client.post(
            "/api/v1/auth/verify-email",
            json={"token": valid_token},
        )
        assert response.status_code == 200
        assert response.json() == {"message": "Email successfully verified"}
        assert dummy_user.is_email_verified is True

        # Invalid token test
        bad_response = await client.post(
            "/api/v1/auth/verify-email",
            json={"token": "invalid_or_expired_token"},
        )
        assert bad_response.status_code == 400
        assert "Invalid or expired" in bad_response.json()["detail"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_password_reset_workflow(client: AsyncClient, app, mock_db_session, dummy_user, monkeypatch):
    """Test password reset request and confirmation workflows under disabled email delivery."""
    app.dependency_overrides[get_db] = lambda: mock_db_session

    # Isolate environment: explicitly disable email delivery for this test
    monkeypatch.setattr(settings, "EMAIL_BACKEND", "disabled")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "SMTP_SENDER", "")

    with patch.object(auth_service, "get_user_by_email", new_callable=AsyncMock) as mock_email, \
         patch.object(auth_service, "get_user_by_id", new_callable=AsyncMock) as mock_id:

        mock_email.return_value = dummy_user
        mock_id.return_value = dummy_user

        # 1. Request reset with email disabled (D-9 fallback message)
        req_response = await client.post(
            "/api/v1/auth/request-password-reset",
            json={"email": "testbuyer@pakfind.pk"},
        )
        assert req_response.status_code == 200
        assert "not enabled" in req_response.json()["message"]

        # 2. Confirm reset with valid token
        reset_token = auth_service.generate_password_reset_token(dummy_user.id)
        confirm_response = await client.post(
            "/api/v1/auth/reset-password",
            json={
                "token": reset_token,
                "new_password": "BrandNewPassword2026!",
            },
        )
        assert confirm_response.status_code == 200
        assert confirm_response.json() == {"message": "Password successfully reset"}

        # 3. Confirm reset with invalid token
        invalid_confirm = await client.post(
            "/api/v1/auth/reset-password",
            json={
                "token": "malformed_reset_token",
                "new_password": "BrandNewPassword2026!",
            },
        )
        assert invalid_confirm.status_code == 400
        assert "Invalid or expired" in invalid_confirm.json()["detail"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_password_reset_workflow_email_enabled(client: AsyncClient, app, mock_db_session, dummy_user, monkeypatch):
    """Test password reset request and enumeration protection under enabled email delivery."""
    app.dependency_overrides[get_db] = lambda: mock_db_session

    # Isolate environment with dummy SMTP settings (no real external dispatch)
    monkeypatch.setattr(settings, "EMAIL_BACKEND", "smtp")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.dummy-test.local")
    monkeypatch.setattr(settings, "SMTP_SENDER", "noreply@pakfind.pk")

    from app.services import email_service

    with patch.object(auth_service, "get_user_by_email", new_callable=AsyncMock) as mock_email, \
         patch.object(email_service, "queue") as mock_queue, \
         patch.object(email_service, "deliver_in_background", new_callable=AsyncMock):

        # Case A: Existing active user
        mock_email.return_value = dummy_user
        res_existing = await client.post(
            "/api/v1/auth/request-password-reset",
            json={"email": "testbuyer@pakfind.pk"},
        )
        assert res_existing.status_code == 200
        assert "instructions will arrive shortly" in res_existing.json()["message"]
        assert mock_queue.called

        mock_queue.reset_mock()

        # Case B: Non-existent user (anti-enumeration: identical response, no email queued)
        mock_email.return_value = None
        res_unknown = await client.post(
            "/api/v1/auth/request-password-reset",
            json={"email": "nonexistent@pakfind.pk"},
        )
        assert res_unknown.status_code == 200
        assert "instructions will arrive shortly" in res_unknown.json()["message"]
        assert not mock_queue.called

    app.dependency_overrides.clear()
