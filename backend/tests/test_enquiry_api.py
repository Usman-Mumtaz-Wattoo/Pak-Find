"""Unit and Integration Tests for Buyer Product Enquiries and Message Threads."""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.enquiry import EnquiryMessage, ProductEnquiry
from app.models.seller import SellerProfile
from app.models.user import Role, User
from app.services import enquiry_service, seller_service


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
        email="buyer_customer@pakfind.pk",
        full_name="Buyer Customer",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(buyer_role)
    return user


@pytest.fixture
def seller_user(seller_role):
    user = User(
        id=uuid.uuid4(),
        email="seller_vendor@pakfind.pk",
        full_name="Vendor Seller",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(seller_role)
    return user


@pytest.fixture
def other_user(buyer_role):
    user = User(
        id=uuid.uuid4(),
        email="other_intruder@pakfind.pk",
        full_name="Other Intruder",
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
        business_name="Lahore Spices & Herbs",
        slug="lahore-spices-herbs",
        city="Lahore",
        primary_area="Anarkali",
        verification_status="verified",
    )


@pytest.fixture
def mock_db():
    session = AsyncMock()
    session.add = AsyncMock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    return session


def make_dummy_enquiry(product_id: uuid.UUID, buyer_id: uuid.UUID, seller_id: uuid.UUID):
    enquiry = ProductEnquiry(
        id=uuid.uuid4(),
        product_id=product_id,
        buyer_id=buyer_id,
        seller_id=seller_id,
        subject="Is this item available in bulk?",
        status="open",
        created_at=datetime.now(timezone.utc),
    )
    msg = EnquiryMessage(
        id=uuid.uuid4(),
        enquiry_id=enquiry.id,
        sender_id=buyer_id,
        message_body="Can you provide 50 units for next week delivery?",
        is_read=False,
        created_at=datetime.now(timezone.utc),
    )
    enquiry.messages = [msg]
    return enquiry


# ---------------------------------------------------------------------------
# Tests: Enquiry Endpoints
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_buyer_create_enquiry_success(
    client: AsyncClient, app, mock_db, buyer_user: User
):
    """POST /api/v1/enquiries allows buyer to submit product enquiry (HTTP 201)."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    prod_id = uuid.uuid4()
    seller_id = uuid.uuid4()
    expected_enquiry = make_dummy_enquiry(prod_id, buyer_user.id, seller_id)

    with patch.object(enquiry_service, "create_enquiry", new_callable=AsyncMock) as mock_create:
        mock_create.return_value = expected_enquiry

        payload = {
            "product_id": str(prod_id),
            "subject": "Is this item available in bulk?",
            "initial_message": "Can you provide 50 units for next week delivery?",
        }
        response = await client.post("/api/v1/enquiries", json=payload)
        assert response.status_code == 201
        data = response.json()
        assert data["subject"] == "Is this item available in bulk?"
        assert data["status"] == "open"
        assert len(data["messages"]) == 1
        assert data["messages"][0]["message_body"] == "Can you provide 50 units for next week delivery?"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_seller_cannot_enquire_on_own_product(
    client: AsyncClient, app, mock_db, seller_user: User
):
    """POST /api/v1/enquiries returns HTTP 400 when seller enquires on their own product."""
    from fastapi import HTTPException

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    prod_id = uuid.uuid4()

    with patch.object(enquiry_service, "create_enquiry", new_callable=AsyncMock) as mock_create:
        mock_create.side_effect = HTTPException(
            status_code=400,
            detail="You cannot submit an enquiry for your own product.",
        )

        payload = {
            "product_id": str(prod_id),
            "subject": "Enquiry on self",
            "initial_message": "Testing self enquiry.",
        }
        response = await client.post("/api/v1/enquiries", json=payload)
        assert response.status_code == 400
        assert "cannot submit an enquiry for your own product" in response.json()["detail"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_list_buyer_enquiries(
    client: AsyncClient, app, mock_db, buyer_user: User
):
    """GET /api/v1/enquiries/buyer returns buyer's submitted enquiries."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    enquiry = make_dummy_enquiry(uuid.uuid4(), buyer_user.id, uuid.uuid4())

    with patch.object(enquiry_service, "list_buyer_enquiries", new_callable=AsyncMock) as mock_list:
        mock_list.return_value = [enquiry]

        response = await client.get("/api/v1/enquiries/buyer")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["id"] == str(enquiry.id)

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_list_seller_enquiries(
    client: AsyncClient, app, mock_db, seller_user: User, seller_profile: SellerProfile
):
    """GET /api/v1/enquiries/seller returns seller's incoming enquiries."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    enquiry = make_dummy_enquiry(uuid.uuid4(), uuid.uuid4(), seller_profile.id)

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller, \
         patch.object(enquiry_service, "list_seller_enquiries", new_callable=AsyncMock) as mock_list:

        mock_get_seller.return_value = seller_profile
        mock_list.return_value = [enquiry]

        response = await client.get("/api/v1/enquiries/seller")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["seller_id"] == str(seller_profile.id)

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_seller_reply_to_enquiry_success(
    client: AsyncClient, app, mock_db, seller_user: User
):
    """POST /api/v1/enquiries/{id}/reply appends seller reply to thread (HTTP 201)."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    enquiry_id = uuid.uuid4()
    reply_msg = EnquiryMessage(
        id=uuid.uuid4(),
        enquiry_id=enquiry_id,
        sender_id=seller_user.id,
        message_body="Yes, we have 50 units ready to ship from our Lahore warehouse.",
        is_read=False,
        created_at=datetime.now(timezone.utc),
    )

    with patch.object(enquiry_service, "reply_to_enquiry", new_callable=AsyncMock) as mock_reply:
        mock_reply.return_value = reply_msg

        payload = {"message_body": "Yes, we have 50 units ready to ship from our Lahore warehouse."}
        response = await client.post(f"/api/v1/enquiries/{enquiry_id}/reply", json=payload)
        assert response.status_code == 201
        data = response.json()
        assert data["message_body"] == "Yes, we have 50 units ready to ship from our Lahore warehouse."
        assert data["sender_id"] == str(seller_user.id)

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_non_participant_cannot_reply_to_enquiry(
    client: AsyncClient, app, mock_db, other_user: User
):
    """POST /api/v1/enquiries/{id}/reply returns HTTP 403 for user not involved in thread."""
    from fastapi import HTTPException

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: other_user

    enquiry_id = uuid.uuid4()

    with patch.object(enquiry_service, "reply_to_enquiry", new_callable=AsyncMock) as mock_reply:
        mock_reply.side_effect = HTTPException(
            status_code=403,
            detail="You do not have permission to participate in this enquiry thread.",
        )

        payload = {"message_body": "Unauthorized message attempt."}
        response = await client.post(f"/api/v1/enquiries/{enquiry_id}/reply", json=payload)
        assert response.status_code == 403
        assert "permission to participate" in response.json()["detail"]

    app.dependency_overrides.clear()
