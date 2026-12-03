"""Unit and Integration Tests for Payment Gateway Integration & Verification."""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.order import Order
from app.models.payment import PaymentTransaction
from app.models.user import Role, User
from app.services import payment_service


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
        email="shopper_pay@pakfind.pk",
        full_name="Shopper Pay",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(buyer_role)
    return user


@pytest.fixture
def sample_order(buyer_user):
    return Order(
        id=uuid.uuid4(),
        order_number="PAK-20261108-TEST",
        buyer_id=buyer_user.id,
        seller_id=uuid.uuid4(),
        status="pending_payment",
        subtotal_paisa=500000,       # PKR 5,000
        delivery_fee_paisa=25000,    # PKR 250
        total_amount_paisa=525000,   # PKR 5,250
        shipping_city="Lahore",
        shipping_area="Gulberg III",
        shipping_address="Plaza 45, Main Boulevard",
        contact_phone="+923001234567",
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_initiate_card_payment(client: AsyncClient, app, buyer_user, sample_order):
    """Test initiating card payment returns pending payment transaction."""
    mock_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    mock_tx = PaymentTransaction(
        id=uuid.uuid4(),
        order_id=sample_order.id,
        user_id=buyer_user.id,
        payment_gateway="card",
        gateway_transaction_id="MOCK-CARD-12345678",
        amount_paisa=525000,
        status="pending",
        payment_metadata="Initiated via card",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with patch.object(payment_service, "initiate_payment", new=AsyncMock(return_value=mock_tx)) as mock_init:
        payload = {
            "order_id": str(sample_order.id),
            "payment_gateway": "card",
        }
        res = await client.post("/api/v1/payments/initiate", json=payload)
        assert res.status_code == 201
        data = res.json()
        assert data["order_id"] == str(sample_order.id)
        assert data["payment_gateway"] == "card"
        assert data["status"] == "pending"
        assert data["amount_paisa"] == 525000
        mock_init.assert_awaited_once()

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_initiate_cod_payment(client: AsyncClient, app, buyer_user, sample_order):
    """Test initiating cash on delivery (COD) completes transaction immediately."""
    mock_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    mock_tx = PaymentTransaction(
        id=uuid.uuid4(),
        order_id=sample_order.id,
        user_id=buyer_user.id,
        payment_gateway="cod",
        gateway_transaction_id="COD-12345678",
        amount_paisa=525000,
        status="completed",
        payment_metadata="Initiated via cod",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with patch.object(payment_service, "initiate_payment", new=AsyncMock(return_value=mock_tx)):
        payload = {
            "order_id": str(sample_order.id),
            "payment_gateway": "cod",
        }
        res = await client.post("/api/v1/payments/initiate", json=payload)
        assert res.status_code == 201
        data = res.json()
        assert data["payment_gateway"] == "cod"
        assert data["status"] == "completed"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_verify_payment_callback(client: AsyncClient, app, sample_order, buyer_user):
    """Test payment verification webhook updates status and marks order paid."""
    mock_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: mock_db

    mock_tx = PaymentTransaction(
        id=uuid.uuid4(),
        order_id=sample_order.id,
        user_id=buyer_user.id,
        payment_gateway="jazzcash",
        gateway_transaction_id="JC-TXN-998877",
        amount_paisa=525000,
        status="completed",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with patch.object(payment_service, "verify_and_process_payment", new=AsyncMock(return_value=mock_tx)) as mock_verify:
        payload = {
            "order_id": str(sample_order.id),
            "payment_gateway": "jazzcash",
            "gateway_transaction_id": "JC-TXN-998877",
            "status": "completed",
        }
        res = await client.post("/api/v1/payments/verify", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "completed"
        assert data["gateway_transaction_id"] == "JC-TXN-998877"
        mock_verify.assert_awaited_once()

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_initiate_payment_unauthenticated(client: AsyncClient, app):
    """Test unauthenticated user cannot initiate payment."""
    app.dependency_overrides.clear()
    payload = {
        "order_id": str(uuid.uuid4()),
        "payment_gateway": "card",
    }
    res = await client.post("/api/v1/payments/initiate", json=payload)
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_initiate_payment_invalid_gateway(client: AsyncClient, app, buyer_user):
    """Test invalid payment gateway returns 400 Bad Request."""
    mock_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    order_id = uuid.uuid4()
    with patch.object(
        payment_service,
        "initiate_payment",
        side_effect=payment_service.HTTPException(status_code=400, detail="Unsupported payment gateway"),
    ):
        payload = {
            "order_id": str(order_id),
            "payment_gateway": "bitcoin",
        }
        res = await client.post("/api/v1/payments/initiate", json=payload)
        assert res.status_code == 400
        assert "Unsupported payment gateway" in res.json()["detail"]

    app.dependency_overrides.clear()

