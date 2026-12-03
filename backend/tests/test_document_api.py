"""Unit and Integration Tests for Seller Document Upload and Admin Verification Engine."""

import io
import uuid
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from httpx import AsyncClient

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.core.security import hash_password
from app.models.document import SellerDocument
from app.models.seller import SellerProfile
from app.models.user import Role, User
from app.services import document_service, seller_service, storage_service


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    """Isolate storage root to tmp_path for each test."""
    test_storage = tmp_path / "private_documents"
    test_storage.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(storage_service, "STORAGE_ROOT", test_storage)
    return test_storage


@pytest.fixture
def seller_role():
    return Role(id=2, name="seller", description="Vendor")


@pytest.fixture
def admin_role():
    return Role(id=3, name="admin", description="Platform Admin")


@pytest.fixture
def buyer_role():
    return Role(id=1, name="buyer", description="Shopper")


@pytest.fixture
def seller_user(seller_role):
    """Active seller user entity."""
    user = User(
        id=uuid.uuid4(),
        email="storeowner@pakfind.pk",
        hashed_password=hash_password("Password123!"),
        full_name="Store Owner",
        account_status="active",
        is_email_verified=True,
    )
    user.roles.append(seller_role)
    return user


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
def seller_profile(seller_user):
    """SellerProfile associated with seller_user."""
    return SellerProfile(
        id=uuid.uuid4(),
        user_id=seller_user.id,
        business_name="Lahore Crafts Emporium",
        slug="lahore-crafts-emporium",
        city="Lahore",
        primary_area="Anarkali",
        verification_status="draft",
    )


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
# Test: Storage Service Unit Checks
# ---------------------------------------------------------------------------

def test_save_private_document_success():
    """Test saving valid document returns key and persists file."""
    content = b"%PDF-1.4 sample pdf content"
    key = storage_service.save_private_document(
        file_bytes=content,
        original_filename="cnic_front.pdf",
        mime_type="application/pdf",
    )
    assert key.startswith("private_docs/")
    path = storage_service.get_private_document_path(key)
    assert path.exists()
    assert path.read_bytes() == content


def test_save_private_document_disallowed_mime():
    """Test storage rejects executable or disallowed MIME types."""
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc_info:
        storage_service.save_private_document(
            file_bytes=b"MZ malicious binary",
            original_filename="malware.exe",
            mime_type="application/x-msdownload",
        )
    assert exc_info.value.status_code == 400
    assert "Unsupported file type" in exc_info.value.detail


def test_save_private_document_oversized():
    """Test storage rejects files exceeding 5MB limit."""
    from fastapi import HTTPException
    oversized = b"0" * (5 * 1024 * 1024 + 1)
    with pytest.raises(HTTPException) as exc_info:
        storage_service.save_private_document(
            file_bytes=oversized,
            original_filename="huge.pdf",
            mime_type="application/pdf",
        )
    assert exc_info.value.status_code == 400
    assert "exceeds maximum permitted limit" in exc_info.value.detail


def test_path_traversal_protection():
    """Test get_private_document_path prevents directory traversal attacks."""
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc_info:
        storage_service.get_private_document_path("private_docs/../../etc/passwd")
    assert exc_info.value.status_code in (400, 404)


# ---------------------------------------------------------------------------
# Test: POST /api/v1/sellers/me/documents
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_upload_document_success(
    client: AsyncClient,
    app,
    mock_db,
    seller_user: User,
    seller_profile: SellerProfile,
):
    """POST /sellers/me/documents saves document and advances draft seller to pending."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    mock_doc = SellerDocument(
        id=uuid.uuid4(),
        seller_id=seller_profile.id,
        document_type="cnic_front",
        file_storage_key="private_docs/test_cnic.jpg",
        original_filename="my_cnic.jpg",
        mime_type="image/jpeg",
        file_size_bytes=1024,
        review_status="pending",
    )

    with (
        patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller,
        patch.object(document_service, "upload_seller_document", new_callable=AsyncMock) as mock_upload,
    ):
        mock_get_seller.return_value = seller_profile
        mock_upload.return_value = mock_doc

        file_content = b"\xFF\xD8\xFF dummy jpeg bytes"
        files = {"file": ("my_cnic.jpg", io.BytesIO(file_content), "image/jpeg")}
        data = {"document_type": "cnic_front"}

        response = await client.post(
            "/api/v1/sellers/me/documents",
            data=data,
            files=files,
        )

        assert response.status_code == 201
        res_data = response.json()
        assert res_data["document_type"] == "cnic_front"
        assert res_data["review_status"] == "pending"
        assert res_data["original_filename"] == "my_cnic.jpg"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_upload_document_disallowed_mime_type(
    client: AsyncClient,
    app,
    mock_db,
    seller_user: User,
    seller_profile: SellerProfile,
):
    """POST /sellers/me/documents rejects executable / invalid MIME types with 400."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller:
        mock_get_seller.return_value = seller_profile

        files = {"file": ("script.exe", io.BytesIO(b"binary"), "application/x-msdownload")}
        data = {"document_type": "cnic_front"}

        response = await client.post(
            "/api/v1/sellers/me/documents",
            data=data,
            files=files,
        )

        assert response.status_code == 400
        assert "Unsupported file type" in response.json()["detail"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_upload_document_oversized(
    client: AsyncClient,
    app,
    mock_db,
    seller_user: User,
    seller_profile: SellerProfile,
):
    """POST /sellers/me/documents rejects files over 5MB with HTTP 400."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller:
        mock_get_seller.return_value = seller_profile

        oversized_content = b"A" * (5 * 1024 * 1024 + 10)
        files = {"file": ("big_doc.pdf", io.BytesIO(oversized_content), "application/pdf")}
        data = {"document_type": "utility_bill"}

        response = await client.post(
            "/api/v1/sellers/me/documents",
            data=data,
            files=files,
        )

        assert response.status_code == 400
        assert "exceeds maximum permitted limit" in response.json()["detail"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_upload_document_invalid_type_category(
    client: AsyncClient,
    app,
    mock_db,
    seller_user: User,
    seller_profile: SellerProfile,
):
    """POST /sellers/me/documents rejects unknown document_type parameter with HTTP 400."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    with patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller:
        mock_get_seller.return_value = seller_profile

        files = {"file": ("doc.pdf", io.BytesIO(b"%PDF dummy"), "application/pdf")}
        data = {"document_type": "invalid_doc_type"}

        response = await client.post(
            "/api/v1/sellers/me/documents",
            data=data,
            files=files,
        )

        assert response.status_code == 400
        assert "Invalid document_type" in response.json()["detail"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_upload_document_unauthenticated(client: AsyncClient):
    """POST /sellers/me/documents returns HTTP 401 for unauthenticated calls."""
    response = await client.post("/api/v1/sellers/me/documents")
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Test: GET /api/v1/sellers/me/documents
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_my_documents(
    client: AsyncClient,
    app,
    mock_db,
    seller_user: User,
    seller_profile: SellerProfile,
):
    """GET /sellers/me/documents lists uploaded documents for store owner."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: seller_user

    doc = SellerDocument(
        id=uuid.uuid4(),
        seller_id=seller_profile.id,
        document_type="ntn_certificate",
        file_storage_key="private_docs/test_ntn.pdf",
        original_filename="ntn.pdf",
        mime_type="application/pdf",
        file_size_bytes=2048,
        review_status="approved",
    )

    with (
        patch.object(seller_service, "get_seller_by_user_id", new_callable=AsyncMock) as mock_get_seller,
        patch.object(document_service, "get_seller_documents", new_callable=AsyncMock) as mock_list,
    ):
        mock_get_seller.return_value = seller_profile
        mock_list.return_value = [doc]

        response = await client.get("/api/v1/sellers/me/documents")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["document_type"] == "ntn_certificate"
        assert data[0]["review_status"] == "approved"

    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Test: Admin Endpoints
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_admin_list_pending_sellers(
    client: AsyncClient,
    app,
    mock_db,
    admin_user: User,
    seller_profile: SellerProfile,
):
    """GET /admin/sellers/pending returns pending sellers for admin."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    seller_profile.verification_status = "pending"

    with patch.object(document_service, "get_pending_sellers", new_callable=AsyncMock) as mock_pending:
        mock_pending.return_value = [seller_profile]

        response = await client.get("/api/v1/admin/sellers/pending")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["business_name"] == seller_profile.business_name
        assert data[0]["verification_status"] == "pending"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_non_admin_cannot_access_pending_queue(
    client: AsyncClient,
    app,
    mock_db,
    buyer_user: User,
):
    """GET /admin/sellers/pending returns HTTP 403 for non-admin."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    response = await client.get("/api/v1/admin/sellers/pending")
    assert response.status_code == 403

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_verify_seller_approved(
    client: AsyncClient,
    app,
    mock_db,
    admin_user: User,
    seller_profile: SellerProfile,
):
    """PATCH /admin/sellers/{id}/verify approves seller verification."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    seller_profile.verification_status = "verified"

    with patch.object(document_service, "verify_seller_profile", new_callable=AsyncMock) as mock_verify:
        mock_verify.return_value = seller_profile

        payload = {"status": "verified"}
        response = await client.patch(
            f"/api/v1/admin/sellers/{seller_profile.id}/verify",
            json=payload,
        )

        assert response.status_code == 200
        assert response.json()["verification_status"] == "verified"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_verify_seller_rejected_with_reason(
    client: AsyncClient,
    app,
    mock_db,
    admin_user: User,
    seller_profile: SellerProfile,
):
    """PATCH /admin/sellers/{id}/verify rejects seller verification with reason."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    seller_profile.verification_status = "rejected"
    seller_profile.rejection_reason = "CNIC image is blurry"

    with patch.object(document_service, "verify_seller_profile", new_callable=AsyncMock) as mock_verify:
        mock_verify.return_value = seller_profile

        payload = {
            "status": "rejected",
            "rejection_reason": "CNIC image is blurry",
        }
        response = await client.patch(
            f"/api/v1/admin/sellers/{seller_profile.id}/verify",
            json=payload,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["verification_status"] == "rejected"
        assert data["rejection_reason"] == "CNIC image is blurry"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_verify_seller_reject_without_reason_fails(
    client: AsyncClient,
    app,
    mock_db,
    admin_user: User,
    seller_profile: SellerProfile,
):
    """PATCH /admin/sellers/{id}/verify fails with 422 if rejection_reason missing on reject."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    payload = {"status": "rejected"}
    response = await client.patch(
        f"/api/v1/admin/sellers/{seller_profile.id}/verify",
        json=payload,
    )
    assert response.status_code == 422

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_download_document_success(
    client: AsyncClient,
    app,
    mock_db,
    admin_user: User,
    seller_profile: SellerProfile,
):
    """GET /admin/sellers/{id}/documents/{doc_id}/download serves document with attachment header."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: admin_user

    # Write a real file into isolated storage
    content = b"%PDF-1.4 official license document"
    storage_key = storage_service.save_private_document(
        file_bytes=content,
        original_filename="license.pdf",
        mime_type="application/pdf",
    )

    doc_id = uuid.uuid4()
    mock_doc = SellerDocument(
        id=doc_id,
        seller_id=seller_profile.id,
        document_type="business_license",
        file_storage_key=storage_key,
        original_filename="license.pdf",
        mime_type="application/pdf",
        file_size_bytes=len(content),
        review_status="approved",
    )

    with patch.object(document_service, "get_document_by_id", new_callable=AsyncMock) as mock_get_doc:
        mock_get_doc.return_value = mock_doc

        response = await client.get(
            f"/api/v1/admin/sellers/{seller_profile.id}/documents/{doc_id}/download"
        )

        assert response.status_code == 200
        assert response.content == content
        assert "attachment" in response.headers.get("content-disposition", "")
        assert "license.pdf" in response.headers.get("content-disposition", "")

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_non_admin_cannot_download_document(
    client: AsyncClient,
    app,
    mock_db,
    buyer_user: User,
    seller_profile: SellerProfile,
):
    """Non-admin receiving 403 on document download."""
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_active_user] = lambda: buyer_user

    doc_id = uuid.uuid4()
    response = await client.get(
        f"/api/v1/admin/sellers/{seller_profile.id}/documents/{doc_id}/download"
    )
    assert response.status_code == 403

    app.dependency_overrides.clear()
