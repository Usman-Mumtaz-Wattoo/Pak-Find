"""Multi-Vendor Order Management REST API Endpoints."""

from __future__ import annotations

import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Page, pagination, get_current_active_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.order import (
    CheckoutRequest,
    CodCollectionRequest,
    ConfirmDeliveryRequest,
    DeliveryOtpResponse,
    OrderResponse,
    OrderStatusUpdateRequest,
)
from app.schemas.settlement import RefundResponse
from app.services import delivery_service, order_service, privacy_service, refund_service, seller_service

router = APIRouter()


@router.post(
    "/checkout",
    response_model=List[OrderResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Checkout shopping cart",
    description="Protected endpoint for authenticated buyers to convert cart items into seller orders with delivery fee computation and inventory reservation.",
)
async def checkout_cart(
    payload: CheckoutRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> List[OrderResponse]:
    """Execute checkout transaction for current user."""
    orders = await order_service.checkout_cart(db, current_user, payload)
    return list(orders)


def _for_viewer(order, viewer: User) -> OrderResponse:
    """Hide the buyer's phone and address from the seller when the order no longer needs them (M-10)."""
    data = OrderResponse.model_validate(order)
    is_admin = any(r.name == "admin" for r in viewer.roles)
    if is_admin or order.buyer_id == viewer.id or privacy_service.seller_may_see_buyer_contact(order):
        return data
    data.contact_phone = privacy_service.mask_phone(data.contact_phone)
    data.shipping_address = None
    data.buyer_contact_hidden = True
    return data


@router.get(
    "/buyer",
    response_model=List[OrderResponse],
    summary="List buyer's order history",
    description="Protected endpoint returning all orders placed by the current authenticated buyer.",
)
async def list_buyer_orders(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[OrderResponse]:
    """Retrieve orders placed by current buyer."""
    orders = await order_service.list_buyer_orders(db, current_user.id, limit=page.limit, offset=page.offset)
    return list(orders)


@router.get(
    "/seller",
    response_model=List[OrderResponse],
    summary="List seller's store orders",
    description="Protected endpoint returning all orders placed for products owned by the authenticated seller storefront.",
)
async def list_seller_orders(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
    page: Page = Depends(pagination),
) -> List[OrderResponse]:
    """Retrieve orders received by authenticated seller."""
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must have an onboarded seller storefront to view incoming orders.",
        )

    orders = await order_service.list_seller_orders(db, seller.id, limit=page.limit, offset=page.offset)
    return [_for_viewer(o, current_user) for o in orders]


@router.patch(
    "/{order_id}/status",
    response_model=OrderResponse,
    summary="Update order fulfillment status",
    description="Store owner or admin advances fulfilment: processing → shipped → out_for_delivery (delivery orders) "
    "or processing → ready_for_pickup (pickup orders), or cancels before dispatch. 'delivered' is set only by "
    "confirm-delivery (buyer code) or an admin override.",
)
async def update_order_status(
    order_id: uuid.UUID,
    payload: OrderStatusUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    """Update order fulfillment status."""
    return _for_viewer(await order_service.update_order_status(db, current_user, order_id, payload), current_user)


@router.post(
    "/{order_id}/cancel",
    response_model=OrderResponse,
    summary="Cancel my order (buyer)",
    description="Buyer cancels their own order while it is still 'pending_payment', 'confirmed' or 'paid' "
    "(before the seller starts processing). Reserved stock is restored.",
)
async def cancel_order(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    """Buyer-initiated cancellation."""
    return await order_service.cancel_order_as_buyer(db, current_user, order_id)


@router.post(
    "/{order_id}/cod-collection",
    response_model=OrderResponse,
    summary="Record cash collected on delivery (seller/admin)",
    description="Records that the buyer paid cash for a Cash-on-Delivery order. Allowed once, for the full "
    "order total, after delivery has been confirmed. This is the only action that marks a COD order's "
    "payment_status as 'collected'. It does not record any remittance to the seller or to PakFind.",
)
async def record_cod_collection(
    order_id: uuid.UUID,
    payload: CodCollectionRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    """Record cash collection for a COD order."""
    return _for_viewer(await order_service.record_cod_collection(db, current_user, order_id, payload), current_user)


@router.post(
    "/{order_id}/delivery-otp",
    response_model=DeliveryOtpResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Get a delivery code (buyer)",
    description="Buyer-only. Available once the order is 'out_for_delivery' (or 'ready_for_pickup'). Issues a "
    "one-time 6-digit code valid for 24 hours; calling again (resend) invalidates earlier codes. After 5 wrong "
    "entries the code is blocked and only an admin-authorised reissue allows a new one. Share it only at "
    "handover. The code is shown here only; it is not sent by SMS.",
)
async def issue_delivery_otp(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> DeliveryOtpResponse:
    code, expires_at = await delivery_service.issue_delivery_otp(db, current_user, order_id)
    return DeliveryOtpResponse(otp=code, expires_at=expires_at)


@router.post(
    "/{order_id}/confirm-delivery",
    response_model=OrderResponse,
    summary="Confirm delivery with the buyer's code (seller)",
    description="Seller-only. A correct, unexpired, unused code moves the order to 'delivered'. "
    "Wrong codes count as failed attempts; the code is blocked after the configured maximum.",
)
async def confirm_delivery(
    order_id: uuid.UUID,
    payload: ConfirmDeliveryRequest,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    return _for_viewer(await delivery_service.confirm_delivery_with_otp(db, current_user, order_id, payload.otp), current_user)


@router.get(
    "/{order_id}/refunds",
    response_model=List[RefundResponse],
    summary="Refunds for an order (buyer, seller or admin)",
)
async def order_refunds(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> List[RefundResponse]:
    order = await order_service.get_order_by_id(db, order_id)
    is_admin = any(r.name == "admin" for r in current_user.roles)
    is_seller = order.seller is not None and order.seller.user_id == current_user.id
    if not (is_admin or is_seller or order.buyer_id == current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Order {order_id} not found.")
    return await refund_service.list_refunds(db, order_id=order_id)


@router.get(
    "/{order_id}",
    response_model=OrderResponse,
    summary="Order details (buyer, seller or admin)",
    description="The seller sees the buyer's phone and address only while the order needs them.",
)
async def get_order(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    order = await order_service.get_order_by_id(db, order_id)
    is_admin = any(r.name == "admin" for r in current_user.roles)
    is_seller = order.seller is not None and order.seller.user_id == current_user.id
    if not (is_admin or is_seller or order.buyer_id == current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Order {order_id} not found.")
    return _for_viewer(order, current_user)
