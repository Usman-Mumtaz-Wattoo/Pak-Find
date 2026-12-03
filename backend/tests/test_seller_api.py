"""Test suite for Seller Storefront API endpoints and owner-only access control."""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.core.security import hash_password
from app.models.seller import SellerDeliveryZone, SellerProfile
from app.models.user import Role, User
from app.services import seller_service


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def buyer_role():
    return Role(id=1, name="buyer", description="Shopper")


@pytest.fixture
def seller_role():
    return Role(id=2, name="seller", description="Vendor")


@pytest.fixture
def buyer_user(buyer_role):
    """Active buyer user with no seller profile."""
    user = User(
        id=uuid.uuid4(),
        email="buyer@pakfind.pk",
        hashed_password=hash_password("Password123!"),
        full_name="Buyer Person",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(buyer_role)
    return user


@pytest.fixture
def seller_user(seller_role):
    """Active seller user."""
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
    """A second seller user, used for cross-owner boundary tests."""
    user = User(
        id=uuid.uuid4(),
        email="other_seller@pakfind.pk",
        hashed_password=hash_password("Password456!"),
        full_name="Other Seller",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(seller_role)
    return user


@pytest.fixture
def mock_db():
    """AsyncMock database session."""
    session = AsyncMock()
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.refresh = AsyncMock()
    session.add = AsyncMock()
    session.delete = AsyncMock()
    return session


def make_seller_profile(user: User, with_zones: bool = True) -> SellerProfile:
    """Create a fully-populated SellerProfile fixture."""
    profile = SellerProfile(
        id=uuid.uuid4(),
        user_id=user.id,
        business_name="PakBest Electronics",
        slug="pakbest-electronics",
        description="Your local electronics emporium",
        city="Karachi",
        primary_area="Saddar",
        address="123 M.A. Jinnah Road",
        business_phone="+923001234567",
        verification_status="pending",
    )
    if with_zones:
        zone = SellerDeliveryZone(
            id=uuid.uuid4(),
            seller_id=profile.id,
            city="Karachi",
            area_name="Saddar",
            delivery_fee_paisa=5000,
            estimated_delivery_days=1,
            is_pickup_available=True,
        )
        profile.delivery_zones = [zone]
    else:
        profile.delivery_zones = []
    return profile


# ---------------------------------------------------------------------------
# Test: POST /api/v1/sellers/onboard
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_onboard_seller_success(client: AsyncClient, app, mock_db, seller_user: User):
    """POST /sellers/onboard creates profile in 'pending' state with delivery zones (HTTP 201)."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    expected_profile = make_seller_profile(seller_user, with_zones=True)

    with patch.object(seller_service, "create_seller_profile", new_callable=AsyncMock) as mock_create:
        mock_create.return_value = expected_profile

        payload = {
            "business_name": "PakBest Electronics",
            "description": "Your local electronics emporium",
            "city": "Karachi",
            "primary_area": "Saddar",
            "address": "123 M.A. Jinnah Road",
            "business_phone": "+923001234567",
            "delivery_zones": [
                {
                    "city": "Karachi",
                    "area_name": "Saddar",
                    "delivery_fee_paisa": 5000,
                    "estimated_delivery_days": 1,
                    "is_pickup_available": True,
                }
            ],
        }
        response = await client.post("/api/v1/sellers/onboard", json=payload)

        assert response.status_code == 201
        data = response.json()
        assert data["business_name"] == "PakBest Electronics"
        assert data["verification_status"] == "pending"
        assert data["slug"] == "pakbest-electronics"
        assert len(data["delivery_zones"]) == 1
        assert data["delivery_zones"][0]["city"] == "Karachi"
        assert data["delivery_zones"][0]["delivery_fee_paisa"] == 5000

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_onboard_duplicate_seller_returns_400(client: AsyncClient, app, mock_db, seller_user: User):
    """POST /sellers/onboard with existing profile returns HTTP 400."""
    from fastapi import HTTPException

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    with patch.object(
        seller_service,
        "create_seller_profile",
        side_effect=HTTPException(status_code=400, detail="User already has a seller profile"),
    ):
        payload = {
            "business_name": "Duplicate Store",
            "city": "Lahore",
            "primary_area": "Gulberg",
        }
        response = await client.post("/api/v1/sellers/onboard", json=payload)

        assert response.status_code == 400
        assert response.json()["detail"] == "User already has a seller profile"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_onboard_unauthenticated_returns_401(client: AsyncClient):
    """POST /sellers/onboard without auth cookie or token returns HTTP 401."""
    payload = {
        "business_name": "No Auth Store",
        "city": "Islamabad",
        "primary_area": "F-10",
    }
    response = await client.post("/api/v1/sellers/onboard", json=payload)
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


@pytest.mark.asyncio
async def test_onboard_unauthorized_role_returns_403(client: AsyncClient, app, mock_db):
    """POST /sellers/onboard rejects users lacking buyer or seller role with HTTP 403."""
    admin_role = Role(id=3, name="admin", description="Admin only")
    admin_only_user = User(
        id=uuid.uuid4(),
        email="admin_only@pakfind.pk",
        hashed_password=hash_password("Password123!"),
        full_name="Admin Only",
        account_status="active",
        is_email_verified=True,
    )
    admin_only_user.roles.append(admin_role)

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_only_user

    payload = {
        "business_name": "Admin Store",
        "city": "Islamabad",
        "primary_area": "Blue Area",
    }
    response = await client.post("/api/v1/sellers/onboard", json=payload)
    assert response.status_code == 403
    assert response.json()["detail"] == "Only accounts with buyer or seller role can onboard a store"
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Test: GET /api/v1/sellers/me
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_my_seller_profile_success(client: AsyncClient, app, mock_db, seller_user: User):
    """GET /sellers/me returns owned seller profile details."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    expected_profile = make_seller_profile(seller_user)

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = expected_profile

        response = await client.get("/api/v1/sellers/me")

        assert response.status_code == 200
        data = response.json()
        assert data["user_id"] == str(seller_user.id)
        assert data["business_name"] == "PakBest Electronics"
        assert data["city"] == "Karachi"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_get_my_seller_profile_not_found(client: AsyncClient, app, mock_db, buyer_user: User):
    """GET /sellers/me returns HTTP 404 when user has no seller profile."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = None

        response = await client.get("/api/v1/sellers/me")

        assert response.status_code == 404
        assert response.json()["detail"] == "Seller profile not found"

    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Test: PATCH /api/v1/sellers/me
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_update_seller_profile_success(client: AsyncClient, app, mock_db, seller_user: User):
    """PATCH /sellers/me updates business description and delivery fees, returns HTTP 200."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    original_profile = make_seller_profile(seller_user)
    updated_profile = make_seller_profile(seller_user)
    updated_profile.description = "Updated electronics store description"
    updated_zone = updated_profile.delivery_zones[0]
    updated_zone.delivery_fee_paisa = 10000

    with (
        patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get,
        patch.object(seller_service, "update_seller_profile", new_callable=AsyncMock) as mock_update,
    ):
        mock_get.return_value = original_profile
        mock_update.return_value = updated_profile

        payload = {
            "description": "Updated electronics store description",
            "delivery_zones": [
                {
                    "city": "Karachi",
                    "area_name": "Saddar",
                    "delivery_fee_paisa": 10000,
                    "estimated_delivery_days": 2,
                    "is_pickup_available": True,
                }
            ],
        }
        response = await client.patch("/api/v1/sellers/me", json=payload)

        assert response.status_code == 200
        data = response.json()
        assert data["description"] == "Updated electronics store description"
        assert data["delivery_zones"][0]["delivery_fee_paisa"] == 10000

    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Test: GET /api/v1/sellers/{slug_or_id}
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_public_get_seller_by_slug(client: AsyncClient, app, mock_db, seller_user: User):
    """GET /sellers/{slug} allows guests to view public storefront and delivery coverage."""
    app.dependency_overrides[get_db] = lambda: mock_db

    public_profile = make_seller_profile(seller_user)
    public_profile.verification_status = "verified"  # only verified storefronts are public (audit H-7)

    with patch.object(seller_service, "get_seller_by_slug_or_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = public_profile

        response = await client.get("/api/v1/sellers/pakbest-electronics")

        assert response.status_code == 200
        data = response.json()
        assert data["slug"] == "pakbest-electronics"
        assert data["business_name"] == "PakBest Electronics"
        assert len(data["delivery_zones"]) == 1
        # Verify private/internal moderation fields are not exposed in public DTO
        assert "user_id" not in data
        assert "rejection_reason" not in data
        assert "verification_status" not in data

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_public_get_seller_by_uuid(client: AsyncClient, app, mock_db, seller_user: User):
    """GET /sellers/{uuid} resolves seller by UUID identifier."""
    app.dependency_overrides[get_db] = lambda: mock_db

    public_profile = make_seller_profile(seller_user)
    public_profile.verification_status = "verified"  # only verified storefronts are public (audit H-7)
    seller_id = str(public_profile.id)

    with patch.object(seller_service, "get_seller_by_slug_or_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = public_profile

        response = await client.get(f"/api/v1/sellers/{seller_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == seller_id
        assert "user_id" not in data
        assert "rejection_reason" not in data

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_public_get_seller_not_found_returns_404(client: AsyncClient, app, mock_db):
    """GET /sellers/{slug} for non-existent seller returns HTTP 404."""
    app.dependency_overrides[get_db] = lambda: mock_db

    with patch.object(seller_service, "get_seller_by_slug_or_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = None

        response = await client.get("/api/v1/sellers/unknown-store-slug")

        assert response.status_code == 404
        assert response.json()["detail"] == "Seller not found"

    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Test: Cross-Owner Access Boundary
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_seller_cannot_access_another_sellers_profile(
    client: AsyncClient,
    app,
    mock_db,
    seller_user: User,
    another_seller_user: User,
):
    """PATCH /sellers/me returns 404 for a user who has no profile (not the other seller's profile)."""
    # another_seller_user is authenticated, but has no profile of their own
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: another_seller_user

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get:
        # get_seller_by_user_id returns None for another_seller_user (they have no profile)
        mock_get.return_value = None

        payload = {"description": "Attempting to edit someone else's store"}
        response = await client.patch("/api/v1/sellers/me", json=payload)

        assert response.status_code == 404
        assert response.json()["detail"] == "Seller profile not found"

    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Test: Seller Service slug generation
# ---------------------------------------------------------------------------

def test_slugify_basic():
    """Test _slugify converts business names to valid URL slugs."""
    from app.services.seller_service import _slugify

    assert _slugify("PakBest Electronics") == "pakbest-electronics"
    # '&' is stripped, consecutive whitespace collapses to single dash
    assert _slugify("  Lahore Sweets & Bakery  ") == "lahore-sweets-bakery"
    assert _slugify("ABC123") == "abc123"


def test_delivery_zone_instantiation():
    """Test SellerDeliveryZone defaults and repr."""
    zone = SellerDeliveryZone(
        id=uuid.uuid4(),
        seller_id=uuid.uuid4(),
        city="Karachi",
        area_name="Gulshan",
    )
    assert zone.delivery_fee_paisa == 0
    assert zone.estimated_delivery_days == 1
    assert zone.is_pickup_available is True
    assert "Karachi" in repr(zone)


def test_seller_profile_instantiation():
    """Test SellerProfile defaults and slug normalization."""
    seller_id = uuid.uuid4()
    profile = SellerProfile(
        id=uuid.uuid4(),
        user_id=seller_id,
        business_name="City Mart",
        slug="City-Mart",
        city="Lahore",
        primary_area="DHA",
    )
    # Slug should be lowercased via validator
    assert profile.slug == "city-mart"
    assert profile.verification_status == "draft"
    assert profile.delivery_zones == []


@pytest.mark.asyncio
async def test_update_seller_profile_nullify_optional_field():
    """Test update_seller_profile allows resetting optional fields to None via exclude_unset."""
    user = User(id=uuid.uuid4(), email="seller@test.pk", full_name="Seller")
    profile = SellerProfile(
        id=uuid.uuid4(),
        user_id=user.id,
        business_name="Test Store",
        slug="test-store",
        city="Lahore",
        primary_area="Gulberg",
        description="Original description",
        business_phone="+923001234567",
    )

    mock_db = AsyncMock()
    mock_db.commit = AsyncMock()

    from app.schemas.seller import SellerProfileUpdateRequest
    from app.services.seller_service import update_seller_profile

    with patch("app.services.seller_service.get_seller_by_user_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = profile

        # Update with description=None explicitly set in fields_set
        update_schema = SellerProfileUpdateRequest(description=None)
        await update_seller_profile(mock_db, profile, update_schema)

        assert profile.description is None
        assert profile.business_name == "Test Store"
        assert profile.business_phone == "+923001234567"


@pytest.mark.asyncio
async def test_create_seller_profile_appends_seller_role():
    """Test create_seller_profile appends seller role to user.roles collection."""
    buyer_role = Role(id=1, name="buyer", description="Shopper")
    seller_role = Role(id=2, name="seller", description="Vendor")
    user = User(id=uuid.uuid4(), email="shopper@test.pk", full_name="Shopper")
    user.roles.append(buyer_role)

    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    mock_existing = MagicMock()
    mock_existing.scalars.return_value.first.return_value = None

    mock_role = MagicMock()
    mock_role.scalars.return_value.first.return_value = seller_role

    mock_slug = MagicMock()
    mock_slug.scalars.return_value.first.return_value = None

    mock_db.execute.side_effect = [mock_existing, mock_role, mock_slug]
    mock_db.flush = AsyncMock()
    mock_db.commit = AsyncMock()

    from app.schemas.seller import SellerOnboardRequest
    from app.services.seller_service import create_seller_profile

    with patch("app.services.seller_service.get_seller_by_user_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = MagicMock()

        schema = SellerOnboardRequest(
            business_name="New Shop",
            city="Karachi",
            primary_area="Clifton",
        )
        await create_seller_profile(mock_db, user, schema)

        role_names = [r.name for r in user.roles]
        assert "seller" in role_names
        assert "buyer" in role_names
