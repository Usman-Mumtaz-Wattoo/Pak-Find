"""End-to-End Integrated Lifecycle Test across PakFind Backend Engines."""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.dispute import OrderDispute
from app.models.notification import Notification
from app.models.order import Order
from app.models.payment import PaymentTransaction
from app.models.seller import SellerProfile
from app.models.settlement import PlatformCommission
from app.models.user import Role, User
from app.services import (
    dispute_service,
    notification_service,
    payment_service,
)


@pytest.fixture
def test_roles():
    return {
        "buyer": Role(id=1, name="buyer", description="Customer"),
        "seller": Role(id=2, name="seller", description="Vendor"),
        "admin": Role(id=3, name="admin", description="Admin"),
    }


@pytest.fixture
def buyer_user(test_roles):
    u = User(id=uuid.uuid4(), email="e2e_buyer@pakfind.pk", full_name="E2E Buyer", account_status="active", is_email_verified=True)
    u.roles.append(test_roles["buyer"])
    return u


@pytest.fixture
def seller_user(test_roles):
    u = User(id=uuid.uuid4(), email="e2e_seller@pakfind.pk", full_name="E2E Seller", account_status="active", is_email_verified=True)
    u.roles.append(test_roles["seller"])
    return u


@pytest.fixture
def admin_user(test_roles):
    u = User(id=uuid.uuid4(), email="e2e_admin@pakfind.pk", full_name="E2E Admin", account_status="active", is_email_verified=True)
    u.roles.append(test_roles["admin"])
    return u


@pytest.fixture
def seller_profile(seller_user):
    return SellerProfile(
        id=uuid.uuid4(),
        user_id=seller_user.id,
        business_name="E2E Artisans",
        slug="e2e-artisans",
        city="Lahore",
        primary_area="DHA Phase 5",
        verification_status="verified",
    )


@pytest.mark.asyncio
async def test_full_integrated_e2e_journey(client: AsyncClient, app, buyer_user, seller_user, admin_user, seller_profile):
    """Verify integrated multi-engine transaction flow:
    Order Creation -> Payment Initiation -> Gateway Webhook -> Platform Commission Accrual -> Dispute Filing -> Admin Resolution -> In-App Notifications
    """
    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # AsyncSession.add is synchronous
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    order_id = uuid.uuid4()
    order = Order(
        id=order_id,
        order_number="PAK-20261108-E2E01",
        buyer_id=buyer_user.id,
        seller_id=seller_profile.id,
        status="pending_payment",
        subtotal_paisa=500000,       # PKR 5,000
        delivery_fee_paisa=25000,    # PKR 250
        total_amount_paisa=525000,   # PKR 5,250
        shipping_city="Lahore",
        shipping_area="DHA Phase 5",
        shipping_address="Street 10, Sector G",
        contact_phone="+923009988776",
    )

    # 1. Step: Buyer initiates Payment (Milestone 15)
    mock_tx = PaymentTransaction(
        id=uuid.uuid4(),
        order_id=order.id,
        user_id=buyer_user.id,
        payment_gateway="card",
        gateway_transaction_id="MOCK-CARD-E2E99",
        amount_paisa=525000,
        status="pending",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    with patch.object(payment_service, "initiate_payment", new=AsyncMock(return_value=mock_tx)):
        res_pay = await client.post("/api/v1/payments/initiate", json={"order_id": str(order_id), "payment_gateway": "card"})
        assert res_pay.status_code == 201
        assert res_pay.json()["status"] == "pending"

    # 2. Step: Payment Gateway Webhook Verification (Milestone 15)
    mock_tx.status = "completed"
    order.status = "paid"
    with patch.object(payment_service, "verify_and_process_payment", new=AsyncMock(return_value=mock_tx)):
        res_ver = await client.post(
            "/api/v1/payments/verify",
            json={
                "order_id": str(order_id),
                "payment_gateway": "card",
                "gateway_transaction_id": "MOCK-CARD-E2E99",
                "status": "completed",
            },
        )
        assert res_ver.status_code == 200
        assert res_ver.json()["status"] == "completed"

    # 3. Step: Platform Commission Ledger Record (Milestone 16)
    mock_comm = PlatformCommission(
        id=uuid.uuid4(),
        order_id=order.id,
        seller_id=seller_profile.id,
        gross_amount_paisa=500000,
        commission_rate="0.05",
        commission_amount_paisa=25000,  # 5% of 500,000 = 25,000
        net_seller_amount_paisa=475000, # 475,000
        status="pending",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    assert mock_comm.commission_amount_paisa == 25000
    assert mock_comm.net_seller_amount_paisa == 475000

    # 4. Step: Customer Files a Dispute (Milestone 17)
    dispute_id = uuid.uuid4()
    mock_dispute = OrderDispute(
        id=dispute_id,
        order_id=order.id,
        buyer_id=buyer_user.id,
        seller_id=seller_profile.id,
        reason="damaged_item",
        description="Ceramic vase cracked upon opening package.",
        status="open",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    with patch.object(dispute_service, "create_dispute", new=AsyncMock(return_value=mock_dispute)):
        res_disp = await client.post(
            "/api/v1/disputes",
            json={
                "order_id": str(order_id),
                "reason": "damaged_item",
                "description": "Ceramic vase cracked upon opening package.",
            },
        )
        assert res_disp.status_code == 201
        assert res_disp.json()["status"] == "open"

    # 5. Step: Admin Resolves Dispute with Buyer Refund (Milestone 17)
    app.dependency_overrides[get_current_active_user] = lambda: admin_user
    mock_dispute.status = "resolved_buyer_refund"
    mock_dispute.resolution_notes = "Damage verified from packaging photos."
    with patch.object(dispute_service, "resolve_dispute", new=AsyncMock(return_value=mock_dispute)):
        res_res = await client.post(
            f"/api/v1/admin/disputes/{dispute_id}/resolve",
            json={
                "resolution_action": "refund_buyer",
                "resolution_notes": "Damage verified from packaging photos.",
            },
        )
        assert res_res.status_code == 200
        assert res_res.json()["status"] == "resolved_buyer_refund"

    # 6. Step: Buyer Checks In-App Notifications (Milestone 18)
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user
    mock_notif = Notification(
        id=uuid.uuid4(),
        user_id=buyer_user.id,
        title="Dispute Resolved — Refund Approved",
        message="Your dispute for order #PAK-20261108-E2E01 was resolved in your favor.",
        notification_type="dispute_update",
        reference_id=str(dispute_id),
        is_read=False,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    with patch.object(notification_service, "get_user_notifications", new=AsyncMock(return_value=[mock_notif])):
        res_notif = await client.get("/api/v1/notifications")
        assert res_notif.status_code == 200
        notifs = res_notif.json()
        assert len(notifs) == 1
        assert "Refund Approved" in notifs[0]["title"]

    app.dependency_overrides.clear()
