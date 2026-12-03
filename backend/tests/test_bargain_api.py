"""Unit and Integration Tests for Smart Bargaining Engine."""

import uuid
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.bargain import BargainOffer, BargainSession
from app.models.seller import SellerProfile
from app.models.user import Role, User
from app.services import bargain_service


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
def buyer_user(buyer_role):
    user = User(
        id=uuid.uuid4(),
        email="bargain_buyer@pakfind.pk",
        full_name="Bargain Buyer",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(buyer_role)
    return user


@pytest.fixture
def seller_user(seller_role):
    user = User(
        id=uuid.uuid4(),
        email="bargain_seller@pakfind.pk",
        full_name="Bargain Seller",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(seller_role)
    return user


@pytest.fixture
def other_user(buyer_role):
    user = User(
        id=uuid.uuid4(),
        email="intruder@pakfind.pk",
        full_name="Intruder User",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(buyer_role)
    return user


@pytest.fixture
def seller_profile(seller_user):
    return SellerProfile(
        id=uuid.uuid4(),
        user_id=seller_user.id,
        business_name="Rawalpindi Handicrafts",
        slug="rawalpindi-handicrafts",
        city="Rawalpindi",
        primary_area="Raja Bazaar",
        verification_status="verified",
    )


@pytest.fixture
def mock_db():
    session = AsyncMock()
    session.add = AsyncMock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    return session


def make_dummy_session(product_id: uuid.UUID, buyer_id: uuid.UUID, seller_id: uuid.UUID, status: str = "pending"):
    session = BargainSession(
        id=uuid.uuid4(),
        product_id=product_id,
        variant_id=None,
        buyer_id=buyer_id,
        seller_id=seller_id,
        original_price_paisa=500000,
        final_agreed_price_paisa=None,
        status=status,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        created_at=datetime.now(timezone.utc),
    )
    offer = BargainOffer(
        id=uuid.uuid4(),
        session_id=session.id,
        sender_id=buyer_id,
        offered_price_paisa=400000,
        note="Looking for a discount.",
        created_at=datetime.now(timezone.utc),
    )
    session.offers = [offer]
    return session


# ---------------------------------------------------------------------------
# Tests: Bargain Endpoints
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_buyer_create_bargain_session_success(
    client: AsyncClient, app, mock_db, buyer_user: User
):
    """POST /api/v1/bargains allows buyer to submit initial offer (HTTP 201)."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    prod_id = uuid.uuid4()
    seller_id = uuid.uuid4()
    dummy_session = make_dummy_session(prod_id, buyer_user.id, seller_id)

    with patch.object(bargain_service, "create_bargain_session", new_callable=AsyncMock) as mock_create:
        mock_create.return_value = dummy_session

        payload = {
            "product_id": str(prod_id),
            "offered_price_paisa": 400000,
            "note": "Looking for a discount.",
        }
        response = await client.post("/api/v1/bargains", json=payload)
        assert response.status_code == 201
        data = response.json()
        assert data["original_price_paisa"] == 500000
        assert data["status"] == "pending"
        assert len(data["offers"]) == 1
        assert data["offers"][0]["offered_price_paisa"] == 400000

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_seller_cannot_bargain_on_own_product(
    client: AsyncClient, app, mock_db, seller_user: User
):
    """POST /api/v1/bargains returns HTTP 400 when seller bargains on their own product."""
    from fastapi import HTTPException

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    prod_id = uuid.uuid4()

    with patch.object(bargain_service, "create_bargain_session", new_callable=AsyncMock) as mock_create:
        mock_create.side_effect = HTTPException(
            status_code=400,
            detail="Store owners cannot initiate a bargain on their own products.",
        )

        payload = {
            "product_id": str(prod_id),
            "offered_price_paisa": 1000,
        }
        response = await client.post("/api/v1/bargains", json=payload)
        assert response.status_code == 400
        assert "Store owners cannot initiate a bargain" in response.json()["detail"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_seller_accept_bargain_offer(
    client: AsyncClient, app, mock_db, seller_user: User
):
    """POST /api/v1/bargains/{id}/respond with action='accept' finalizes agreed price."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    session_id = uuid.uuid4()
    dummy_session = make_dummy_session(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), status="accepted")
    dummy_session.final_agreed_price_paisa = 400000

    with patch.object(bargain_service, "respond_to_bargain", new_callable=AsyncMock) as mock_respond:
        mock_respond.return_value = dummy_session

        payload = {"action": "accept"}
        response = await client.post(f"/api/v1/bargains/{session_id}/respond", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "accepted"
        assert data["final_agreed_price_paisa"] == 400000

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_seller_counter_offer(
    client: AsyncClient, app, mock_db, seller_user: User
):
    """POST /api/v1/bargains/{id}/respond with action='counter' records counter offer."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    session_id = uuid.uuid4()
    dummy_session = make_dummy_session(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), status="countered")
    counter_offer = BargainOffer(
        id=uuid.uuid4(),
        session_id=dummy_session.id,
        sender_id=seller_user.id,
        offered_price_paisa=450000,
        note="Best I can do is 4500.",
        created_at=datetime.now(timezone.utc),
    )
    dummy_session.offers.append(counter_offer)

    with patch.object(bargain_service, "respond_to_bargain", new_callable=AsyncMock) as mock_respond:
        mock_respond.return_value = dummy_session

        payload = {
            "action": "counter",
            "counter_price_paisa": 450000,
            "note": "Best I can do is 4500.",
        }
        response = await client.post(f"/api/v1/bargains/{session_id}/respond", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "countered"
        assert len(data["offers"]) == 2
        assert data["offers"][1]["offered_price_paisa"] == 450000

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_non_participant_cannot_respond_to_bargain(
    client: AsyncClient, app, mock_db, other_user: User
):
    """POST /api/v1/bargains/{id}/respond returns HTTP 403 for non-participants."""
    from fastapi import HTTPException

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: other_user

    session_id = uuid.uuid4()

    with patch.object(bargain_service, "respond_to_bargain", new_callable=AsyncMock) as mock_respond:
        mock_respond.side_effect = HTTPException(
            status_code=403,
            detail="You are not a participant in this bargaining session.",
        )

        payload = {"action": "accept"}
        response = await client.post(f"/api/v1/bargains/{session_id}/respond", json=payload)
        assert response.status_code == 403
        assert "not a participant" in response.json()["detail"]

    app.dependency_overrides.clear()
