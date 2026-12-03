"""Seller Document Verification Service and Domain Logic."""

from typing import List, Optional
from uuid import UUID

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.document import SellerDocument
from app.models.seller import SellerProfile
from app.models.user import User
from app.schemas.document import SellerVerificationDecisionRequest
from app.services import notification_service, storage_service

ALLOWED_DOCUMENT_TYPES = {
    "cnic_front",
    "cnic_back",
    "ntn_certificate",
    "utility_bill",
    "business_license",
}


async def upload_seller_document(
    db: AsyncSession,
    seller: SellerProfile,
    document_type: str,
    file_upload: UploadFile,
) -> SellerDocument:
    """Validate, store, and record a seller verification document.

    Args:
        db: Async database session.
        seller: The SellerProfile entity owned by the authenticated seller.
        document_type: Category of document (e.g. cnic_front, ntn_certificate).
        file_upload: Multipart form file upload.

    Returns:
        Created SellerDocument model instance.

    Raises:
        HTTPException 400: If document type or file characteristics are invalid.
    """
    normalized_type = document_type.lower().strip()
    if normalized_type not in ALLOWED_DOCUMENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Invalid document_type '{document_type}'. "
                f"Allowed types: {', '.join(sorted(ALLOWED_DOCUMENT_TYPES))}"
            ),
        )

    # Read uploaded bytes with a hard size cap (audit M-2: no unbounded reads)
    file_bytes = await storage_service.read_upload_limited(file_upload, storage_service.MAX_FILE_SIZE_BYTES)
    if not file_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty",
        )

    declared_type = file_upload.content_type or "application/octet-stream"
    original_filename = storage_service.safe_download_name(file_upload.filename or "uploaded_document")

    # Save to private storage (type checked against the file's magic bytes)
    storage_key = storage_service.save_private_document(
        file_bytes=file_bytes,
        original_filename=original_filename,
        mime_type=declared_type,
    )
    content_type = storage_service.detect_mime(file_bytes) or declared_type

    # Create document record
    doc = SellerDocument(
        seller_id=seller.id,
        document_type=normalized_type,
        file_storage_key=storage_key,
        original_filename=original_filename,
        mime_type=content_type,
        file_size_bytes=len(file_bytes),
        review_status="pending",
    )
    db.add(doc)

    # If seller storefront is in draft status, advance to pending upon document submission
    if seller.verification_status == "draft":
        seller.verification_status = "pending"

    await db.commit()
    await db.refresh(doc)
    return doc


async def get_seller_documents(
    db: AsyncSession,
    seller_id: UUID,
) -> List[SellerDocument]:
    """Retrieve all uploaded verification documents for a seller storefront.

    Args:
        db: Async database session.
        seller_id: UUID of the seller profile.

    Returns:
        List of SellerDocument entities.
    """
    result = await db.execute(
        select(SellerDocument)
        .where(SellerDocument.seller_id == seller_id)
        .order_by(SellerDocument.created_at.desc())
    )
    return list(result.scalars().all())


async def get_document_by_id(
    db: AsyncSession,
    document_id: UUID,
    seller_id: Optional[UUID] = None,
) -> Optional[SellerDocument]:
    """Fetch a single document by ID, optionally verifying seller ownership.

    Args:
        db: Async database session.
        document_id: UUID of the document.
        seller_id: Optional seller profile UUID constraint.

    Returns:
        SellerDocument or None.
    """
    query = select(SellerDocument).where(SellerDocument.id == document_id)
    if seller_id is not None:
        query = query.where(SellerDocument.seller_id == seller_id)

    result = await db.execute(query)
    return result.scalars().first()


async def get_pending_sellers(
    db: AsyncSession,
) -> List[SellerProfile]:
    """Fetch all seller storefronts currently awaiting admin verification review.

    Args:
        db: Async database session.

    Returns:
        List of SellerProfile entities with eager-loaded documents and delivery zones.
    """
    result = await db.execute(
        select(SellerProfile)
        .options(
            selectinload(SellerProfile.documents),
            selectinload(SellerProfile.delivery_zones),
        )
        .where(SellerProfile.verification_status == "pending")
        .order_by(SellerProfile.created_at.asc())
    )
    return list(result.scalars().all())


async def verify_seller_profile(
    db: AsyncSession,
    seller_id: UUID,
    decision: SellerVerificationDecisionRequest,
    admin_user: User,
) -> SellerProfile:
    """Execute administrative verification decision on a seller storefront.

    Args:
        db: Async database session.
        seller_id: Target seller profile UUID.
        decision: Decision payload (verified, rejected, suspended).
        admin_user: Authenticated admin reviewing the request.

    Returns:
        Updated SellerProfile.

    Raises:
        HTTPException 404: If seller profile not found.
    """
    result = await db.execute(
        select(SellerProfile)
        .options(
            selectinload(SellerProfile.documents),
            selectinload(SellerProfile.delivery_zones),
        )
        .where(SellerProfile.id == seller_id)
    )
    seller = result.scalars().first()
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Seller profile not found",
        )

    seller.verification_status = decision.status
    if decision.status == "rejected":
        seller.rejection_reason = decision.rejection_reason
    elif decision.status == "verified":
        seller.rejection_reason = None

    messages = {
        "verified": "Your storefront is verified. Your published products are now visible to buyers.",
        "rejected": f"Your storefront verification was rejected: {decision.rejection_reason}",
        "suspended": "Your storefront has been suspended. Your products are hidden from buyers.",
    }
    await notification_service.create_notification(
        db,
        user_id=seller.user_id,
        title=f"Storefront {decision.status}",
        message=messages[decision.status],
        notification_type="account",
        reference_id=str(seller.id),
    )

    await db.commit()
    await db.refresh(seller)
    return seller
