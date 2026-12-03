"""Unit and Integration Tests for Category Tree and Brand Catalog Engine."""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.core.security import hash_password
from app.db.seed import DEFAULT_BRANDS, DEFAULT_CATEGORIES, seed_brands, seed_categories
from app.models.catalog import Brand, Category
from app.models.user import Role, User
from app.services import catalog_service
from app.services.catalog_service import _normalise_domain, _slugify


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def admin_role():
    return Role(id=3, name="admin", description="Platform Admin")


@pytest.fixture
def buyer_role():
    return Role(id=1, name="buyer", description="Shopper")


@pytest.fixture
def admin_user(admin_role):
    """Active platform admin entity."""
    user = User(
        id=uuid.uuid4(),
        email="admin@pakfind.pk",
        hashed_password=hash_password("AdminPass123!"),
        full_name="Super Admin",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(admin_role)
    return user


@pytest.fixture
def buyer_user(buyer_role):
    """Active buyer user entity."""
    user = User(
        id=uuid.uuid4(),
        email="buyer@pakfind.pk",
        hashed_password=hash_password("Password123!"),
        full_name="Regular Buyer",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(buyer_role)
    return user


@pytest.fixture
def mock_db():
    """AsyncMock database session."""
    session = AsyncMock()
    session.add = MagicMock()
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.refresh = AsyncMock()
    return session


# ---------------------------------------------------------------------------
# Unit Tests: Helper Functions
# ---------------------------------------------------------------------------


def test_slugify_helper():
    assert _slugify("Fashion & Clothing") == "fashion-clothing"
    assert _slugify("Shoes & Footwear") == "shoes-footwear"
    assert _slugify("  Electronics --- Gadgets!  ") == "electronics-gadgets"
    assert _slugify("Special #$% Characters") == "special-characters"


def test_normalise_domain_helper():
    assert _normalise_domain("https://www.khaadi.com") == "khaadi.com"
    assert _normalise_domain("http://sapphire.pk/") == "sapphire.pk"
    assert _normalise_domain("www.ethnic.com.pk") == "ethnic.com.pk"
    assert _normalise_domain("nishatlinen.com") == "nishatlinen.com"
    assert _normalise_domain(None) is None
    assert _normalise_domain("") is None


# ---------------------------------------------------------------------------
# Integration Tests: Categories API
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_category_tree_public(client: AsyncClient, app, mock_db):
    """GET /api/v1/categories is public and returns active category tree."""
    app.dependency_overrides[get_db] = lambda: mock_db

    parent_cat = Category(
        id=uuid.uuid4(),
        name="Fashion & Clothing",
        slug="fashion-clothing",
        description="Apparel and garments",
        is_active=True,
        parent_id=None,
    )
    child_cat = Category(
        id=uuid.uuid4(),
        name="Women's Eastern",
        slug="womens-eastern",
        description="Eastern wear",
        is_active=True,
        parent_id=parent_cat.id,
    )
    parent_cat.children = [child_cat]

    with patch.object(catalog_service, "get_category_tree", new_callable=AsyncMock) as mock_get_tree:
        mock_get_tree.return_value = [parent_cat]

        response = await client.get("/api/v1/categories")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["name"] == "Fashion & Clothing"
        assert data[0]["slug"] == "fashion-clothing"
        assert len(data[0]["children"]) == 1
        assert data[0]["children"][0]["name"] == "Women's Eastern"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_create_top_level_category(client: AsyncClient, app, mock_db, admin_user: User):
    """POST /api/v1/categories as admin creates category (HTTP 201)."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    created_cat = Category(
        id=uuid.uuid4(),
        name="Electronics & Gadgets",
        slug="electronics-gadgets",
        description="Consumer electronics",
        is_active=True,
        parent_id=None,
    )
    created_cat.children = []

    with patch.object(catalog_service, "create_category", new_callable=AsyncMock) as mock_create:
        mock_create.return_value = created_cat

        payload = {
            "name": "Electronics & Gadgets",
            "description": "Consumer electronics",
            "is_active": True,
        }
        response = await client.post("/api/v1/categories", json=payload)
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Electronics & Gadgets"
        assert data["slug"] == "electronics-gadgets"
        assert data["parent_id"] is None

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_create_child_category(client: AsyncClient, app, mock_db, admin_user: User):
    """POST /api/v1/categories as admin with parent_id creates child category (HTTP 201)."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    parent_id = uuid.uuid4()
    child_cat = Category(
        id=uuid.uuid4(),
        name="Smartphones",
        slug="smartphones",
        description="Mobile devices",
        is_active=True,
        parent_id=parent_id,
    )
    child_cat.children = []

    with patch.object(catalog_service, "create_category", new_callable=AsyncMock) as mock_create:
        mock_create.return_value = child_cat

        payload = {
            "name": "Smartphones",
            "parent_id": str(parent_id),
            "description": "Mobile devices",
            "is_active": True,
        }
        response = await client.post("/api/v1/categories", json=payload)
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Smartphones"
        assert data["parent_id"] == str(parent_id)

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_non_admin_cannot_create_category(client: AsyncClient, app, mock_db, buyer_user: User):
    """POST /api/v1/categories returns HTTP 403 for non-admin user."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    payload = {"name": "Unpermitted Category"}
    response = await client.post("/api/v1/categories", json=payload)
    assert response.status_code == 403

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_update_category(client: AsyncClient, app, mock_db, admin_user: User):
    """PATCH /api/v1/categories/{id} as admin updates category (HTTP 200)."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    cat_id = uuid.uuid4()
    updated_cat = Category(
        id=cat_id,
        name="Updated Fashion",
        slug="updated-fashion",
        description="New description",
        is_active=True,
        parent_id=None,
    )
    updated_cat.children = []

    with patch.object(catalog_service, "update_category", new_callable=AsyncMock) as mock_update:
        mock_update.return_value = updated_cat

        payload = {"name": "Updated Fashion", "description": "New description"}
        response = await client.patch(f"/api/v1/categories/{cat_id}", json=payload)
        assert response.status_code == 200
        assert response.json()["name"] == "Updated Fashion"

    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Integration Tests: Brands API
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_active_brands_public(client: AsyncClient, app, mock_db):
    """GET /api/v1/brands is public and returns list of active brands."""
    app.dependency_overrides[get_db] = lambda: mock_db

    brand = Brand(
        id=uuid.uuid4(),
        name="Khaadi",
        slug="khaadi",
        official_domain="khaadi.com",
        logo_url="https://images.pakfind.pk/brands/khaadi.png",
        is_verified=True,
        is_active=True,
    )

    with patch.object(catalog_service, "get_active_brands", new_callable=AsyncMock) as mock_get_brands:
        mock_get_brands.return_value = [brand]

        response = await client.get("/api/v1/brands")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["name"] == "Khaadi"
        assert data[0]["slug"] == "khaadi"
        assert data[0]["is_verified"] is True

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_create_brand_with_domain_normalization(
    client: AsyncClient, app, mock_db, admin_user: User
):
    """POST /api/v1/brands as admin creates brand and strips protocol/www."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    created_brand = Brand(
        id=uuid.uuid4(),
        name="Sapphire",
        slug="sapphire",
        official_domain="sapphire.pk",
        logo_url=None,
        is_verified=False,
        is_active=True,
    )

    with patch.object(catalog_service, "create_brand", new_callable=AsyncMock) as mock_create:
        mock_create.return_value = created_brand

        payload = {
            "name": "Sapphire",
            "official_domain": "https://www.sapphire.pk",
            "is_verified": False,
        }
        response = await client.post("/api/v1/brands", json=payload)
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Sapphire"
        assert data["official_domain"] == "sapphire.pk"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_non_admin_cannot_create_brand(client: AsyncClient, app, mock_db, buyer_user: User):
    """POST /api/v1/brands returns HTTP 403 for non-admin user."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    payload = {"name": "Unpermitted Brand"}
    response = await client.post("/api/v1/brands", json=payload)
    assert response.status_code == 403

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_verify_brand(client: AsyncClient, app, mock_db, admin_user: User):
    """PATCH /api/v1/brands/{id} as admin updates brand verification status (HTTP 200)."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    brand_id = uuid.uuid4()
    verified_brand = Brand(
        id=brand_id,
        name="Gul Ahmed",
        slug="gul-ahmed",
        official_domain="gulahmedshop.com",
        logo_url=None,
        is_verified=True,
        is_active=True,
    )

    with patch.object(catalog_service, "update_brand", new_callable=AsyncMock) as mock_update:
        mock_update.return_value = verified_brand

        payload = {"is_verified": True}
        response = await client.patch(f"/api/v1/brands/{brand_id}", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["is_verified"] is True

    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Seeding Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_seed_categories_idempotent():
    """Verify seed_categories creates default categories and handles existing ones idempotently."""
    mock_session = AsyncMock()
    mock_session.new = set()
    mock_session.add = MagicMock(side_effect=lambda obj: mock_session.new.add(obj))
    mock_session.commit = AsyncMock()
    mock_session.refresh = AsyncMock()

    # First pass: no existing categories
    empty_result = MagicMock()
    empty_result.scalar_one_or_none.return_value = None
    mock_session.execute.return_value = empty_result

    cats = await seed_categories(mock_session)
    assert len(cats) == len(DEFAULT_CATEGORIES)
    assert mock_session.add.call_count == len(DEFAULT_CATEGORIES)

    # Second pass: categories already exist
    mock_session.new.clear()
    existing_result = MagicMock()
    existing_result.scalar_one_or_none.return_value = cats[0]
    mock_session.execute.return_value = existing_result

    cats_reseed = await seed_categories(mock_session)
    assert len(cats_reseed) == len(DEFAULT_CATEGORIES)


@pytest.mark.asyncio
async def test_seed_brands_idempotent():
    """Verify seed_brands creates default Pakistani brands idempotently."""
    mock_session = AsyncMock()
    mock_session.new = set()
    mock_session.add = MagicMock(side_effect=lambda obj: mock_session.new.add(obj))
    mock_session.commit = AsyncMock()
    mock_session.refresh = AsyncMock()

    # First pass: no existing brands
    empty_result = MagicMock()
    empty_result.scalar_one_or_none.return_value = None
    mock_session.execute.return_value = empty_result

    brands = await seed_brands(mock_session)
    assert len(brands) == len(DEFAULT_BRANDS)
    assert mock_session.add.call_count == len(DEFAULT_BRANDS)

    # Second pass: brands already exist
    mock_session.new.clear()
    existing_result = MagicMock()
    existing_result.scalar_one_or_none.return_value = brands[0]
    mock_session.execute.return_value = existing_result

    brands_reseed = await seed_brands(mock_session)
    assert len(brands_reseed) == len(DEFAULT_BRANDS)
