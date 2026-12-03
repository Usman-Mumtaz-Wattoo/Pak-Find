"""Seller Document Upload and Listing API Endpoints."""

from typing import List
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.document import SellerDocumentResponse
from app.services import document_service, seller_service

router = APIRouter()


@router.post(
    "",
    response_model=SellerDocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload Seller Verification Document",
)
async def upload_document(
    document_type: str = Form(..., description="Document category (e.g. cnic_front, ntn_certificate)"),
    file: UploadFile = File(..., description="Document file upload (JPEG, PNG, or PDF, max 5MB)"),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    """Upload a private verification document for the authenticated seller's storefront."""
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Seller profile not found",
        )

    document = await document_service.upload_seller_document(
        db=db,
        seller=seller,
        document_type=document_type,
        file_upload=file,
    )
    return document


@router.get(
    "",
    response_model=List[SellerDocumentResponse],
    status_code=status.HTTP_200_OK,
    summary="List Owned Storefront Documents",
)
async def list_my_documents(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve all uploaded verification documents for the current seller's store."""
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Seller profile not found",
        )

    documents = await document_service.get_seller_documents(db, seller.id)
    return documents
