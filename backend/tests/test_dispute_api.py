"""Unit and Integration Tests for Order Dispute & Mediation Engine."""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.dispute import DisputeMessage, OrderDispute
from app.models.order import Order
from app.models.seller import SellerProfile
from app.models.user import Role, User
from app.services import dispute_service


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
def buyer_user(buyer_role):
    user = User(
        id=uuid.uuid4(),
        email="buyer_dispute@pakfind.pk",
        full_name="Buyer Dispute",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(buyer_role)
    return user


@pytest.fixture
def seller_user(seller_role):
    user = User(
        id=uuid.uuid4(),
        email="seller_dispute@pakfind.pk",
        full_name="Seller Dispute",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(seller_role)
    return user


@pytest.fixture
def admin_user(admin_role):
    user = User(
        id=uuid.uuid4(),
        email="admin_dispute@pakfind.pk",
        full_name="Admin Arbitrator",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(admin_role)
    return user


@pytest.fixture
def seller_profile(seller_user):
    return SellerProfile(
        id=uuid.uuid4(),
        user_id=seller_user.id,
        business_name="Lahore Goods",
        slug="lahore-goods",
        city="Lahore",
        primary_area="Gulberg",
    )


@pytest.fixture
def paid_order(buyer_user, seller_profile):
    return Order(
        id=uuid.uuid4(),
        order_number="PAK-20261108-DISP",
        buyer_id=buyer_user.id,
        seller_id=seller_profile.id,
        status="paid",
        subtotal_paisa=300000,
        delivery_fee_paisa=20000,
        total_amount_paisa=320000,
        shipping_city="Lahore",
        shipping_area="Gulberg",
        shipping_address="Address 1",
        contact_phone="+923001234567",
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_buyer_create_dispute_success(client: AsyncClient, app, buyer_user, paid_order):
    """Test buyer filing a valid dispute on a paid order."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    mock_dispute = OrderDispute(
        id=uuid.uuid4(),
        order_id=paid_order.id,
        buyer_id=buyer_user.id,
        seller_id=paid_order.seller_id,
        reason="item_not_received",
        description="Parcel was never delivered by courier after 10 days.",
        status="open",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with patch.object(dispute_service, "create_dispute", new=AsyncMock(return_value=mock_dispute)) as mock_create:
        payload = {
            "order_id": str(paid_order.id),
            "reason": "item_not_received",
            "description": "Parcel was never delivered by courier after 10 days.",
        }
        res = await client.post("/api/v1/disputes", json=payload)
        assert res.status_code == 201
        data = res.json()
        assert data["order_id"] == str(paid_order.id)
        assert data["reason"] == "item_not_received"
        assert data["status"] == "open"
        mock_create.assert_awaited_once()

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_list_my_disputes(client: AsyncClient, app, buyer_user, paid_order):
    """Test retrieving user's dispute cases."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    mock_dispute = OrderDispute(
        id=uuid.uuid4(),
        order_id=paid_order.id,
        buyer_id=buyer_user.id,
        seller_id=paid_order.seller_id,
        reason="damaged_item",
        description="Screen arrived broken in package.",
        status="open",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with patch.object(dispute_service, "list_user_disputes", new=AsyncMock(return_value=[mock_dispute])):
        res = await client.get("/api/v1/disputes/me")
        assert res.status_code == 200
        data = res.json()
        assert len(data) == 1
        assert data[0]["reason"] == "damaged_item"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_add_dispute_message(client: AsyncClient, app, buyer_user):
    """Test participant sending a message within an active dispute."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    dispute_id = uuid.uuid4()
    mock_msg = DisputeMessage(
        id=uuid.uuid4(),
        dispute_id=dispute_id,
        sender_id=buyer_user.id,
        message_body="Attaching courier tracking receipt.",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with patch.object(dispute_service, "add_dispute_message", new=AsyncMock(return_value=mock_msg)):
        payload = {"message_body": "Attaching courier tracking receipt."}
        res = await client.post(f"/api/v1/disputes/{dispute_id}/messages", json=payload)
        assert res.status_code == 201
        data = res.json()
        assert data["dispute_id"] == str(dispute_id)
        assert data["message_body"] == "Attaching courier tracking receipt."

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_non_participant_forbidden_dispute_message(client: AsyncClient, app, buyer_user):
    """Test non-participant blocked from posting to dispute thread with 403."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    dispute_id = uuid.uuid4()
    with patch.object(
        dispute_service,
        "add_dispute_message",
        side_effect=dispute_service.HTTPException(status_code=403, detail="You are not authorized to participate in this dispute thread."),
    ):
        payload = {"message_body": "Unauthorized intruding message"}
        res = await client.post(f"/api/v1/disputes/{dispute_id}/messages", json=payload)
        assert res.status_code == 403

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_list_disputes(client: AsyncClient, app, admin_user, paid_order, buyer_user):
    """Test admin listing all dispute cases."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    mock_dispute = OrderDispute(
        id=uuid.uuid4(),
        order_id=paid_order.id,
        buyer_id=buyer_user.id,
        seller_id=paid_order.seller_id,
        reason="item_not_received",
        description="Tracking stalled.",
        status="open",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with patch.object(dispute_service, "list_admin_disputes", new=AsyncMock(return_value=[mock_dispute])):
        res = await client.get("/api/v1/admin/disputes")
        assert res.status_code == 200
        data = res.json()
        assert len(data) == 1
        assert data[0]["reason"] == "item_not_received"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_resolve_dispute_refund_buyer(client: AsyncClient, app, admin_user, paid_order, buyer_user):
    """Test admin arbitrating dispute with refund_buyer action."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    dispute_id = uuid.uuid4()
    mock_dispute = OrderDispute(
        id=dispute_id,
        order_id=paid_order.id,
        buyer_id=buyer_user.id,
        seller_id=paid_order.seller_id,
        reason="damaged_item",
        description="Broken item.",
        status="resolved_buyer_refund",
        resolution_notes="Courier confirmed damage in transit.",
        resolved_by_id=admin_user.id,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with patch.object(dispute_service, "resolve_dispute", new=AsyncMock(return_value=mock_dispute)):
        payload = {
            "resolution_action": "refund_buyer",
            "resolution_notes": "Courier confirmed damage in transit.",
        }
        res = await client.post(f"/api/v1/admin/disputes/{dispute_id}/resolve", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "resolved_buyer_refund"
        assert "Courier confirmed damage" in data["resolution_notes"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_non_admin_forbidden_from_resolving_dispute(client: AsyncClient, app, buyer_user):
    """Test non-admin user blocked from dispute resolution endpoint."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    dispute_id = uuid.uuid4()
    payload = {
        "resolution_action": "refund_buyer",
        "resolution_notes": "Attempting illegal self resolution.",
    }
    res = await client.post(f"/api/v1/admin/disputes/{dispute_id}/resolve", json=payload)
    assert res.status_code == 403

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_resolve_dispute_payout_seller(client: AsyncClient, app, admin_user, paid_order, buyer_user):
    """Test admin arbitrating dispute with payout_seller action."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    dispute_id = uuid.uuid4()
    mock_dispute = OrderDispute(
        id=dispute_id,
        order_id=paid_order.id,
        buyer_id=buyer_user.id,
        seller_id=paid_order.seller_id,
        reason="not_as_described",
        description="Color mismatch claim.",
        status="resolved_seller_payout",
        resolution_notes="Item matches vendor listing photos accurately.",
        resolved_by_id=admin_user.id,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with patch.object(dispute_service, "resolve_dispute", new=AsyncMock(return_value=mock_dispute)):
        payload = {
            "resolution_action": "payout_seller",
            "resolution_notes": "Item matches vendor listing photos accurately.",
        }
        res = await client.post(f"/api/v1/admin/disputes/{dispute_id}/resolve", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "resolved_seller_payout"
        assert "matches vendor listing" in data["resolution_notes"]

    app.dependency_overrides.clear()

