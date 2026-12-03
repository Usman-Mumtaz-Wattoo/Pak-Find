"""COD payment status separated from order status (owner decision 2026-11-10). Real PostgreSQL."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from .conftest import SHIPPING, create_product, deliver, register

pytestmark = pytest.mark.integration


async def _cod_order(api, w, buyer=None, quantity=1):
    buyer = buyer or w["buyer"]
    p = await create_product(
        api, w["seller"], w["category_id"], price=100000,
        variants=[{"sku": f"SKU-{buyer.email[:5]}", "title": "Std", "price_paisa": 100000, "stock_quantity": 10}],
    )
    await api.post("/api/v1/cart", headers=buyer.headers, json={"product_id": p["id"], "variant_id": p["variants"][0]["id"], "quantity": quantity})
    o = (await api.post("/api/v1/orders/checkout", headers=buyer.headers, json=SHIPPING)).json()[0]
    r = await api.post("/api/v1/payments/initiate", headers=buyer.headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    assert r.status_code == 201, r.text
    return o, r.json()


async def _status(api, actor, oid, status):
    return await api.patch(f"/api/v1/orders/{oid}/status", headers=actor.headers, json={"status": status})


async def _get(api, actor, oid):
    return [o for o in (await api.get("/api/v1/orders/buyer", headers=actor.headers)).json() if o["id"] == oid][0]


async def _collect(api, actor, o, **extra):
    body = {"amount_paisa": o["total_amount_paisa"], **extra}
    return await api.post(f"/api/v1/orders/{o['id']}/cod-collection", headers=actor.headers, json=body)


async def _scalar(db_maker, sql, **params):
    async with db_maker() as db:
        return (await db.execute(text(sql), params)).scalar()


async def test_choosing_cod_confirms_order_but_records_no_payment(api, world, db_maker):
    w = await world()
    o, tx = await _cod_order(api, w)
    assert tx["status"] == "pending"
    order = await _get(api, w["buyer"], o["id"])
    assert order["status"] == "confirmed"
    assert order["payment_method"] == "cod" and order["payment_status"] == "pending"
    assert order["payment_collected_at"] is None
    assert await _scalar(db_maker, "SELECT count(*) FROM platform_commissions") == 0


async def test_fulfilment_never_marks_cod_paid(api, world):
    w = await world()
    o, _ = await _cod_order(api, w)
    assert (await _status(api, w["seller"], o["id"], "processing")).status_code == 200
    assert (await _get(api, w["buyer"], o["id"]))["payment_status"] == "pending"
    assert (await _status(api, w["seller"], o["id"], "shipped")).status_code == 200
    assert (await _get(api, w["buyer"], o["id"]))["payment_status"] == "pending"
    assert (await _status(api, w["seller"], o["id"], "out_for_delivery")).status_code == 200
    otp = (await api.post(f"/api/v1/orders/{o['id']}/delivery-otp", headers=w["buyer"].headers)).json()["otp"]
    await api.post(f"/api/v1/orders/{o['id']}/confirm-delivery", headers=w["seller"].headers, json={"otp": otp})
    order = await _get(api, w["buyer"], o["id"])
    assert order["status"] == "delivered" and order["payment_status"] == "pending"


async def test_seller_records_collection_after_confirmed_delivery(api, world, db_maker):
    w = await world()
    o, _ = await _cod_order(api, w)
    await _status(api, w["seller"], o["id"], "processing")
    assert (await _collect(api, w["seller"], o)).status_code == 400  # not delivered
    await _status(api, w["seller"], o["id"], "shipped")
    assert (await _collect(api, w["seller"], o)).status_code == 400  # shipped is not enough
    await _status(api, w["seller"], o["id"], "out_for_delivery")
    assert (await _collect(api, w["seller"], o)).status_code == 400  # out for delivery is not enough
    otp = (await api.post(f"/api/v1/orders/{o['id']}/delivery-otp", headers=w["buyer"].headers)).json()["otp"]
    await api.post(f"/api/v1/orders/{o['id']}/confirm-delivery", headers=w["seller"].headers, json={"otp": otp})
    r = await _collect(api, w["seller"], o, note="Collected by rider")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["payment_status"] == "collected" and body["payment_collected_at"] is not None
    assert body["status"] == "delivered"
    assert await _scalar(db_maker, "SELECT recorded_by_role FROM cod_collections WHERE order_id=:o", o=o["id"]) == "seller"
    assert await _scalar(
        db_maker,
        "SELECT c.method FROM cod_collections k JOIN delivery_confirmations c ON c.id = k.delivery_confirmation_id "
        "WHERE k.order_id=:o",
        o=o["id"],
    ) == "buyer_otp"
    assert await _scalar(db_maker, "SELECT status FROM payment_transactions WHERE order_id=:o", o=o["id"]) == "collected"
    assert await _scalar(db_maker, "SELECT status FROM platform_commissions WHERE order_id=:o", o=o["id"]) == "receivable"


async def test_collection_rules(api, world):
    w = await world()
    o, _ = await _cod_order(api, w)
    await deliver(api, w["seller"], w["buyer"], o["id"])
    assert (await _collect(api, w["buyer"], o)).status_code == 403
    other = await register(api, "other-seller@test.pk", "seller")
    assert (await _collect(api, other, o)).status_code == 403
    r = await api.post(f"/api/v1/orders/{o['id']}/cod-collection", headers=w["seller"].headers, json={"amount_paisa": 1})
    assert r.status_code == 400  # partial / wrong amount
    future = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    assert (await _collect(api, w["seller"], o, collected_at=future)).status_code == 400
    assert (await _collect(api, w["admin"], o)).status_code == 200  # admin may record
    assert (await _collect(api, w["seller"], o)).status_code == 409  # only once


async def test_collection_rejected_for_unconfirmed_or_cancelled_orders(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    o = (await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING)).json()[0]
    assert (await _collect(api, w["seller"], o)).status_code == 400  # no payment method chosen
    o2, _ = await _cod_order(api, w, buyer=w["buyer2"])
    await api.post(f"/api/v1/orders/{o2['id']}/cancel", headers=w["buyer2"].headers)
    assert (await _collect(api, w["seller"], o2)).status_code == 409


async def test_cancelling_cod_order_voids_payment(api, world, db_maker):
    w = await world()
    o, _ = await _cod_order(api, w)
    r = await api.post(f"/api/v1/orders/{o['id']}/cancel", headers=w["buyer"].headers)
    assert r.status_code == 200
    assert r.json()["status"] == "cancelled" and r.json()["payment_status"] == "voided"
    assert await _scalar(db_maker, "SELECT status FROM payment_transactions WHERE order_id=:o", o=o["id"]) == "voided"


async def test_confirmed_but_unshipped_cod_order_cannot_be_disputed(api, world):
    w = await world()
    o, _ = await _cod_order(api, w)
    r = await api.post("/api/v1/disputes", headers=w["buyer"].headers,
                       json={"order_id": o["id"], "reason": "item_not_received", "description": "Nothing arrived yet"})
    assert r.status_code == 400


async def test_refund_resolution_never_claims_money_moved(api, world, db_maker):
    w = await world()
    o, _ = await _cod_order(api, w)
    await deliver(api, w["seller"], w["buyer"], o["id"])
    await _collect(api, w["seller"], o)
    r = await api.post("/api/v1/disputes", headers=w["buyer"].headers,
                       json={"order_id": o["id"], "reason": "damaged_item", "description": "Pot arrived broken"})
    assert r.status_code == 201, r.text
    assert await _scalar(db_maker, "SELECT status FROM platform_commissions WHERE order_id=:o", o=o["id"]) == "disputed"
    r = await api.post(f"/api/v1/admin/disputes/{r.json()['id']}/resolve", headers=w["admin"].headers,
                       json={"resolution_action": "refund_buyer", "resolution_notes": "Photos confirm damage"})
    assert r.status_code == 200, r.text
    order = await _get(api, w["buyer"], o["id"])
    assert order["status"] == "cancelled" and order["payment_status"] == "refund_due"
    assert await _scalar(db_maker, "SELECT count(*) FROM payment_transactions WHERE status='refunded'") == 0
    assert await _scalar(db_maker, "SELECT status FROM platform_commissions WHERE order_id=:o", o=o["id"]) == "cancelled"
    assert await _scalar(
        db_maker, "SELECT count(*) FROM order_status_history WHERE order_id=:o AND to_status='cancelled'", o=o["id"]
    ) == 1


async def test_seller_wins_dispute_commission_returns_to_receivable(api, world, db_maker):
    w = await world()
    o, _ = await _cod_order(api, w)
    await deliver(api, w["seller"], w["buyer"], o["id"])
    await _collect(api, w["seller"], o)
    d = (await api.post("/api/v1/disputes", headers=w["buyer"].headers,
                        json={"order_id": o["id"], "reason": "not_as_described", "description": "Colour looked different"})).json()
    r = await api.post(f"/api/v1/admin/disputes/{d['id']}/resolve", headers=w["admin"].headers,
                       json={"resolution_action": "payout_seller", "resolution_notes": "Matches listing photos"})
    assert r.status_code == 200
    assert await _scalar(db_maker, "SELECT status FROM platform_commissions WHERE order_id=:o", o=o["id"]) == "receivable"
    assert (await _get(api, w["buyer"], o["id"]))["payment_status"] == "collected"


async def test_platform_held_but_undelivered_funds_never_paid_out(api, world, db_maker):
    """Rule check for funds PakFind would hold via an online provider (row inserted directly)."""
    w = await world()
    o, _ = await _cod_order(api, w)
    async with db_maker() as db:
        await db.execute(text(
            "INSERT INTO platform_commissions (id, order_id, seller_id, gross_amount_paisa, commission_rate, "
            "commission_amount_paisa, net_seller_amount_paisa, status, created_at, updated_at) "
            "VALUES (gen_random_uuid(), :o, :s, 100000, '0.05', 5000, 95000, 'pending', "
            "now() - interval '30 days', now())"
        ), {"o": o["id"], "s": w["store"]["id"]})
        await db.commit()
    r = await api.post(f"/api/v1/admin/settlements/process/{w['store']['id']}", headers=w["admin"].headers)
    assert r.status_code == 400
