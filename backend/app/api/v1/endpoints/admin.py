"""Administrative Verification Queue and Review Endpoints."""

from datetime import datetime
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page, pagination, require_roles
from app.core.database import get_db
from app.models.user import User
from app.schemas.dispute import DisputeResolveRequest, OrderDisputeResponse
from app.schemas.document import SellerVerificationDecisionRequest
from app.schemas.seller import SellerProfileResponse
from app.schemas.settlement import (
    AdminCommissionPaymentCreate,
    CommissionLedger,
    CommissionPaymentResponse,
    CommissionPaymentReview,
    CommissionStatement,
    PlatformCommissionResponse,
    SellerSettlementResponse,
)
from app.schemas.brand_listing import BrandListingCreate, BrandListingResponse, BrandListingUpdate
from app.schemas.order import DeliveryOtpAdminView, DeliveryOtpReissueRequest, DeliveryOverrideRequest, OrderResponse
from app.core.config import settings
from app.schemas.settlement import CommissionAttachmentInfo, CommissionCreditEntry, RefundPaymentRecord, RefundResponse
from app.schemas.review import AdminReviewResponse, ReviewReportResponse, ReviewReportReview, ReviewStatusUpdate
from app.schemas.report import ProductReportResponse, ProductReportReview
from app.schemas.admin import AdminUserResponse, AuditLogResponse, ReasonRequest, UserStatusUpdate, UserStatusResponse
from app.services import (
    audit_service,
    brand_listing_service,
    commission_service,
    delivery_service,
    dispute_service,
    document_service,
    refund_service,
    report_service,
    review_service,
    session_service,
    settlement_service,
    storage_service,
)

router = APIRouter()


@router.get(
    "/sellers/pending",
    response_model=List[SellerProfileResponse],
    status_code=status.HTTP_200_OK,
    summary="List Pending Seller Verification Queue",
)
async def list_pending_sellers(
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
):
    """Admin-only: Retrieve all seller storefronts currently pending verification."""
    sellers = await document_service.get_pending_sellers(db)
    return sellers


@router.patch(
    "/sellers/{seller_id}/verify",
    response_model=SellerProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Execute Seller Verification Decision",
)
async def verify_seller(
    seller_id: UUID,
    decision: SellerVerificationDecisionRequest,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
):
    """Admin-only: Approve, reject, or suspend a seller storefront verification."""
    audit_service.record_request(
        db, request, current_user, "seller.verification_decision", "seller_profile", seller_id,
        **decision.model_dump(mode="json"),
    )
    updated_profile = await document_service.verify_seller_profile(
        db=db,
        seller_id=seller_id,
        decision=decision,
        admin_user=current_user,
    )
    return updated_profile


@router.get(
    "/sellers/{seller_id}/documents/{document_id}/download",
    status_code=status.HTTP_200_OK,
    summary="Download Private Seller Document (Admin Only)",
)
async def download_seller_document(
    seller_id: UUID,
    document_id: UUID,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
):
    """Admin-only: Securely download an uploaded verification document."""
    document = await document_service.get_document_by_id(db, document_id=document_id, seller_id=seller_id)
    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found for this seller",
        )

    file_path = storage_service.get_private_document_path(document.file_storage_key)
    # Access to identity documents is itself audited (audit M-7, privacy M-10).
    audit_service.record_request(
        db, request, current_user, "seller_document.download", "seller_document", document_id, seller_id=seller_id
    )
    await db.commit()

    # FileResponse builds a safely encoded Content-Disposition; the stored name is
    # sanitised again so quotes or CR/LF cannot reach the header (audit L-5).
    return FileResponse(
        path=str(file_path),
        media_type=document.mime_type,
        filename=storage_service.safe_download_name(document.original_filename),
        headers={"Cache-Control": "no-store"},
    )


@router.get(
    "/settlements/pending",
    response_model=List[PlatformCommissionResponse],
    status_code=status.HTTP_200_OK,
    summary="List Pending Settlement Commissions (Admin Only)",
)
async def list_pending_settlements(
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[PlatformCommissionResponse]:
    """Admin-only: Retrieve all commissions awaiting settlement."""
    commissions = await settlement_service.list_pending_settlements(db, limit=page.limit, offset=page.offset)
    return list(commissions)


@router.post(
    "/settlements/process/{seller_id}",
    response_model=SellerSettlementResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Process Seller Payout Batch (Admin Only)",
)
async def process_seller_payout(
    seller_id: UUID,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> SellerSettlementResponse:
    """Admin-only: Batch and approve cleared escrow payouts for a seller."""
    audit_service.record_request(db, request, current_user, "settlement.payout_batch", "seller_profile", seller_id)
    return await settlement_service.process_seller_payout(db, seller_id)


@router.get(
    "/disputes",
    response_model=List[OrderDisputeResponse],
    status_code=status.HTTP_200_OK,
    summary="List Customer Disputes (Admin Only)",
)
async def list_admin_disputes(
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[OrderDisputeResponse]:
    """Admin-only: Retrieve all customer disputes."""
    disputes = await dispute_service.list_admin_disputes(db, limit=page.limit, offset=page.offset)
    return list(disputes)


@router.post(
    "/disputes/{id}/resolve",
    response_model=OrderDisputeResponse,
    status_code=status.HTTP_200_OK,
    summary="Resolve Customer Dispute (Admin Only)",
)
async def resolve_dispute(
    id: UUID,
    payload: DisputeResolveRequest,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> OrderDisputeResponse:
    """Admin-only: Arbitrate and resolve an order dispute case."""
    audit_service.record_request(
        db, request, current_user, "dispute.resolve", "order_dispute", id, **payload.model_dump(mode="json")
    )
    return await dispute_service.resolve_dispute(db, id, current_user, payload)




@router.post(
    "/orders/{order_id}/delivery-override",
    response_model=OrderResponse,
    summary="Confirm delivery without the buyer's code (Admin Only)",
    description="Admin-only, audited. For cases the buyer cannot or will not share a code, e.g. after a dispute "
    "investigation. Requires a written reason, which is stored with the delivery confirmation and status history.",
)
async def override_delivery(
    order_id: UUID,
    payload: DeliveryOverrideRequest,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    audit_service.record_request(db, request, current_user, "order.delivery_override", "order", order_id, reason=payload.reason)
    return await delivery_service.admin_override_delivery(db, current_user, order_id, payload.reason)


@router.get(
    "/orders/{order_id}/delivery-otps",
    response_model=List[DeliveryOtpAdminView],
    summary="Delivery code issuance history (Admin)",
    description="Who received each code, why it was issued, attempts and why it stopped working. Codes are never shown.",
)
async def list_delivery_otps(
    order_id: UUID,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[DeliveryOtpAdminView]:
    return await delivery_service.list_otps(db, order_id)


@router.post(
    "/orders/{order_id}/delivery-otp/reissue",
    response_model=DeliveryOtpAdminView,
    summary="Authorise a new delivery code after a block (Admin)",
    description="Only for a code blocked by wrong attempts. The buyer then generates the new code; the admin never "
    "sees it. Reason required; audited.",
)
async def authorize_delivery_otp_reissue(
    order_id: UUID,
    payload: DeliveryOtpReissueRequest,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> DeliveryOtpAdminView:
    return await delivery_service.authorize_reissue(db, current_user, order_id, payload.reason)


# ---------------------------------------------------------------------------
# COD commission receivables (decision D-1) — admin
# ---------------------------------------------------------------------------
@router.get("/sellers/{seller_id}/commission/ledger", response_model=CommissionLedger, summary="Seller commission ledger (Admin)")
async def seller_commission_ledger(
    seller_id: UUID,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> CommissionLedger:
    return await commission_service.get_ledger(db, seller_id)


@router.get("/sellers/{seller_id}/commission/statement", response_model=CommissionStatement, summary="Seller commission statement (Admin)")
async def seller_commission_statement(
    seller_id: UUID,
    period_start: datetime = Query(...),
    period_end: datetime = Query(...),
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> CommissionStatement:
    return await commission_service.get_statement(db, seller_id, period_start, period_end)


@router.post(
    "/commission/payments",
    response_model=CommissionPaymentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a seller's commission payment (Admin)",
    description="Records a payment on the seller's behalf. It still has to be verified before it settles anything.",
)
async def admin_record_commission_payment(
    payload: AdminCommissionPaymentCreate,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> CommissionPaymentResponse:
    audit_service.record_request(
        db, request, current_user, "commission_payment.record", "seller_profile", payload.seller_id,
        amount_paisa=payload.amount_paisa, reference=payload.reference,
    )
    return await commission_service.record_payment(db, current_user, payload.seller_id, payload, role="admin")


@router.get("/commission/payments", response_model=List[CommissionPaymentResponse], summary="List commission payments (Admin)")
async def admin_list_commission_payments(
    status_filter: Optional[str] = Query(None, alias="status", pattern="^(submitted|verified|rejected)$"),
    seller_id: Optional[UUID] = Query(None),
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[CommissionPaymentResponse]:
    return await commission_service.list_payments(db, seller_id=seller_id, status_filter=status_filter)


@router.post(
    "/commission/payments/{payment_id}/review",
    response_model=CommissionPaymentResponse,
    summary="Verify or reject a commission payment (Admin)",
    description="Only after checking the actual payment evidence. 'verified' marks the covered commissions "
    "'paid_to_platform'; 'rejected' releases them back to outstanding.",
)
async def admin_review_commission_payment(
    payment_id: UUID,
    payload: CommissionPaymentReview,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> CommissionPaymentResponse:
    audit_service.record_request(
        db, request, current_user, "commission_payment.review", "commission_payment", payment_id,
        **payload.model_dump(mode="json"),
    )
    return await commission_service.review_payment(db, current_user, payment_id, payload)


# ---------------------------------------------------------------------------
# External brand listings (decisions D-5, D-7) — admin-managed
# ---------------------------------------------------------------------------
@router.post(
    "/brand-listings",
    response_model=BrandListingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an official brand listing (Admin)",
    description="For verified brands only. external_url must be https on the brand's official domain. "
    "source_type/source_reference record where the data came from (no unauthorised scraping).",
)
async def admin_create_brand_listing(
    payload: BrandListingCreate,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> BrandListingResponse:
    audit_service.record_request(
        db, request, current_user, "brand_listing.create", "brand", payload.brand_id, external_url=payload.external_url
    )
    return await brand_listing_service.create_listing(db, current_user, payload)


@router.patch(
    "/brand-listings/{listing_id}",
    response_model=BrandListingResponse,
    summary="Update or re-verify a brand listing (Admin)",
)
async def admin_update_brand_listing(
    listing_id: UUID,
    payload: BrandListingUpdate,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> BrandListingResponse:
    audit_service.record_request(
        db, request, current_user, "brand_listing.update", "brand_listing", listing_id,
        **payload.model_dump(mode="json", exclude_unset=True),
    )
    return await brand_listing_service.update_listing(db, current_user, listing_id, payload)


# ---------------------------------------------------------------------------
# Accounts and audit trail (audit M-7)
# ---------------------------------------------------------------------------
@router.patch(
    "/users/{user_id}/status",
    response_model=UserStatusResponse,
    summary="Suspend or reactivate an account (Admin)",
    description="Suspending ends every session of the account immediately. Admins cannot change their own status. "
    "A written reason is required and stored in the audit log.",
)
async def set_user_status(
    user_id: UUID,
    payload: UserStatusUpdate,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> UserStatusResponse:
    if user_id == current_user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Admins cannot change their own account status")
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    previous = target.account_status
    if previous == payload.status:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Account is already {payload.status}")
    target.account_status = payload.status
    if payload.status == "suspended":
        await session_service.revoke_all_user_sessions(db, target, reason="suspended")
    audit_service.record_request(
        db, request, current_user, "user.status_change", "user", user_id,
        previous=previous, new=payload.status, reason=payload.reason,
    )
    await db.commit()
    return UserStatusResponse(id=target.id, account_status=target.account_status)


@router.get("/audit-logs", response_model=List[AuditLogResponse], summary="Audit trail (Admin)")
async def list_audit_logs(
    entity_type: Optional[str] = Query(None, max_length=40),
    entity_id: Optional[str] = Query(None, max_length=64),
    action: Optional[str] = Query(None, max_length=60),
    actor_id: Optional[UUID] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[AuditLogResponse]:
    return await audit_service.list_entries(
        db, entity_type=entity_type, entity_id=entity_id, action=action, actor_id=actor_id, limit=limit, offset=offset
    )


# ---------------------------------------------------------------------------
# Product reports (owner decision D-Brand)
# ---------------------------------------------------------------------------
@router.get("/product-reports", response_model=List[ProductReportResponse], summary="Product reports queue (Admin)")
async def list_product_reports(
    status_filter: Optional[str] = Query("open", alias="status", pattern="^(open|dismissed|actioned)$"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[ProductReportResponse]:
    return await report_service.list_reports(db, status_filter=status_filter, limit=limit, offset=offset)


@router.post(
    "/product-reports/{report_id}/review",
    response_model=ProductReportResponse,
    summary="Review a product report (Admin)",
    description="dismiss, remove_brand_tag, or unpublish. A note is required; the decision is audited and the "
    "seller is notified of any action. Products are never deleted here.",
)
async def review_product_report(
    report_id: UUID,
    payload: ProductReportReview,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> ProductReportResponse:
    return await report_service.review_report(
        db, current_user, report_id, payload, request_id=getattr(request.state, "request_id", None)
    )


# ---------------------------------------------------------------------------
# Commission evidence (D-Commission Evidence) and credits / refunds (D-Refund)
# ---------------------------------------------------------------------------
@router.post(
    "/commission/payments/{payment_id}/attachments",
    response_model=CommissionAttachmentInfo,
    status_code=status.HTTP_201_CREATED,
    summary="Attach evidence to a commission payment (Admin)",
)
async def admin_attach_commission_evidence(
    payment_id: UUID,
    request: Request,
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> CommissionAttachmentInfo:
    data = await storage_service.read_upload_limited(file, settings.MAX_EVIDENCE_FILE_BYTES)
    audit_service.record_request(db, request, current_user, "commission_evidence.upload", "commission_payment", payment_id)
    return await commission_service.add_attachment(
        db, current_user, payment_id, file_bytes=data, filename=file.filename or "receipt",
        declared_type=file.content_type or "", seller_id=None,
    )


@router.get(
    "/commission/payments/{payment_id}/attachments/{attachment_id}",
    summary="Download commission payment evidence (Admin)",
    description="Admin-only, audited, never cached. There is no public URL for financial evidence.",
)
async def admin_download_commission_evidence(
    payment_id: UUID,
    attachment_id: UUID,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    attachment = await commission_service.get_attachment(db, payment_id, attachment_id)
    path = storage_service.get_evidence_path(attachment.storage_key)
    audit_service.record_request(
        db, request, current_user, "commission_evidence.download", "commission_payment", payment_id,
        attachment_id=attachment_id,
    )
    await db.commit()
    return FileResponse(
        path=str(path),
        media_type=attachment.mime_type,
        filename=storage_service.safe_download_name(attachment.original_filename),
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get(
    "/sellers/{seller_id}/commission/credits",
    response_model=List[CommissionCreditEntry],
    summary="Seller commission credits (Admin)",
)
async def seller_commission_credits(
    seller_id: UUID,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[CommissionCreditEntry]:
    return await commission_service.list_credits(db, seller_id)


@router.get("/refunds", response_model=List[RefundResponse], summary="Refunds owed and paid (Admin)")
async def list_refunds(
    status_filter: Optional[str] = Query(None, alias="status", pattern="^(due|paid)$"),
    order_id: Optional[UUID] = Query(None),
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[RefundResponse]:
    return await refund_service.list_refunds(db, order_id=order_id, status_filter=status_filter)


@router.post(
    "/orders/{order_id}/legacy-refund",
    response_model=RefundResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create the refund record for a pre-Batch-4 'refund_due' order (Admin)",
    description="Only for orders already in payment_status 'refund_due' without a refund row. Reason required; audited.",
)
async def record_legacy_refund(
    order_id: UUID,
    payload: ReasonRequest,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> RefundResponse:
    return await refund_service.record_legacy_refund(db, current_user, order_id, payload.reason)


@router.post(
    "/refunds/{refund_id}/record-payment",
    response_model=RefundResponse,
    summary="Record that a refund was paid to the buyer (Admin)",
    description="Requires the payment method, reference and date as evidence. Only then is the refund 'paid' and "
    "the order payment status 'refunded' / 'partially_refunded'. PakFind does not move the money itself.",
)
async def record_refund_payment(
    refund_id: UUID,
    payload: RefundPaymentRecord,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> RefundResponse:
    return await refund_service.record_refund_payment(
        db, current_user, refund_id, method=payload.method, reference=payload.reference, paid_on=payload.paid_on
    )


# ---------------------------------------------------------------------------
# Review moderation (Batch 5)
# ---------------------------------------------------------------------------
@router.get("/review-reports", response_model=List[ReviewReportResponse], summary="Review reports queue (Admin)")
async def list_review_reports(
    status_filter: Optional[str] = Query("open", alias="status", pattern="^(open|dismissed|actioned)$"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[ReviewReportResponse]:
    return await review_service.list_reports(db, status_filter=status_filter, limit=limit, offset=offset)


@router.post(
    "/review-reports/{report_id}/review",
    response_model=ReviewReportResponse,
    summary="Dismiss a review report or hide the review (Admin)",
)
async def review_review_report(
    report_id: UUID,
    payload: ReviewReportReview,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> ReviewReportResponse:
    return await review_service.review_report(
        db, current_user, report_id, payload, request_id=getattr(request.state, "request_id", None)
    )


@router.patch(
    "/reviews/{review_id}/status",
    response_model=AdminReviewResponse,
    summary="Hide or restore a review (Admin)",
    description="Reviews are never deleted; hiding removes them from public lists and ratings. Note required; audited.",
)
async def set_review_status(
    review_id: UUID,
    payload: ReviewStatusUpdate,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> AdminReviewResponse:
    return await review_service.set_status(
        db, current_user, review_id, payload, request_id=getattr(request.state, "request_id", None)
    )


# ---------------------------------------------------------------------------
# Admin browsing (Batch 7): users, orders, sellers
# ---------------------------------------------------------------------------
@router.get("/users", response_model=List[AdminUserResponse], summary="Find users (Admin)")
async def list_users(
    q: Optional[str] = Query(None, max_length=120, description="Part of the e-mail address or name"),
    role: Optional[str] = Query(None, pattern="^(buyer|seller|admin)$"),
    account_status: Optional[str] = Query(None, pattern="^(active|suspended)$"),
    page: Page = Depends(pagination),
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[AdminUserResponse]:
    from sqlalchemy import or_, select

    from app.models.user import Role, UserRole
    from app.services.search_service import escape_like

    stmt = select(User)
    if q:
        pattern = "%" + escape_like(q.strip().lower()) + "%"
        stmt = stmt.where(or_(User.email.like(pattern, escape="\\"), User.full_name.ilike(pattern, escape="\\")))
    if role:
        stmt = stmt.where(
            User.id.in_(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id).where(Role.name == role))
        )
    if account_status:
        stmt = stmt.where(User.account_status == account_status)
    stmt = stmt.order_by(User.created_at.desc(), User.id).limit(page.limit).offset(page.offset)
    users = (await db.execute(stmt)).scalars().all()
    return [
        AdminUserResponse(
            id=u.id, email=u.email, full_name=u.full_name, phone_number=u.phone_number,
            account_status=u.account_status, is_email_verified=u.is_email_verified,
            roles=[r.name for r in u.roles], created_at=u.created_at,
        )
        for u in users
    ]


@router.get("/orders", response_model=List[OrderResponse], summary="Browse orders (Admin)")
async def list_orders(
    order_status: Optional[str] = Query(None, alias="status", max_length=20),
    payment_status: Optional[str] = Query(None, max_length=20),
    seller_id: Optional[UUID] = Query(None),
    buyer_id: Optional[UUID] = Query(None),
    order_number: Optional[str] = Query(None, max_length=50),
    page: Page = Depends(pagination),
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[OrderResponse]:
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.models.order import Order, OrderItem

    stmt = select(Order).options(
        selectinload(Order.items).selectinload(OrderItem.product),
        selectinload(Order.items).selectinload(OrderItem.variant),
    )
    if order_status:
        stmt = stmt.where(Order.status == order_status)
    if payment_status:
        stmt = stmt.where(Order.payment_status == payment_status)
    if seller_id:
        stmt = stmt.where(Order.seller_id == seller_id)
    if buyer_id:
        stmt = stmt.where(Order.buyer_id == buyer_id)
    if order_number:
        stmt = stmt.where(Order.order_number == order_number.strip().upper())
    stmt = stmt.order_by(Order.created_at.desc(), Order.id).limit(page.limit).offset(page.offset)
    return list((await db.execute(stmt)).scalars().all())


@router.get("/sellers", response_model=List[SellerProfileResponse], summary="Browse storefronts (Admin)")
async def list_sellers(
    verification_status: Optional[str] = Query(None, max_length=20),
    page: Page = Depends(pagination),
    current_user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
) -> List[SellerProfileResponse]:
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.models.seller import SellerProfile

    stmt = select(SellerProfile).options(
        selectinload(SellerProfile.documents), selectinload(SellerProfile.delivery_zones)
    )
    if verification_status:
        stmt = stmt.where(SellerProfile.verification_status == verification_status)
    stmt = stmt.order_by(SellerProfile.created_at.desc(), SellerProfile.id).limit(page.limit).offset(page.offset)
    return list((await db.execute(stmt)).scalars().all())
