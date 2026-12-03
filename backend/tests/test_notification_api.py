"""Unit and Integration Tests for In-App Push Notifications."""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.notification import Notification
from app.models.user import Role, User
from app.services import notification_service


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def buyer_role():
    return Role(id=1, name="buyer", description="Regular Shopper")


@pytest.fixture
def buyer_user(buyer_role):
    user = User(
        id=uuid.uuid4(),
        email="notif_user@pakfind.pk",
        full_name="Notification Tester",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(buyer_role)
    return user


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_notifications(client: AsyncClient, app, buyer_user):
    """Test retrieving user notifications."""
    mock_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    mock_notif = Notification(
        id=uuid.uuid4(),
        user_id=buyer_user.id,
        title="Order Shipped",
        message="Your order #PAK-1234 has been dispatched via TCS.",
        notification_type="order_update",
        reference_id="PAK-1234",
        is_read=False,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with patch.object(notification_service, "get_user_notifications", new=AsyncMock(return_value=[mock_notif])):
        res = await client.get("/api/v1/notifications")
        assert res.status_code == 200
        data = res.json()
        assert len(data) == 1
        assert data[0]["title"] == "Order Shipped"
        assert data[0]["is_read"] is False

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_get_unread_notifications_count(client: AsyncClient, app, buyer_user):
    """Test fetching unread notification count."""
    mock_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    with patch.object(notification_service, "get_unread_count", new=AsyncMock(return_value=3)):
        res = await client.get("/api/v1/notifications/unread-count")
        assert res.status_code == 200
        data = res.json()
        assert data["unread_count"] == 3

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_mark_notification_as_read(client: AsyncClient, app, buyer_user):
    """Test marking an individual notification as read."""
    mock_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    notif_id = uuid.uuid4()
    mock_notif = Notification(
        id=notif_id,
        user_id=buyer_user.id,
        title="Bargain Accepted",
        message="Seller accepted your offer of PKR 4,500.",
        notification_type="bargain_update",
        reference_id="BARG-123",
        is_read=True,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with patch.object(notification_service, "mark_as_read", new=AsyncMock(return_value=mock_notif)):
        res = await client.patch(f"/api/v1/notifications/{notif_id}/read")
        assert res.status_code == 200
        data = res.json()
        assert data["id"] == str(notif_id)
        assert data["is_read"] is True

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_mark_all_notifications_as_read(client: AsyncClient, app, buyer_user):
    """Test bulk marking all user notifications as read."""
    mock_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    with patch.object(notification_service, "mark_all_as_read", new=AsyncMock(return_value=5)):
        res = await client.post("/api/v1/notifications/read-all")
        assert res.status_code == 200
        data = res.json()
        assert "5" in data["message"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_notifications_unauthenticated(client: AsyncClient, app):
    """Test unauthenticated user cannot access notifications."""
    app.dependency_overrides.clear()
    res = await client.get("/api/v1/notifications")
    assert res.status_code == 401
