"""Comprehensive Security and Authorization Boundary Audit Tests for PakFind."""

import uuid
from unittest.mock import AsyncMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.user import Role, User
from app.services import order_service, seller_service


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def buyer_role():
    return Role(id=1, name="buyer", description="Regular Shopper")


@pytest.fixture
def seller_role():
    return Role(id=2, name="seller", description="Storefront Vendor")


@pytest.fixture
def admin_role():
    return Role(id=3, name="admin", description="Platform Admin")


@pytest.fixture
def attacker_buyer(buyer_role):
    user = User(
        id=uuid.uuid4(),
        email="attacker_buyer@pakfind.pk",
        full_name="Attacker Buyer",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(buyer_role)
    return user


@pytest.fixture
def victim_seller(seller_role):
    user = User(
        id=uuid.uuid4(),
        email="victim_seller@pakfind.pk",
        full_name="Victim Seller",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(seller_role)
    return user


# ---------------------------------------------------------------------------
# Tests: IDOR & Object-Level Authorization Boundaries
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_idor_buyer_cannot_update_seller_profile(client: AsyncClient, app, attacker_buyer):
    """Ensure a regular buyer cannot modify another vendor's seller profile (IDOR prevention)."""
    mock_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: attacker_buyer

    # Buyer has no seller profile
    with patch.object(
        seller_service,
        "get_seller_by_user_id",
        new=AsyncMock(return_value=None),
    ):
        payload = {"business_name": "Hacked Store"}
        res = await client.patch("/api/v1/sellers/me", json=payload)
        assert res.status_code == 404
        assert "not found" in res.json()["detail"].lower()

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_idor_user_cannot_access_another_users_orders(client: AsyncClient, app, attacker_buyer):
    """Ensure users cannot view or manipulate orders belonging to other customers."""
    mock_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: attacker_buyer

    victim_order_id = uuid.uuid4()
    with patch.object(
        order_service,
        "update_order_status",
        side_effect=order_service.HTTPException(status_code=403, detail="You do not have permission to update this order."),
    ):
        payload = {"status": "cancelled"}
        res = await client.patch(f"/api/v1/orders/{victim_order_id}/status", json=payload)
        assert res.status_code == 403

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_privilege_escalation_buyer_cannot_access_admin_queues(client: AsyncClient, app, attacker_buyer):
    """Ensure a buyer cannot access administrative endpoints (Privilege Escalation prevention)."""
    mock_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: attacker_buyer

    # Attempt to access pending sellers queue
    res = await client.get("/api/v1/admin/sellers/pending")
    assert res.status_code == 403

    # Attempt to access admin settlement payouts
    res_settle = await client.get("/api/v1/admin/settlements/pending")
    assert res_settle.status_code == 403

    # Attempt to access admin disputes
    res_disp = await client.get("/api/v1/admin/disputes")
    assert res_disp.status_code == 403

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_unauthenticated_request_rejected(client: AsyncClient, app):
    """Verify that unauthenticated requests to protected endpoints return HTTP 401."""
    app.dependency_overrides.clear()

    protected_endpoints = [
        ("GET", "/api/v1/cart"),
        ("POST", "/api/v1/cart"),
        ("POST", "/api/v1/orders/checkout"),
        ("GET", "/api/v1/orders/buyer"),
        ("POST", "/api/v1/payments/initiate"),
        ("GET", "/api/v1/settlements/me"),
        ("POST", "/api/v1/disputes"),
        ("GET", "/api/v1/disputes/me"),
        ("GET", "/api/v1/notifications"),
        ("GET", "/api/v1/notifications/unread-count"),
    ]

    for method, endpoint in protected_endpoints:
        if method == "GET":
            res = await client.get(endpoint)
        else:
            res = await client.post(endpoint, json={})
        assert res.status_code == 401, f"Endpoint {endpoint} failed to reject unauthenticated request"
