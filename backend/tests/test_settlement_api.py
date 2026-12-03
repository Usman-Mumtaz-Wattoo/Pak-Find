"""Unit and Integration Tests for Platform Commission & Seller Settlements."""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.order import Order
from app.models.seller import SellerProfile
from app.models.settlement import PlatformCommission, SellerSettlement
from app.models.user import Role, User
from app.schemas.settlement import SellerBalanceSummary
from app.services import seller_service, settlement_service


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def seller_role():
    return Role(id=2, name="seller", description="Storefront Vendor")


@pytest.fixture
def admin_role():
    return Role(id=3, name="admin", description="Platform Administrator")


@pytest.fixture
def seller_user(seller_role):
    user = User(
        id=uuid.uuid4(),
        email="vendor_settle@pakfind.pk",
        full_name="Vendor Settle",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(seller_role)
    return user


@pytest.fixture
def admin_user(admin_role):
    user = User(
        id=uuid.uuid4(),
        email="admin_settle@pakfind.pk",
        full_name="Platform Admin",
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
        business_name="Lahore Crafts Co",
        slug="lahore-crafts-co",
        description="Authentic handicraft items.",
        city="Lahore",
        primary_area="Gulberg III",
        address="12 Main Boulevard",
        business_phone="+923001112233",
        verification_status="verified",
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_calculate_commission_domain_logic():
    """Verify 5% platform commission integer calculation on subtotal."""
    order = Order(
        id=uuid.uuid4(),
        order_number="PAK-TEST-001",
        buyer_id=uuid.uuid4(),
        seller_id=uuid.uuid4(),
        subtotal_paisa=100000,       # PKR 1,000
        delivery_fee_paisa=20000,    # PKR 200
        total_amount_paisa=120000,   # PKR 1,200
        shipping_city="Lahore",
        shipping_area="Gulberg",
        shipping_address="Address 1",
        contact_phone="+923001234567",
    )
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    mock_res = MagicMock()
    mock_res.scalars.return_value.first.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_res)

    commission = await settlement_service.calculate_and_record_commission(mock_db, order)

    # 5% of 100,000 is 5,000; Net seller is 95,000
    assert commission.gross_amount_paisa == 100000
    assert commission.commission_amount_paisa == 5000
    assert commission.net_seller_amount_paisa == 95000
    assert commission.status == "pending"


@pytest.mark.asyncio
async def test_get_seller_balance_summary(client: AsyncClient, app, seller_user, seller_profile):
    """Test seller retrieving their earnings and balance summary."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    balance = SellerBalanceSummary(
        seller_id=seller_profile.id,
        pending_balance_paisa=95000,
        settled_balance_paisa=190000,
        total_earned_paisa=285000,
        total_commission_paid_paisa=15000,
        eligible_for_payout_paisa=95000,
    )

    with patch.object(seller_service, "get_seller_by_user_id", new=AsyncMock(return_value=seller_profile)):
        with patch.object(settlement_service, "get_seller_balance_summary", new=AsyncMock(return_value=balance)):
            res = await client.get("/api/v1/settlements/me")
            assert res.status_code == 200
            data = res.json()
            assert data["seller_id"] == str(seller_profile.id)
            assert data["pending_balance_paisa"] == 95000
            assert data["settled_balance_paisa"] == 190000
            assert data["total_earned_paisa"] == 285000
            assert data["total_commission_paid_paisa"] == 15000

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_list_pending_settlements(client: AsyncClient, app, admin_user, seller_profile):
    """Test admin listing pending escrow commissions awaiting settlement."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    mock_comm = PlatformCommission(
        id=uuid.uuid4(),
        order_id=uuid.uuid4(),
        seller_id=seller_profile.id,
        gross_amount_paisa=100000,
        commission_rate="0.05",
        commission_amount_paisa=5000,
        net_seller_amount_paisa=95000,
        status="pending",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with patch.object(settlement_service, "list_pending_settlements", new=AsyncMock(return_value=[mock_comm])):
        res = await client.get("/api/v1/admin/settlements/pending")
        assert res.status_code == 200
        data = res.json()
        assert len(data) == 1
        assert data[0]["gross_amount_paisa"] == 100000
        assert data[0]["commission_amount_paisa"] == 5000
        assert data[0]["net_seller_amount_paisa"] == 95000

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_process_seller_payout(client: AsyncClient, app, admin_user, seller_profile):
    """Test admin executing settlement payout for a seller."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    mock_settlement = SellerSettlement(
        id=uuid.uuid4(),
        seller_id=seller_profile.id,
        settlement_number="SET-ABC12345",
        total_payout_paisa=95000,
        status="completed",
        payout_channel="bank_transfer",
        processed_at=datetime.now(timezone.utc),
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with patch.object(settlement_service, "process_seller_payout", new=AsyncMock(return_value=mock_settlement)):
        res = await client.post(f"/api/v1/admin/settlements/process/{seller_profile.id}")
        assert res.status_code == 201
        data = res.json()
        assert data["seller_id"] == str(seller_profile.id)
        assert data["settlement_number"] == "SET-ABC12345"
        assert data["total_payout_paisa"] == 95000
        assert data["status"] == "completed"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_non_admin_forbidden_settlements(client: AsyncClient, app, seller_user, seller_profile):
    """Test non-admin user is rejected from admin settlement endpoints with 403."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    res = await client.get("/api/v1/admin/settlements/pending")
    assert res.status_code == 403
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_process_seller_payout_no_funds(client: AsyncClient, app, admin_user, seller_profile):
    """Test admin payout processing fails with 400 when no funds are eligible."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    with patch.object(
        settlement_service,
        "process_seller_payout",
        side_effect=settlement_service.HTTPException(status_code=400, detail="No eligible funds available for settlement."),
    ):
        res = await client.post(f"/api/v1/admin/settlements/process/{seller_profile.id}")
        assert res.status_code == 400
        assert "No eligible funds" in res.json()["detail"]

    app.dependency_overrides.clear()
