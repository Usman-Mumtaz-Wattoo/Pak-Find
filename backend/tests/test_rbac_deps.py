"""Unit and Integration Tests for RBAC Dependencies, CSRF Middleware, and Session Revocation."""

import uuid
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock
import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_active_user, require_roles
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    generate_csrf_token,
    hash_password,
)
from app.models.user import Role, User


@pytest.fixture
def buyer_user():
    """Create a buyer user entity with active status."""
    role = Role(id=1, name="buyer", description="Shopper")
    user = User(
        id=uuid.uuid4(),
        email="buyer@pakfind.pk",
        hashed_password=hash_password("Password123!"),
        full_name="Buyer User",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(role)
    return user


@pytest.fixture
def admin_user():
    """Create an admin user entity with active status."""
    role = Role(id=2, name="admin", description="Administrator")
    user = User(
        id=uuid.uuid4(),
        email="admin@pakfind.pk",
        hashed_password=hash_password("AdminPass123!"),
        full_name="Admin User",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(role)
    return user


@pytest.fixture
def suspended_user():
    """Create a user entity with suspended account status."""
    role = Role(id=1, name="buyer", description="Shopper")
    user = User(
        id=uuid.uuid4(),
        email="suspended@pakfind.pk",
        hashed_password=hash_password("Password123!"),
        full_name="Suspended User",
        account_status="suspended",
        is_email_verified=True,
    )
    user.roles.append(role)
    return user


def setup_db_mock_for_user(app: FastAPI, user: User | None):
    """Configure dependency override for get_db returning a mocked user query."""
    mock_db = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalars.return_value.first.return_value = user
    mock_db.execute = AsyncMock(return_value=mock_result)
    # Revocation lookup (revoked_tokens) finds nothing unless a test says otherwise.
    mock_db.scalar = AsyncMock(return_value=None)
    app.dependency_overrides[get_db] = lambda: mock_db
    return mock_db


@pytest.fixture
def rbac_app(app: FastAPI):
    """Add RBAC test endpoints to app instance."""
    @app.get("/api/v1/test/admin-only")
    async def admin_only_endpoint(current_user: User = Depends(require_roles("admin"))):
        return {"message": "Admin access granted", "user_id": str(current_user.id)}

    @app.post("/api/v1/test/state-changing")
    async def state_changing_endpoint(current_user: User = Depends(get_current_active_user)):
        return {"message": "State changed successfully"}

    return app


@pytest.fixture
async def rbac_client(rbac_app: FastAPI):
    """Async test client bound to rbac_app."""
    async with AsyncClient(
        transport=ASGITransport(app=rbac_app),
        base_url="http://test",
    ) as ac:
        yield ac


@pytest.mark.asyncio
async def test_get_current_user_via_cookie_success(rbac_client: AsyncClient, rbac_app: FastAPI, buyer_user: User):
    """Test GET /api/v1/auth/me with valid auth cookie returns HTTP 200 with user profile."""
    setup_db_mock_for_user(rbac_app, buyer_user)
    token = create_access_token(subject=buyer_user.id, roles=["buyer"])

    rbac_client.cookies.set("access_token", token)
    response = await rbac_client.get("/api/v1/auth/me")

    assert response.status_code == 200
    data = response.json()
    assert data["email"] == "buyer@pakfind.pk"
    assert data["full_name"] == "Buyer User"
    assert "buyer" in data["roles"]
    rbac_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_get_current_user_via_bearer_header_success(rbac_client: AsyncClient, rbac_app: FastAPI, buyer_user: User):
    """Test GET /api/v1/auth/me with Bearer token header returns HTTP 200."""
    setup_db_mock_for_user(rbac_app, buyer_user)
    token = create_access_token(subject=buyer_user.id, roles=["buyer"])

    response = await rbac_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["email"] == buyer_user.email
    rbac_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_unauthenticated_request_returns_401(rbac_client: AsyncClient, rbac_app: FastAPI):
    """Test accessing protected route without cookies or headers returns HTTP 401."""
    response = await rbac_client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


@pytest.mark.asyncio
async def test_expired_or_invalid_token_returns_401(rbac_client: AsyncClient, rbac_app: FastAPI, buyer_user: User):
    """Test request with expired token returns HTTP 401."""
    expired_token = create_access_token(
        subject=buyer_user.id,
        roles=["buyer"],
        expires_delta=timedelta(seconds=-10),
    )

    rbac_client.cookies.set("access_token", expired_token)
    response = await rbac_client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired token"

    # Test malformed token string
    rbac_client.cookies.set("access_token", "invalid.jwt.token")
    resp_malformed = await rbac_client.get("/api/v1/auth/me")
    assert resp_malformed.status_code == 401
    assert resp_malformed.json()["detail"] == "Invalid or expired token"


@pytest.mark.asyncio
async def test_revoked_token_returns_401(rbac_client: AsyncClient, rbac_app: FastAPI, buyer_user: User):
    """Test request with revoked token JTI returns HTTP 401 Token has been revoked."""
    mock_db = setup_db_mock_for_user(rbac_app, buyer_user)
    token_jti = "test-revoked-jti-12345"
    token = create_access_token(subject=buyer_user.id, roles=["buyer"], jti=token_jti)

    # The revoked_tokens lookup returns this jti (persistent store is exercised
    # for real in tests/integration/test_batch4_security.py).
    mock_db.scalar = AsyncMock(return_value=token_jti)

    rbac_client.cookies.set("access_token", token)
    response = await rbac_client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "Token has been revoked"
    rbac_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_user_session_invalidation_returns_401(rbac_client: AsyncClient, rbac_app: FastAPI, buyer_user: User):
    """Test revoke_all_user_sessions invalidates all tokens issued prior to revocation."""
    setup_db_mock_for_user(rbac_app, buyer_user)
    token = create_access_token(subject=buyer_user.id, roles=["buyer"], session_version=0)

    # Revoking all sessions increments the user's session version.
    buyer_user.session_version = 1

    rbac_client.cookies.set("access_token", token)
    response = await rbac_client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "Token has been revoked"
    rbac_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_suspended_account_status_returns_403(rbac_client: AsyncClient, rbac_app: FastAPI, suspended_user: User):
    """Test get_current_active_user rejects suspended accounts with HTTP 403."""
    setup_db_mock_for_user(rbac_app, suspended_user)
    token = create_access_token(subject=suspended_user.id, roles=["buyer"])

    rbac_client.cookies.set("access_token", token)
    response = await rbac_client.get("/api/v1/auth/me")

    assert response.status_code == 403
    assert response.json()["detail"] == "Account is not active"
    rbac_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_role_authorization_boundary(rbac_client: AsyncClient, rbac_app: FastAPI, buyer_user: User, admin_user: User):
    """Test require_roles('admin') grants access to admin and denies buyer with HTTP 403."""
    # 1. Buyer attempting to access admin route -> 403 Forbidden
    setup_db_mock_for_user(rbac_app, buyer_user)
    buyer_token = create_access_token(subject=buyer_user.id, roles=["buyer"])
    rbac_client.cookies.set("access_token", buyer_token)

    response_buyer = await rbac_client.get("/api/v1/test/admin-only")
    assert response_buyer.status_code == 403
    assert response_buyer.json()["detail"] == "Insufficient permissions for this action"

    # 2. Admin accessing admin route -> 200 OK
    setup_db_mock_for_user(rbac_app, admin_user)
    admin_token = create_access_token(subject=admin_user.id, roles=["admin"])
    rbac_client.cookies.set("access_token", admin_token)

    response_admin = await rbac_client.get("/api/v1/test/admin-only")
    assert response_admin.status_code == 200
    assert response_admin.json()["message"] == "Admin access granted"
    assert response_admin.json()["user_id"] == str(admin_user.id)

    rbac_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_csrf_middleware_blocks_missing_or_invalid_header(
    rbac_client: AsyncClient,
    rbac_app: FastAPI,
    buyer_user: User,
):
    """Test state-changing request with cookie auth but missing or mismatched CSRF token returns 403."""
    setup_db_mock_for_user(rbac_app, buyer_user)
    token = create_access_token(subject=buyer_user.id, roles=["buyer"])
    csrf_token = generate_csrf_token()

    rbac_client.cookies.set("access_token", token)
    rbac_client.cookies.set("csrf_token", csrf_token)

    # Case A: Missing X-CSRF-Token header
    response_missing = await rbac_client.post("/api/v1/test/state-changing")
    assert response_missing.status_code == 403
    assert response_missing.json()["detail"] == "CSRF token missing or invalid"

    # Case B: Mismatched X-CSRF-Token header
    response_invalid = await rbac_client.post(
        "/api/v1/test/state-changing",
        headers={"X-CSRF-Token": "completely_wrong_csrf_token"},
    )
    assert response_invalid.status_code == 403
    assert response_invalid.json()["detail"] == "CSRF token missing or invalid"

    rbac_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_csrf_middleware_accepts_valid_header(
    rbac_client: AsyncClient,
    rbac_app: FastAPI,
    buyer_user: User,
):
    """Test state-changing request with matching cookie and X-CSRF-Token header succeeds."""
    setup_db_mock_for_user(rbac_app, buyer_user)
    token = create_access_token(subject=buyer_user.id, roles=["buyer"])
    csrf_token = generate_csrf_token()

    rbac_client.cookies.set("access_token", token)
    rbac_client.cookies.set("csrf_token", csrf_token)

    response = await rbac_client.post(
        "/api/v1/test/state-changing",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert response.status_code == 200
    assert response.json()["message"] == "State changed successfully"
    rbac_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_logout_revokes_token(
    rbac_client: AsyncClient,
    rbac_app: FastAPI,
    buyer_user: User,
):
    """Test logout endpoint records the token JTI as revoked."""
    mock_db = setup_db_mock_for_user(rbac_app, buyer_user)
    mock_db.get = AsyncMock(return_value=None)
    mock_db.add = MagicMock()
    token_jti = "logout-test-jti-999"
    token = create_access_token(subject=buyer_user.id, roles=["buyer"], jti=token_jti)
    csrf_token = generate_csrf_token()

    rbac_client.cookies.set("access_token", token)
    rbac_client.cookies.set("csrf_token", csrf_token)

    response = await rbac_client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert response.status_code == 200
    assert response.json()["message"] == "Successfully logged out"

    # A RevokedToken row for this jti was added and committed
    added = [c.args[0] for c in mock_db.add.call_args_list]
    assert any(getattr(o, "jti", None) == token_jti for o in added)
    mock_db.commit.assert_awaited()
    rbac_app.dependency_overrides.clear()
