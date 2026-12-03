"""Unit and Integration Tests for Shopping Cart and Multi-Vendor Orders."""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.order import CartItem, Order, OrderItem
from app.models.seller import SellerProfile
from app.models.user import Role, User
from app.schemas.order import CartItemResponse, CartResponse
from app.services import cart_service, order_service, seller_service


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
        email="shopper@pakfind.pk",
        full_name="Shopper Buyer",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(buyer_role)
    return user


@pytest.fixture
def seller_user(seller_role):
    user = User(
        id=uuid.uuid4(),
        email="vendor_orders@pakfind.pk",
        full_name="Vendor Orders",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(seller_role)
    return user


@pytest.fixture
def seller_profile(seller_user):
    return SellerProfile(
        id=uuid.uuid4(),
        user_id=seller_user.id,
        business_name="Lahore Crockery Mart",
        slug="lahore-crockery-mart",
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


def make_dummy_cart_response(user_id: uuid.UUID):
    item = CartItemResponse(
        id=uuid.uuid4(),
        user_id=user_id,
        product_id=uuid.uuid4(),
        variant_id=None,
        bargain_session_id=None,
        quantity=2,
        product_title="Clay Tea Cup Set",
        variant_title=None,
        seller_id=uuid.uuid4(),
        seller_name="Lahore Crockery Mart",
        unit_price_paisa=120000,
        total_price_paisa=240000,
        image_url="https://images.pakfind.pk/cup.jpg",
        created_at=datetime.now(timezone.utc),
    )
    return CartResponse(
        items=[item],
        total_items=2,
        total_amount_paisa=240000,
    )


def make_dummy_order(buyer_id: uuid.UUID, seller_id: uuid.UUID):
    order = Order(
        id=uuid.uuid4(),
        order_number="PAK-20261108-ABC123",
        buyer_id=buyer_id,
        seller_id=seller_id,
        status="pending_payment",
        subtotal_paisa=240000,
        delivery_fee_paisa=20000,
        total_amount_paisa=260000,
        shipping_city="Lahore",
        shipping_area="Gulberg",
        shipping_address="12-B Main Boulevard",
        contact_phone="+923001234567",
        created_at=datetime.now(timezone.utc),
    )
    item = OrderItem(
        id=uuid.uuid4(),
        order_id=order.id,
        product_id=uuid.uuid4(),
        variant_id=None,
        unit_price_paisa=120000,
        quantity=2,
        total_price_paisa=240000,
        created_at=datetime.now(timezone.utc),
    )
    order.items = [item]
    return order


# ---------------------------------------------------------------------------
# Tests: Cart & Order Endpoints
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_view_empty_or_populated_cart(
    client: AsyncClient, app, mock_db, buyer_user: User
):
    """GET /api/v1/cart returns user's cart items and computed totals."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    dummy_cart = make_dummy_cart_response(buyer_user.id)

    with patch.object(cart_service, "get_user_cart", new_callable=AsyncMock) as mock_get_cart:
        mock_get_cart.return_value = dummy_cart

        response = await client.get("/api/v1/cart")
        assert response.status_code == 200
        data = response.json()
        assert data["total_items"] == 2
        assert data["total_amount_paisa"] == 240000
        assert len(data["items"]) == 1
        assert data["items"][0]["product_title"] == "Clay Tea Cup Set"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_add_item_to_cart_success(
    client: AsyncClient, app, mock_db, buyer_user: User
):
    """POST /api/v1/cart adds line item to cart (HTTP 201)."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    dummy_item = CartItem(
        id=uuid.uuid4(),
        user_id=buyer_user.id,
        product_id=uuid.uuid4(),
        quantity=2,
    )

    with patch.object(cart_service, "add_item_to_cart", new_callable=AsyncMock) as mock_add:
        mock_add.return_value = dummy_item

        payload = {
            "product_id": str(dummy_item.product_id),
            "quantity": 2,
        }
        response = await client.post("/api/v1/cart", json=payload)
        assert response.status_code == 201
        data = response.json()
        assert data["status"] == "success"
        assert data["quantity"] == 2

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_checkout_cart_creates_orders(
    client: AsyncClient, app, mock_db, buyer_user: User, seller_profile: SellerProfile
):
    """POST /api/v1/orders/checkout converts cart into vendor orders (HTTP 201)."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    dummy_order = make_dummy_order(buyer_user.id, seller_profile.id)

    with patch.object(order_service, "checkout_cart", new_callable=AsyncMock) as mock_checkout:
        mock_checkout.return_value = [dummy_order]

        payload = {
            "shipping_city": "Lahore",
            "shipping_area": "Gulberg",
            "shipping_address": "12-B Main Boulevard",
            "contact_phone": "+923001234567",
        }
        response = await client.post("/api/v1/orders/checkout", json=payload)
        assert response.status_code == 201
        data = response.json()
        assert len(data) == 1
        assert data[0]["order_number"] == "PAK-20261108-ABC123"
        assert data[0]["total_amount_paisa"] == 260000
        assert data[0]["delivery_fee_paisa"] == 20000

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_seller_list_store_orders(
    client: AsyncClient, app, mock_db, seller_user: User, seller_profile: SellerProfile
):
    """GET /api/v1/orders/seller retrieves orders placed for seller storefront."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    dummy_order = make_dummy_order(uuid.uuid4(), seller_profile.id)

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller, \
         patch.object(order_service, "list_seller_orders", new_callable=AsyncMock) as mock_list_orders:

        mock_get_seller.return_value = seller_profile
        mock_list_orders.return_value = [dummy_order]

        response = await client.get("/api/v1/orders/seller")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["seller_id"] == str(seller_profile.id)

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_update_order_status(
    client: AsyncClient, app, mock_db, seller_user: User, seller_profile: SellerProfile
):
    """PATCH /api/v1/orders/{id}/status updates order progression."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    dummy_order = make_dummy_order(uuid.uuid4(), seller_profile.id)
    dummy_order.status = "shipped"

    with patch.object(order_service, "update_order_status", new_callable=AsyncMock) as mock_update_status:
        mock_update_status.return_value = dummy_order

        payload = {"status": "shipped"}
        response = await client.patch(f"/api/v1/orders/{dummy_order.id}/status", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "shipped"

    app.dependency_overrides.clear()
