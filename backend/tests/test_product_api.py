"""Unit and Integration Tests for Product Core, SKU Variants, Media & Seller Inventory Engine."""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.core.security import hash_password
from app.models.product import Product, ProductImage, ProductVariant
from app.models.seller import SellerProfile
from app.models.user import Role, User
from app.services import product_service, seller_service


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def seller_role():
    return Role(id=2, name="seller", description="Storefront Vendor")


@pytest.fixture
def buyer_role():
    return Role(id=1, name="buyer", description="Regular Shopper")


@pytest.fixture
def seller_user(seller_role):
    """User with seller role."""
    user = User(
        id=uuid.uuid4(),
        email="seller@pakfind.pk",
        hashed_password=hash_password("Password123!"),
        full_name="Seller Owner",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(seller_role)
    return user


@pytest.fixture
def another_seller_user(seller_role):
    """Another seller user for boundary testing."""
    user = User(
        id=uuid.uuid4(),
        email="another_seller@pakfind.pk",
        hashed_password=hash_password("Password123!"),
        full_name="Other Seller",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(seller_role)
    return user


@pytest.fixture
def buyer_user(buyer_role):
    """User without seller profile."""
    user = User(
        id=uuid.uuid4(),
        email="buyer@pakfind.pk",
        hashed_password=hash_password("Password123!"),
        full_name="Buyer Customer",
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
        business_name="Karachi Tech Hub",
        slug="karachi-tech-hub",
        city="Karachi",
        primary_area="Saddar",
        verification_status="verified",
    )


@pytest.fixture
def mock_db():
    session = AsyncMock()
    session.add = MagicMock()
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.refresh = AsyncMock()
    session.delete = AsyncMock()
    return session


def make_dummy_product(seller_id: uuid.UUID, slug: str = "lahore-kurta-blue", is_published: bool = True):
    product = Product(
        id=uuid.uuid4(),
        seller_id=seller_id,
        category_id=uuid.uuid4(),
        brand_id=uuid.uuid4(),
        title="Lahore Kurta Blue",
        slug=slug,
        description="Premium cotton embroidered kurta.",
        base_price_paisa=250000,  # PKR 2,500.00
        has_variants=True,
        is_published=is_published,
        is_active=True,
    )
    variant = ProductVariant(
        id=uuid.uuid4(),
        product_id=product.id,
        sku="LHR-KRT-BLU-M",
        title="Size: M, Color: Blue",
        price_paisa=250000,
        stock_quantity=15,
        is_active=True,
    )
    image = ProductImage(
        id=uuid.uuid4(),
        product_id=product.id,
        image_url="https://images.pakfind.pk/products/kurta-blue.jpg",
        alt_text="Front view of blue embroidered kurta",
        display_order=0,
        is_primary=True,
    )
    product.variants = [variant]
    product.images = [image]
    return product


# ---------------------------------------------------------------------------
# Integration Tests: Product CRUD Endpoints
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_seller_create_product_success(
    client: AsyncClient, app, mock_db, seller_user: User, seller_profile: SellerProfile
):
    """POST /api/v1/products allows verified seller to create product with variants and images (HTTP 201)."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    expected_product = make_dummy_product(seller_profile.id)

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller, \
         patch.object(product_service, "create_product", new_callable=AsyncMock) as mock_create_prod:

        mock_get_seller.return_value = seller_profile
        mock_create_prod.return_value = expected_product

        payload = {
            "category_id": str(expected_product.category_id),
            "brand_id": str(expected_product.brand_id),
            "title": "Lahore Kurta Blue",
            "description": "Premium cotton embroidered kurta.",
            "base_price_paisa": 250000,
            "is_published": True,
            "variants": [
                {
                    "sku": "LHR-KRT-BLU-M",
                    "title": "Size: M, Color: Blue",
                    "price_paisa": 250000,
                    "stock_quantity": 15,
                    "is_active": True,
                }
            ],
            "images": [
                {
                    "image_url": "https://images.pakfind.pk/products/kurta-blue.jpg",
                    "alt_text": "Front view of blue embroidered kurta",
                    "display_order": 0,
                    "is_primary": True,
                }
            ],
        }

        response = await client.post("/api/v1/products", json=payload)
        assert response.status_code == 201
        data = response.json()
        assert data["title"] == "Lahore Kurta Blue"
        assert data["base_price_paisa"] == 250000
        assert len(data["variants"]) == 1
        assert data["variants"][0]["sku"] == "LHR-KRT-BLU-M"
        assert len(data["images"]) == 1
        assert data["images"][0]["is_primary"] is True

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_non_seller_cannot_create_product(
    client: AsyncClient, app, mock_db, buyer_user: User
):
    """POST /api/v1/products returns HTTP 403 when user is not an onboarded seller."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller:
        mock_get_seller.return_value = None

        payload = {
            "category_id": str(uuid.uuid4()),
            "title": "Unauthorized Product",
            "description": "Attempt by buyer.",
            "base_price_paisa": 100000,
        }
        response = await client.post("/api/v1/products", json=payload)
        assert response.status_code == 403
        assert "must have an onboarded seller storefront" in response.json()["detail"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_unauthenticated_cannot_create_product(client: AsyncClient):
    """POST /api/v1/products returns HTTP 401 for unauthenticated calls."""
    payload = {
        "category_id": str(uuid.uuid4()),
        "title": "Unauthenticated Product",
        "description": "No auth token.",
        "base_price_paisa": 100000,
    }
    response = await client.post("/api/v1/products", json=payload)
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_seller_list_owned_products(
    client: AsyncClient, app, mock_db, seller_user: User, seller_profile: SellerProfile
):
    """GET /api/v1/products/me returns inventory products owned by authenticated seller."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    expected_product = make_dummy_product(seller_profile.id)

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller, \
         patch.object(product_service, "list_seller_products", new_callable=AsyncMock) as mock_list_prods:

        mock_get_seller.return_value = seller_profile
        mock_list_prods.return_value = [expected_product]

        response = await client.get("/api/v1/products/me")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["id"] == str(expected_product.id)
        assert data[0]["title"] == "Lahore Kurta Blue"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_seller_update_product_success(
    client: AsyncClient, app, mock_db, seller_user: User, seller_profile: SellerProfile
):
    """PATCH /api/v1/products/{id} allows owner seller to update product details."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    product = make_dummy_product(seller_profile.id)
    product.base_price_paisa = 280000  # Updated price
    product.title = "Lahore Kurta Blue - Sale"

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller, \
         patch.object(product_service, "update_seller_product", new_callable=AsyncMock) as mock_update_prod:

        mock_get_seller.return_value = seller_profile
        mock_update_prod.return_value = product

        payload = {
            "title": "Lahore Kurta Blue - Sale",
            "base_price_paisa": 280000,
        }
        response = await client.patch(f"/api/v1/products/{product.id}", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["title"] == "Lahore Kurta Blue - Sale"
        assert data["base_price_paisa"] == 280000

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_seller_cannot_update_another_sellers_product(
    client: AsyncClient, app, mock_db, seller_user: User, seller_profile: SellerProfile
):
    """PATCH /api/v1/products/{id} returns HTTP 403 when updating another seller's product."""
    from fastapi import HTTPException

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    target_prod_id = uuid.uuid4()

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller, \
         patch.object(product_service, "update_seller_product", new_callable=AsyncMock) as mock_update_prod:

        mock_get_seller.return_value = seller_profile
        mock_update_prod.side_effect = HTTPException(
            status_code=403,
            detail="You do not have permission to modify this product.",
        )

        payload = {"base_price_paisa": 99999}
        response = await client.patch(f"/api/v1/products/{target_prod_id}", json=payload)
        assert response.status_code == 403
        assert "You do not have permission to modify this product." in response.json()["detail"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_get_public_product_by_slug_success(client: AsyncClient, app, mock_db):
    """GET /api/v1/products/public/{slug} is public and returns published product."""
    app.dependency_overrides[get_db] = lambda: mock_db

    seller_id = uuid.uuid4()
    product = make_dummy_product(seller_id, slug="lahore-kurta-blue", is_published=True)

    with patch.object(product_service, "get_public_product_by_slug", new_callable=AsyncMock) as mock_get_slug:
        mock_get_slug.return_value = product

        response = await client.get("/api/v1/products/public/lahore-kurta-blue")
        assert response.status_code == 200
        data = response.json()
        assert data["slug"] == "lahore-kurta-blue"
        assert data["is_published"] is True
        assert len(data["variants"]) == 1

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_get_public_product_unpublished_returns_404(client: AsyncClient, app, mock_db):
    """GET /api/v1/products/public/{slug} returns HTTP 404 when product is unpublished or draft."""
    app.dependency_overrides[get_db] = lambda: mock_db

    with patch.object(product_service, "get_public_product_by_slug", new_callable=AsyncMock) as mock_get_slug:
        mock_get_slug.return_value = None

        response = await client.get("/api/v1/products/public/draft-unpublished-item")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_seller_delete_product_success(
    client: AsyncClient, app, mock_db, seller_user: User, seller_profile: SellerProfile
):
    """DELETE /api/v1/products/{id} allows owner seller to delete product (HTTP 204)."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    product_id = uuid.uuid4()

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller, \
         patch.object(product_service, "delete_seller_product", new_callable=AsyncMock) as mock_delete_prod:

        mock_get_seller.return_value = seller_profile
        mock_delete_prod.return_value = None

        response = await client.delete(f"/api/v1/products/{product_id}")
        assert response.status_code == 204
        mock_delete_prod.assert_called_once_with(mock_db, seller_profile, product_id)

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_get_my_product_success(
    client: AsyncClient, app, mock_db, seller_user: User, seller_profile: SellerProfile
):
    """GET /api/v1/products/me/{id} returns product for the owning seller."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    product = make_dummy_product(seller_profile.id, slug="my-owned-product")

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller, \
         patch.object(product_service, "get_product_by_id", new_callable=AsyncMock) as mock_get_prod:

        mock_get_seller.return_value = seller_profile
        mock_get_prod.return_value = product

        response = await client.get(f"/api/v1/products/me/{product.id}")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(product.id)
        assert data["slug"] == "my-owned-product"
        assert len(data["variants"]) == 1

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_get_my_product_other_seller_returns_404(
    client: AsyncClient, app, mock_db, seller_user: User, seller_profile: SellerProfile
):
    """GET /api/v1/products/me/{id} returns 404 when product belongs to another seller."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    other_seller_id = uuid.uuid4()
    other_product = make_dummy_product(other_seller_id, slug="other-seller-product")

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller, \
         patch.object(product_service, "get_product_by_id", new_callable=AsyncMock) as mock_get_prod:

        mock_get_seller.return_value = seller_profile
        mock_get_prod.return_value = other_product

        response = await client.get(f"/api/v1/products/me/{other_product.id}")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_get_my_product_not_seller_returns_403(
    client: AsyncClient, app, mock_db, buyer_user: User
):
    """GET /api/v1/products/me/{id} returns 403 when user has no seller profile."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    product_id = uuid.uuid4()

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller:
        mock_get_seller.return_value = None

        response = await client.get(f"/api/v1/products/me/{product_id}")
        assert response.status_code == 403
        assert "seller storefront" in response.json()["detail"].lower()

    app.dependency_overrides.clear()
