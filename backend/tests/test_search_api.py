"""Unit and Integration Tests for Search, Multi-Facet Filtering, City Discovery, and Embeddings."""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.search import ProductEmbedding
from app.models.user import Role, User
from app.schemas.search import PaginatedSearchResponse, ProductSearchSummary
from app.services import search_service


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def admin_role():
    return Role(id=3, name="admin", description="Platform Administrator")


@pytest.fixture
def admin_user(admin_role):
    user = User(
        id=uuid.uuid4(),
        email="admin@pakfind.pk",
        full_name="Platform Admin",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(admin_role)
    return user


@pytest.fixture
def mock_db():
    session = AsyncMock()
    session.add = AsyncMock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    return session


def make_dummy_search_response():
    summary = ProductSearchSummary(
        id=uuid.uuid4(),
        title="Peshawari Chappal Traditional",
        slug="peshawari-chappal-traditional",
        base_price_paisa=350000,
        seller_name="Khyber Leatherworks",
        seller_city="Peshawar",
        seller_area="Qissa Khwani",
        seller_verification_status="verified",
        category_name="Shoes & Footwear",
        brand_name=None,
        primary_image_url="https://images.pakfind.pk/chappal.jpg",
        created_at=datetime.now(timezone.utc),
    )
    return PaginatedSearchResponse(
        items=[summary],
        total=1,
        page=1,
        page_size=20,
        total_pages=1,
        available_cities=["Peshawar", "Lahore", "Karachi"],
        available_brands=["Khaadi", "Sapphire"],
    )


# ---------------------------------------------------------------------------
# Tests: Search Endpoints
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_products_by_keyword(client: AsyncClient, app, mock_db):
    """GET /api/v1/search/products with query keyword returns matching products."""
    app.dependency_overrides[get_db] = lambda: mock_db

    expected_resp = make_dummy_search_response()

    with patch.object(search_service, "search_products", new_callable=AsyncMock) as mock_search:
        mock_search.return_value = expected_resp

        response = await client.get("/api/v1/search/products?query=chappal")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 1
        assert len(data["items"]) == 1
        assert data["items"][0]["title"] == "Peshawari Chappal Traditional"
        assert "Peshawar" in data["available_cities"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_search_products_by_city_filter(client: AsyncClient, app, mock_db):
    """GET /api/v1/search/products?city=Peshawar filters by city."""
    app.dependency_overrides[get_db] = lambda: mock_db

    expected_resp = make_dummy_search_response()

    with patch.object(search_service, "search_products", new_callable=AsyncMock) as mock_search:
        mock_search.return_value = expected_resp

        response = await client.get("/api/v1/search/products?city=Peshawar")
        assert response.status_code == 200
        data = response.json()
        assert data["items"][0]["seller_city"] == "Peshawar"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_search_products_by_price_range(client: AsyncClient, app, mock_db):
    """GET /api/v1/search/products with price bounds filters correctly."""
    app.dependency_overrides[get_db] = lambda: mock_db

    expected_resp = make_dummy_search_response()

    with patch.object(search_service, "search_products", new_callable=AsyncMock) as mock_search:
        mock_search.return_value = expected_resp

        response = await client.get("/api/v1/search/products?min_price_paisa=100000&max_price_paisa=500000")
        assert response.status_code == 200
        data = response.json()
        assert data["items"][0]["base_price_paisa"] == 350000

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_get_active_seller_cities(client: AsyncClient, app, mock_db):
    """GET /api/v1/search/cities returns list of active cities."""
    app.dependency_overrides[get_db] = lambda: mock_db

    with patch.object(search_service, "get_active_seller_cities", new_callable=AsyncMock) as mock_cities:
        mock_cities.return_value = ["Islamabad", "Karachi", "Lahore", "Peshawar", "Rawalpindi"]

        response = await client.get("/api/v1/search/cities")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 5
        assert "Lahore" in data
        assert "Karachi" in data

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_sync_product_embedding(client: AsyncClient, app, mock_db, admin_user: User):
    """POST /api/v1/search/sync-embeddings allows admin to sync product embeddings."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    prod_id = uuid.uuid4()
    emb = ProductEmbedding(
        id=uuid.uuid4(),
        product_id=prod_id,
        embedding_text="Title: Peshawar Chappal. Location: Peshawar.",
    )

    with patch.object(search_service, "sync_product_embedding", new_callable=AsyncMock) as mock_sync:
        mock_sync.return_value = emb

        response = await client.post(f"/api/v1/search/sync-embeddings?product_id={prod_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"
        assert data["product_id"] == str(prod_id)

    app.dependency_overrides.clear()
