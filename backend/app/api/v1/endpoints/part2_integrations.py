"""Part 2 REST endpoints: Payment gateways & HMAC webhooks, Courier tracking,
SMS capability status, Video/Reel discovery, Payment Protection foundation,
and Image-search vector indexing.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Header, Query, Request, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user, require_roles
from app.core.config import settings
from app.core.database import get_db
from app.models.media import MediaFile
from app.models.order import Order
from app.models.payment import PaymentTransaction
from app.models.product import Product
from app.models.user import User
from app.services import (
    courier_adapters,
    image_search_service,
    payment_adapters,
    payment_protection_service,
    seller_service,
    video_reel_service,
)
from app.services.storage_service import read_upload_limited

router = APIRouter()


# ---------------------------------------------------------------------------
# Payment Gateways & Signed Webhooks
# ---------------------------------------------------------------------------


class GatewayStatusOut(BaseModel):
    gateway: str
    configured: bool
    mode: str
    required_env_vars: List[str]


@router.get("/payments/gateways", response_model=List[GatewayStatusOut], summary="List payment gateway capability status")
async def list_payment_gateways() -> List[GatewayStatusOut]:
    cod = GatewayStatusOut(gateway="cod", configured=True, mode="live", required_env_vars=[])
    return [cod] + [
        GatewayStatusOut(
            gateway=g.gateway,
            configured=g.configured,
            mode=g.mode,
            required_env_vars=list(g.required_env_vars),
        )
        for g in payment_adapters.list_gateway_statuses()
    ]


@router.post("/payments/webhook/{gateway}", summary="Signed payment gateway webhook (JazzCash/Easypaisa/PayFast)")
async def payment_gateway_webhook(
    gateway: str,
    request: Request,
    x_signature: Optional[str] = Header(default=None, alias="X-Signature"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        adapter = payment_adapters.get_gateway_adapter(gateway)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    if not adapter.is_configured():
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=f"{gateway} gateway credentials are not configured.",
        )

    raw_body = await request.body()
    if not x_signature or not adapter.verify_webhook_signature(raw_body, x_signature):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid payment webhook signature.")

    payload = json.loads(raw_body.decode("utf-8"))
    order_id_raw = payload.get("order_id")
    tx_ref = str(payload.get("transaction_reference") or "").strip()
    tx_status = str(payload.get("status") or "").lower().strip()
    if not order_id_raw or not tx_ref:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="order_id and transaction_reference are required.")

    order = await db.scalar(select(Order).where(Order.id == uuid.UUID(str(order_id_raw))))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")

    existing_tx = await db.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.provider == gateway.lower(),
            PaymentTransaction.provider_reference == tx_ref,
        )
    )
    if existing_tx is not None:
        return {"status": "idempotent_ok", "transaction_id": str(existing_tx.id)}

    mapped_status = "succeeded" if tx_status in {"paid", "succeeded", "success"} else "failed"
    tx = PaymentTransaction(
        order_id=order.id,
        provider=gateway.lower(),
        provider_reference=tx_ref,
        amount_paisa=order.total_amount_paisa,
        status=mapped_status,
        raw_payload=json.dumps(payload)[:2000],
    )
    db.add(tx)
    await db.flush()

    if mapped_status == "succeeded":
        order.payment_status = "paid"
        order.payment_method = gateway.lower()
        if order.status == "pending_payment":
            order.status = "confirmed"
        await payment_protection_service.get_or_create_record(
            db,
            order,
            payment_transaction_id=tx.id,
            initial_status="held",
            reason=f"Verified {gateway.lower()} webhook payment ({tx_ref}).",
        )
    else:
        order.payment_status = "failed"
        await db.commit()

    return {"status": "processed", "payment_status": order.payment_status, "transaction_id": str(tx.id)}


# ---------------------------------------------------------------------------
# Courier Capabilities & Order Shipment Tracking
# ---------------------------------------------------------------------------


class CourierStatusOut(BaseModel):
    courier: str
    configured: bool
    required_env_vars: List[str]
    message: str


class ShipmentAssignRequest(BaseModel):
    courier_code: Literal["tcs", "leopards", "postex", "mp", "seller_arranged"]
    tracking_number: Optional[str] = Field(None, min_length=3, max_length=120)
    tracking_status: str = Field(default="booked", min_length=2, max_length=60)
    use_courier_api: bool = False


class OrderTrackingOut(BaseModel):
    order_id: uuid.UUID
    order_number: str
    order_status: str
    courier_code: Optional[str] = None
    tracking_number: Optional[str] = None
    tracking_status: Optional[str] = None
    tracking_updated_at: Optional[datetime] = None


@router.get("/orders/couriers/status", response_model=List[CourierStatusOut], summary="List courier partner capability status")
async def get_courier_statuses() -> List[CourierStatusOut]:
    return [
        CourierStatusOut(
            courier=c.courier,
            configured=c.configured,
            required_env_vars=list(c.required_env_vars),
            message=c.message,
        )
        for c in courier_adapters.list_courier_statuses(include_mp=True)
    ]


@router.post("/orders/{order_id}/shipment", response_model=OrderTrackingOut, summary="Assign courier tracking to an order (seller)")
async def assign_order_shipment(
    order_id: uuid.UUID,
    payload: ShipmentAssignRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> OrderTrackingOut:
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if seller is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Seller account required.")
    order = await db.scalar(select(Order).where(Order.id == order_id, Order.seller_id == seller.id))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found in your store.")

    if payload.use_courier_api and payload.courier_code != "seller_arranged":
        adapter = courier_adapters.get_courier_adapter(payload.courier_code)
        if not adapter.is_configured():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=adapter.status_info().message,
            )
    if not payload.tracking_number or not payload.tracking_number.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="tracking_number is required when recording a shipment.",
        )

    order.courier_code = payload.courier_code
    order.tracking_number = payload.tracking_number.strip()
    order.tracking_status = payload.tracking_status.strip()
    order.tracking_updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(order)
    return OrderTrackingOut(
        order_id=order.id,
        order_number=order.order_number,
        order_status=order.status,
        courier_code=order.courier_code,
        tracking_number=order.tracking_number,
        tracking_status=order.tracking_status,
        tracking_updated_at=order.tracking_updated_at,
    )


@router.get("/orders/{order_id}/tracking", response_model=OrderTrackingOut, summary="Get shipment tracking for an order")
async def get_order_tracking(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> OrderTrackingOut:
    order = await db.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    is_admin = any(r.name == "admin" for r in current_user.roles)
    if not is_admin and order.buyer_id != current_user.id and (seller is None or order.seller_id != seller.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to view this order's tracking.")
    return OrderTrackingOut(
        order_id=order.id,
        order_number=order.order_number,
        order_status=order.status,
        courier_code=order.courier_code,
        tracking_number=order.tracking_number,
        tracking_status=order.tracking_status,
        tracking_updated_at=order.tracking_updated_at,
    )


# ---------------------------------------------------------------------------
# SMS OTP Capability Status
# ---------------------------------------------------------------------------


@router.get("/auth/sms-status", summary="SMS OTP provider capability status")
async def get_sms_status() -> dict:
    return {
        "sms_backend": settings.SMS_BACKEND,
        "twilio_configured": bool(settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN and (settings.TWILIO_FROM_NUMBER or settings.TWILIO_MESSAGING_SERVICE_SID)),
        "otp_ttl_minutes": settings.VERIFICATION_CODE_TTL_MINUTES,
        "max_attempts": settings.VERIFICATION_CODE_MAX_ATTEMPTS,
    }


# ---------------------------------------------------------------------------
# Video & Reel Product Discovery (/reels)
# ---------------------------------------------------------------------------


class ReelCreateRequest(BaseModel):
    product_id: uuid.UUID
    title: str = Field(..., min_length=3, max_length=160)
    caption: Optional[str] = Field(None, max_length=1000)
    video_url: str = Field(..., min_length=5, max_length=500)
    thumbnail_url: Optional[str] = Field(None, max_length=500)
    duration_seconds: Optional[int] = Field(None, ge=1, le=180)


class ReelModerateRequest(BaseModel):
    moderation_status: Literal["approved", "rejected", "pending_review"]
    reason: Optional[str] = Field(None, max_length=300)


class ReelResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    seller_id: uuid.UUID
    product_id: uuid.UUID
    title: str
    caption: Optional[str] = None
    video_url: str
    thumbnail_url: Optional[str] = None
    duration_seconds: Optional[int] = None
    moderation_status: str
    view_count: int
    is_active: bool
    product_title: Optional[str] = None
    product_slug: Optional[str] = None
    seller_name: Optional[str] = None
    seller_city: Optional[str] = None
    created_at: Optional[datetime] = None


def _serialize_reel(r) -> ReelResponse:
    return ReelResponse(
        id=r.id,
        seller_id=r.seller_id,
        product_id=r.product_id,
        title=r.title,
        caption=r.caption,
        video_url=r.video_url,
        thumbnail_url=r.thumbnail_url,
        duration_seconds=r.duration_seconds,
        moderation_status=r.moderation_status,
        view_count=r.view_count,
        is_active=r.is_active,
        product_title=r.product.title if r.product else None,
        product_slug=r.product.slug if r.product else None,
        seller_name=r.seller.business_name if r.seller else None,
        seller_city=r.seller.city if r.seller else None,
        created_at=r.created_at,
    )


@router.post("/reels/upload", status_code=status.HTTP_201_CREATED, summary="Upload a short product video (MP4/WebM, seller)")
async def upload_reel_video(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if seller is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Seller account required.")
    data = await read_upload_limited(file, video_reel_service.MAX_VIDEO_BYTES)
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded video is empty.")
    ctype = video_reel_service.detect_video_type(data)
    if ctype is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only MP4 or WebM videos are accepted.")

    media = MediaFile(
        seller_id=seller.id,
        content_type=ctype,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        storage_provider="postgres",
        original_filename=(file.filename or "")[:255] or None,
        data=data,
    )
    db.add(media)
    await db.commit()
    return {"id": str(media.id), "url": f"/api/v1/media/{media.id}", "content_type": ctype, "size_bytes": len(data)}


@router.post("/reels", response_model=ReelResponse, status_code=status.HTTP_201_CREATED, summary="Publish a product discovery reel (seller)")
async def create_video_reel(
    payload: ReelCreateRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> ReelResponse:
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if seller is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Seller account required.")
    reel = await video_reel_service.create_reel(
        db,
        seller=seller,
        product_id=payload.product_id,
        title=payload.title,
        caption=payload.caption,
        video_url=payload.video_url,
        thumbnail_url=payload.thumbnail_url,
        duration_seconds=payload.duration_seconds,
    )
    return _serialize_reel(reel)


@router.get("/reels", response_model=List[ReelResponse], summary="List public approved product video reels")
async def list_video_reels(
    product_id: Optional[uuid.UUID] = Query(None),
    city: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> List[ReelResponse]:
    reels = await video_reel_service.list_public_reels(db, product_id=product_id, city=city, limit=limit, offset=offset)
    return [_serialize_reel(r) for r in reels]


@router.post("/reels/{reel_id}/view", response_model=ReelResponse, summary="Increment reel view count")
async def view_video_reel(reel_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> ReelResponse:
    reel = await video_reel_service.increment_view(db, reel_id)
    return _serialize_reel(reel)


@router.patch(
    "/admin/reels/{reel_id}/moderate",
    response_model=ReelResponse,
    dependencies=[Depends(require_roles("admin"))],
    summary="Moderate a video reel (admin)",
)
async def moderate_video_reel(
    reel_id: uuid.UUID,
    payload: ReelModerateRequest,
    db: AsyncSession = Depends(get_db),
) -> ReelResponse:
    reel = await video_reel_service.moderate_reel(
        db,
        reel_id=reel_id,
        moderation_status=payload.moderation_status,
        reason=payload.reason,
    )
    return _serialize_reel(reel)


# ---------------------------------------------------------------------------
# Payment Protection / Escrow Foundation
# ---------------------------------------------------------------------------


class ProtectionEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    from_status: Optional[str] = None
    to_status: str
    reason: Optional[str] = None
    created_at: Optional[datetime] = None


class PaymentProtectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    protection_status: str
    protected_amount_paisa: int
    custody_mode: str
    provider_reference: Optional[str] = None
    released_at: Optional[datetime] = None
    refunded_at: Optional[datetime] = None
    events: List[ProtectionEventOut] = []


class ProtectionTransitionRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


@router.get("/payment-protection/orders/{order_id}", response_model=PaymentProtectionOut, summary="Get order payment protection status")
async def get_order_payment_protection(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> PaymentProtectionOut:
    order = await db.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    is_admin = any(r.name == "admin" for r in current_user.roles)
    if not is_admin and order.buyer_id != current_user.id and (seller is None or order.seller_id != seller.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized.")
    record = await payment_protection_service.get_or_create_record(db, order, actor_id=current_user.id)
    return PaymentProtectionOut.model_validate(record)


@router.post(
    "/admin/payment-protection/orders/{order_id}/release",
    response_model=PaymentProtectionOut,
    dependencies=[Depends(require_roles("admin"))],
    summary="Release held payment protection milestone (admin)",
)
async def release_payment_protection(
    order_id: uuid.UUID,
    payload: ProtectionTransitionRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> PaymentProtectionOut:
    record = await payment_protection_service.transition_protection(
        db,
        order_id=order_id,
        target_status="released_to_seller",
        actor_id=current_user.id,
        reason=payload.reason,
    )
    return PaymentProtectionOut.model_validate(record)


@router.post(
    "/admin/payment-protection/orders/{order_id}/refund",
    response_model=PaymentProtectionOut,
    dependencies=[Depends(require_roles("admin"))],
    summary="Mark held payment protection refunded to buyer (admin)",
)
async def refund_payment_protection(
    order_id: uuid.UUID,
    payload: ProtectionTransitionRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> PaymentProtectionOut:
    record = await payment_protection_service.transition_protection(
        db,
        order_id=order_id,
        target_status="refunded_to_buyer",
        actor_id=current_user.id,
        reason=payload.reason,
    )
    return PaymentProtectionOut.model_validate(record)


# ---------------------------------------------------------------------------
# Image Search Local Vector Indexing
# ---------------------------------------------------------------------------


@router.post(
    "/search/image/index/{product_id}",
    summary="Index a product photo vector for local visual similarity search (seller/admin)",
)
async def index_product_image_for_search(
    product_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    product = await db.scalar(select(Product).where(Product.id == product_id))
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    is_admin = any(r.name == "admin" for r in current_user.roles)
    if not is_admin and (seller is None or product.seller_id != seller.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to index this product.")
    raw = await read_upload_limited(file, settings.MAX_SEARCH_IMAGE_BYTES)
    ok = await image_search_service.index_product_image_vector(db, product_id, raw)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Could not extract visual features from image.")
    return {"status": "indexed", "product_id": str(product_id)}
