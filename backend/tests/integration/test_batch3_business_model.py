"""Batch 3 — owner decisions D-8, delivery proof, D-1, inventory review, D-5/D-7 (real PostgreSQL)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from .conftest import SHIPPING, create_product, deliver, register

pytestmark = pytest.mark.integration


async def _scalar(db_maker, sql, **params):
    async with db_maker() as db:
        return (await db.execute(text(sql), params)).scalar()


async def _exec(db_maker, sql, **params):
    async with db_maker() as db:
        await db.execute(text(sql), params)
        await db.commit()


async def _cart_checkout(api, buyer, product, body=None):
    r = await api.post("/api/v1/cart", headers=buyer.headers, json={"product_id": product["id"]})
    assert r.status_code == 201, r.text
    return await api.post("/api/v1/orders/checkout", headers=buyer.headers, json=body or SHIPPING)


async def _cod(api, buyer, order):
    r = await api.post("/api/v1/payments/initiate", headers=buyer.headers, json={"order_id": order["id"], "payment_gateway": "cod"})
    assert r.status_code == 201, r.text


# ============================================================ D-8 delivery coverage and pickup
async def test_d8_uncovered_area_rejected_nothing_created(api, world, db_maker):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], stock=3)
    r = await _cart_checkout(api, w["buyer"], p, {**SHIPPING, "shipping_city": "Karachi", "shipping_area": "Clifton"})
    assert r.status_code == 400 and "does not deliver" in r.json()["detail"]
    assert await _scalar(db_maker, "SELECT count(*) FROM orders") == 0
    assert await _scalar(db_maker, "SELECT stock_quantity FROM product_variants WHERE product_id=:p", p=p["id"]) == 3
    assert len((await api.get("/api/v1/cart", headers=w["buyer"].headers)).json()["items"]) == 1


async def test_d8_zone_match_ignores_case_and_spaces_and_charges_zone_fee(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    r = await _cart_checkout(api, w["buyer"], p, {**SHIPPING, "shipping_city": "  lahore ", "shipping_area": "GULBERG"})
    assert r.status_code == 201, r.text
    assert r.json()[0]["delivery_fee_paisa"] == 20000 and r.json()[0]["fulfilment_method"] == "delivery"


async def test_d8_wildcards_do_not_match_zones(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    r = await _cart_checkout(api, w["buyer"], p, {**SHIPPING, "shipping_city": "La%", "shipping_area": "%%"})
    assert r.status_code == 400


async def test_d8_delivery_requires_address(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    r = await _cart_checkout(api, w["buyer"], p, {"fulfilment_method": "delivery", "contact_phone": "03001234567"})
    assert r.status_code == 422


async def test_d8_pickup_only_when_seller_enabled_it_with_address(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    pickup = {"fulfilment_method": "pickup", "contact_phone": "03001234567"}
    assert (await _cart_checkout(api, w["buyer"], p, pickup)).status_code == 400  # pickup not enabled
    S = w["seller"].headers
    assert (await api.patch("/api/v1/sellers/me", headers=S, json={"pickup_enabled": True})).status_code == 422
    r = await api.patch("/api/v1/sellers/me", headers=S, json={
        "pickup_enabled": True, "pickup_address": "Shop 12, Main Boulevard, Gulberg III", "pickup_instructions": "10am-8pm"})
    assert r.status_code == 200, r.text
    public = (await api.get(f"/api/v1/sellers/{w['store']['slug']}")).json()
    assert public["pickup_enabled"] is True and "Gulberg III" in public["pickup_address"]
    r = await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=pickup)
    assert r.status_code == 201, r.text
    order = r.json()[0]
    assert order["fulfilment_method"] == "pickup" and order["delivery_fee_paisa"] == 0
    assert order["shipping_address"] is None and order["shipping_city"] is None


async def test_d8_onboarding_validation(api, world):
    await world()
    other = await register(api, "shop2@test.pk", "seller")
    base = {"business_name": "Second Shop", "city": "Lahore", "primary_area": "DHA"}
    r = await api.post("/api/v1/sellers/onboard", headers=other.headers, json={**base, "pickup_enabled": True})
    assert r.status_code == 422
    zones = [{"city": "Lahore", "area_name": "DHA"}, {"city": " lahore", "area_name": "dha "}]
    r = await api.post("/api/v1/sellers/onboard", headers=other.headers, json={**base, "delivery_zones": zones})
    assert r.status_code == 422


async def test_d8_multi_seller_cart_fails_if_any_seller_cannot_deliver(api, world, db_maker, make_admin):
    w = await world()
    other = await register(api, "karachi@test.pk", "seller")
    store2 = (await api.post("/api/v1/sellers/onboard", headers=other.headers, json={
        "business_name": "Karachi Store", "city": "Karachi", "primary_area": "Saddar",
        "delivery_zones": [{"city": "Karachi", "area_name": "Saddar", "delivery_fee_paisa": 15000}]})).json()
    await api.patch(f"/api/v1/admin/sellers/{store2['id']}/verify", headers=w["admin"].headers, json={"status": "verified"})
    p1 = await create_product(api, w["seller"], w["category_id"], title="Lahore item")
    p2 = await create_product(api, other, w["category_id"], title="Karachi item")
    for p in (p1, p2):
        assert (await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})).status_code == 201
    r = await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING)
    assert r.status_code == 400
    assert await _scalar(db_maker, "SELECT count(*) FROM orders") == 0


# ============================================================ Delivery proof (buyer OTP)
async def _shipped_cod_order(api, w, buyer=None):
    buyer = buyer or w["buyer"]
    p = await create_product(api, w["seller"], w["category_id"], title=f"Item {uuid.uuid4().hex[:6]}")
    o = (await _cart_checkout(api, buyer, p)).json()[0]
    await _cod(api, buyer, o)
    await deliver(api, w["seller"], buyer, o["id"], through="out_for_delivery")
    return o


async def _otp(api, buyer, o):
    return await api.post(f"/api/v1/orders/{o['id']}/delivery-otp", headers=buyer.headers)


async def _confirm(api, actor, o, code):
    return await api.post(f"/api/v1/orders/{o['id']}/confirm-delivery", headers=actor.headers, json={"otp": code})


async def test_otp_status_change_to_delivered_is_not_allowed_directly(api, world):
    w = await world()
    o = await _shipped_cod_order(api, w)
    for actor in (w["seller"], w["admin"]):
        r = await api.patch(f"/api/v1/orders/{o['id']}/status", headers=actor.headers, json={"status": "delivered"})
        assert r.status_code == 400


async def test_otp_only_buyer_gets_code_and_only_after_shipping(api, world, db_maker):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    o = (await _cart_checkout(api, w["buyer"], p)).json()[0]
    await _cod(api, w["buyer"], o)
    assert (await _otp(api, w["buyer"], o)).status_code == 400  # not shipped yet
    await deliver(api, w["seller"], w["buyer"], o["id"], through="shipped")
    assert (await _otp(api, w["buyer"], o)).status_code == 400  # D-OTP: shipped is not enough
    await api.patch(f"/api/v1/orders/{o['id']}/status", headers=w["seller"].headers, json={"status": "out_for_delivery"})
    assert (await _otp(api, w["seller"], o)).status_code == 404
    assert (await _otp(api, w["buyer2"], o)).status_code == 404
    r = await _otp(api, w["buyer"], o)
    assert r.status_code == 201 and re.fullmatch(r"\d{6}", r.json()["otp"])
    stored = await _scalar(db_maker, "SELECT code_hash FROM delivery_otps WHERE order_id=:o", o=o["id"])
    assert stored != r.json()["otp"] and re.fullmatch(r"[0-9a-f]{64}", stored)


async def test_otp_confirmation_success_and_no_reuse(api, world, db_maker):
    w = await world()
    o = await _shipped_cod_order(api, w)
    code = (await _otp(api, w["buyer"], o)).json()["otp"]
    other_seller = await register(api, "intruder@test.pk", "seller")
    assert (await _confirm(api, w["buyer"], o, code)).status_code == 403
    assert (await _confirm(api, other_seller, o, code)).status_code == 403
    r = await _confirm(api, w["seller"], o, code)
    assert r.status_code == 200 and r.json()["status"] == "delivered" and r.json()["delivered_at"]
    assert (await _confirm(api, w["seller"], o, code)).status_code == 400  # already delivered / used
    assert await _scalar(db_maker, "SELECT method FROM delivery_confirmations WHERE order_id=:o", o=o["id"]) == "buyer_otp"
    assert await _scalar(db_maker, "SELECT used_at IS NOT NULL FROM delivery_otps WHERE order_id=:o", o=o["id"]) is True


async def test_otp_wrong_attempts_block_the_code(api, world):
    w = await world()
    o = await _shipped_cod_order(api, w)
    code = (await _otp(api, w["buyer"], o)).json()["otp"]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert (await _confirm(api, w["seller"], o, wrong)).status_code == 400
    r = await _confirm(api, w["seller"], o, code)
    assert r.status_code == 400 and "No active delivery code" in r.json()["detail"]
    # D-OTP (Batch 4): a blocked code cannot be replaced by the buyer alone.
    assert (await _otp(api, w["buyer"], o)).status_code == 409
    r = await api.post(f"/api/v1/admin/orders/{o['id']}/delivery-otp/reissue", headers=w["admin"].headers,
                       json={"reason": "Buyer verified by phone, rider typo"})
    assert r.status_code == 200, r.text
    new_code = (await _otp(api, w["buyer"], o)).json()["otp"]
    assert (await _confirm(api, w["seller"], o, new_code)).status_code == 200


async def test_otp_expired_code_rejected(api, world, db_maker):
    w = await world()
    o = await _shipped_cod_order(api, w)
    code = (await _otp(api, w["buyer"], o)).json()["otp"]
    await _exec(db_maker, "UPDATE delivery_otps SET expires_at = now() - interval '1 minute' WHERE order_id=:o", o=o["id"])
    r = await _confirm(api, w["seller"], o, code)
    assert r.status_code == 400 and "expired" in r.json()["detail"]


async def test_otp_new_code_revokes_old(api, world):
    w = await world()
    o = await _shipped_cod_order(api, w)
    old = (await _otp(api, w["buyer"], o)).json()["otp"]
    new = old
    for _ in range(5):  # a repeat of the same 6 digits is possible (1 in 10^6); resend until different
        new = (await _otp(api, w["buyer"], o)).json()["otp"]
        if new != old:
            break
    assert new != old
    assert (await _confirm(api, w["seller"], o, old)).status_code == 400
    assert (await _confirm(api, w["seller"], o, new)).status_code == 200


async def test_otp_malformed_code_rejected(api, world):
    w = await world()
    o = await _shipped_cod_order(api, w)
    await _otp(api, w["buyer"], o)
    assert (await _confirm(api, w["seller"], o, "12ab")).status_code == 422


async def test_admin_override_is_audited(api, world, db_maker):
    w = await world()
    o = await _shipped_cod_order(api, w)
    url = f"/api/v1/admin/orders/{o['id']}/delivery-override"
    assert (await api.post(url, headers=w["seller"].headers, json={"reason": "Seller says delivered"})).status_code == 403
    assert (await api.post(url, headers=w["admin"].headers, json={"reason": "short"})).status_code == 422
    r = await api.post(url, headers=w["admin"].headers, json={"reason": "Buyer confirmed by phone call, ticket #42"})
    assert r.status_code == 200 and r.json()["status"] == "delivered"
    row = (await _scalar(db_maker, "SELECT method || '|' || reason FROM delivery_confirmations WHERE order_id=:o", o=o["id"]))
    assert row == "admin_override|Buyer confirmed by phone call, ticket #42"
    note = await _scalar(db_maker, "SELECT note FROM order_status_history WHERE order_id=:o AND to_status='delivered'", o=o["id"])
    assert note.startswith("Admin override:")
    assert (await api.post(url, headers=w["admin"].headers, json={"reason": "Second attempt at override"})).status_code == 409


async def test_legacy_delivered_order_needs_confirmation_before_cash(api, world, db_maker):
    w = await world()
    o = await _shipped_cod_order(api, w)
    await _exec(db_maker, "UPDATE orders SET status='delivered', delivered_at=now() WHERE id=:o", o=o["id"])
    body = {"amount_paisa": o["total_amount_paisa"]}
    assert (await api.post(f"/api/v1/orders/{o['id']}/cod-collection", headers=w["seller"].headers, json=body)).status_code == 400
    r = await api.post(f"/api/v1/admin/orders/{o['id']}/delivery-override", headers=w["admin"].headers,
                       json={"reason": "Delivered before delivery codes existed; rider log checked"})
    assert r.status_code == 200
    assert (await api.post(f"/api/v1/orders/{o['id']}/cod-collection", headers=w["seller"].headers, json=body)).status_code == 200


async def test_pickup_order_uses_the_same_code(api, world):
    w = await world()
    await api.patch("/api/v1/sellers/me", headers=w["seller"].headers, json={
        "pickup_enabled": True, "pickup_address": "Shop 12, Main Boulevard, Gulberg III"})
    p = await create_product(api, w["seller"], w["category_id"])
    o = (await _cart_checkout(api, w["buyer"], p, {"fulfilment_method": "pickup", "contact_phone": "03001234567"})).json()[0]
    await _cod(api, w["buyer"], o)
    await deliver(api, w["seller"], w["buyer"], o["id"], pickup=True)
    orders = (await api.get("/api/v1/orders/buyer", headers=w["buyer"].headers)).json()
    assert orders[0]["status"] == "delivered"


# ============================================================ D-1 commission receivables
async def _collected_order(api, w, buyer=None):
    buyer = buyer or w["buyer"]
    o = await _shipped_cod_order(api, w, buyer)
    code = (await _otp(api, buyer, o)).json()["otp"]
    await _confirm(api, w["seller"], o, code)
    r = await api.post(f"/api/v1/orders/{o['id']}/cod-collection", headers=w["seller"].headers,
                       json={"amount_paisa": o["total_amount_paisa"]})
    assert r.status_code == 200, r.text
    return o


async def _commission(db_maker, order):
    async with db_maker() as db:
        row = (await db.execute(text(
            "SELECT id, commission_amount_paisa, status FROM platform_commissions WHERE order_id=:o"), {"o": order["id"]})).first()
    return str(row[0]), row[1], row[2]


def _payment(ids, amount, **extra):
    return {"commission_ids": ids, "amount_paisa": amount, "payment_method": "bank_transfer",
            "reference": "HBL-TXN-998877", "paid_on": datetime.now(timezone.utc).isoformat(), **extra}


async def test_d1_ledger_and_statement_after_collection(api, world, db_maker):
    w = await world()
    o = await _collected_order(api, w)
    cid, amount, status = await _commission(db_maker, o)
    assert status == "receivable" and amount == (o["subtotal_paisa"] * 5) // 100
    ledger = (await api.get("/api/v1/settlements/commission/ledger", headers=w["seller"].headers)).json()
    assert ledger["outstanding_paisa"] == amount and ledger["entries"][0]["kind"] == "commission_accrued"
    start = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    end = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()
    st = await api.get("/api/v1/settlements/commission/statement", headers=w["seller"].headers,
                       params={"period_start": start, "period_end": end})
    assert st.status_code == 200
    assert st.json()["accrued_in_period_paisa"] == amount and st.json()["outstanding_at_period_end_paisa"] == amount
    bad = await api.get("/api/v1/settlements/commission/statement", headers=w["seller"].headers,
                        params={"period_start": end, "period_end": start})
    assert bad.status_code == 400
    too_long = await api.get("/api/v1/settlements/commission/statement", headers=w["seller"].headers,
                             params={"period_start": "2025-01-01T00:00:00Z", "period_end": "2026-06-01T00:00:00Z"})
    assert too_long.status_code == 400
    assert (await api.get("/api/v1/settlements/commission/ledger", headers=w["buyer"].headers)).status_code == 404


async def test_d1_recording_payment_never_marks_paid(api, world, db_maker):
    w = await world()
    o = await _collected_order(api, w)
    cid, amount, _ = await _commission(db_maker, o)
    S = w["seller"].headers
    url = "/api/v1/settlements/commission/payments"
    assert (await api.post(url, headers=S, json=_payment([cid], amount + 1))).status_code == 400
    future = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    assert (await api.post(url, headers=S, json=_payment([cid], amount, paid_on=future))).status_code == 400
    assert (await api.post(url, headers=S, json=_payment([str(uuid.uuid4())], amount))).status_code == 404
    r = await api.post(url, headers=S, json=_payment([cid], amount))
    assert r.status_code == 201 and r.json()["status"] == "submitted" and r.json()["commission_ids"] == [cid]
    assert (await _commission(db_maker, o))[2] == "receivable"
    assert (await api.post(url, headers=S, json=_payment([cid], amount))).status_code == 409  # already claimed
    ledger = (await api.get("/api/v1/settlements/commission/ledger", headers=S)).json()
    assert ledger["outstanding_paisa"] == amount and ledger["awaiting_verification_paisa"] == amount


async def test_d1_only_admin_verifies_and_rejection_releases(api, world, db_maker):
    w = await world()
    o1 = await _collected_order(api, w)
    o2 = await _collected_order(api, w, buyer=w["buyer2"])
    c1, a1, _ = await _commission(db_maker, o1)
    c2, a2, _ = await _commission(db_maker, o2)
    S, A = w["seller"].headers, w["admin"].headers
    p1 = (await api.post("/api/v1/settlements/commission/payments", headers=S, json=_payment([c1], a1))).json()
    review = f"/api/v1/admin/commission/payments/{p1['id']}/review"
    assert (await api.post(review, headers=S, json={"decision": "verified", "note": "trust me"})).status_code == 403
    r = await api.post(review, headers=A, json={"decision": "verified", "note": "Matched HBL statement line 14"})
    assert r.status_code == 200 and r.json()["status"] == "verified"
    assert (await _commission(db_maker, o1))[2] == "paid_to_platform"
    assert (await api.post(review, headers=A, json={"decision": "rejected", "note": "changed my mind"})).status_code == 409

    p2 = (await api.post("/api/v1/admin/commission/payments", headers=A,
                         json={**_payment([c2], a2, reference="CASH-RCPT-0042"), "seller_id": w["store"]["id"]})).json()
    assert p2["submitted_by_role"] == "admin"
    r = await api.post(f"/api/v1/admin/commission/payments/{p2['id']}/review", headers=A,
                       json={"decision": "rejected", "note": "No deposit found for this receipt"})
    assert r.status_code == 200 and r.json()["commission_ids"] == [c2]  # claim kept for audit
    assert await _scalar(db_maker, "SELECT commission_payment_id FROM platform_commissions WHERE id=:c", c=c2) is None
    ledger = (await api.get(f"/api/v1/admin/sellers/{w['store']['id']}/commission/ledger", headers=A)).json()
    assert ledger["outstanding_paisa"] == a2
    assert [e["kind"] for e in ledger["entries"]].count("payment_verified") == 1
    listed = (await api.get("/api/v1/admin/commission/payments", headers=A, params={"status": "rejected"})).json()
    assert [p["id"] for p in listed] == [p2["id"]]


async def test_d1_disputed_commission_cannot_be_verified(api, world, db_maker):
    w = await world()
    o = await _collected_order(api, w)
    cid, amount, _ = await _commission(db_maker, o)
    p = (await api.post("/api/v1/settlements/commission/payments", headers=w["seller"].headers, json=_payment([cid], amount))).json()
    r = await api.post("/api/v1/disputes", headers=w["buyer"].headers,
                       json={"order_id": o["id"], "reason": "damaged_item", "description": "Arrived broken in box"})
    assert r.status_code == 201
    r = await api.post(f"/api/v1/admin/commission/payments/{p['id']}/review", headers=w["admin"].headers,
                       json={"decision": "verified", "note": "Matched bank statement"})
    assert r.status_code == 409


async def test_d1_sellers_cannot_claim_each_others_commissions(api, world, db_maker):
    w = await world()
    o = await _collected_order(api, w)
    cid, amount, _ = await _commission(db_maker, o)
    other = await register(api, "other2@test.pk", "seller")
    await api.post("/api/v1/sellers/onboard", headers=other.headers, json={"business_name": "Other", "city": "Lahore", "primary_area": "DHA"})
    r = await api.post("/api/v1/settlements/commission/payments", headers=other.headers, json=_payment([cid], amount))
    assert r.status_code == 404


# ============================================================ Inventory review
async def test_inventory_review_lists_unpurchasable_products(api, world):
    w = await world()
    zero = await create_product(api, w["seller"], w["category_id"], title="No stock yet", stock=None)
    stocked = await create_product(api, w["seller"], w["category_id"], title="In stock", stock=4)
    ids = [p["id"] for p in (await api.get("/api/v1/products/me/inventory-review", headers=w["seller"].headers)).json()]
    assert zero["id"] in ids and stocked["id"] not in ids
    assert (await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": zero["id"]})).status_code == 400
    assert (await api.get("/api/v1/products/me/inventory-review", headers=w["buyer"].headers)).status_code == 403


# ============================================================ D-5 / D-7 brand listings
async def _verified_brand(api, w, name="Khaadi"):
    brand = w["brands"][name]
    r = await api.patch(f"/api/v1/brands/{brand['id']}", headers=w["admin"].headers, json={"is_verified": True})
    assert r.status_code == 200
    return r.json()


def _listing(brand, category_id, **extra):
    return {
        "brand_id": brand["id"], "category_id": category_id, "title": "Lawn 3pc Unstitched",
        "price_paisa": 899000, "external_url": "https://www.khaadi.com/pk/lawn-3pc.html",
        "image_url": "https://www.khaadi.com/media/lawn.jpg",
        "source_type": "official_website", "source_reference": "https://www.khaadi.com/pk/lawn-3pc.html", **extra,
    }


async def test_brand_listing_requires_admin_verified_brand_and_official_url(api, world):
    w = await world()
    A = w["admin"].headers
    brand = w["brands"]["Khaadi"]
    assert (await api.post("/api/v1/admin/brand-listings", headers=A, json=_listing(brand, w["category_id"]))).status_code == 400
    brand = await _verified_brand(api, w)
    assert (await api.post("/api/v1/admin/brand-listings", headers=w["seller"].headers,
                           json=_listing(brand, w["category_id"]))).status_code == 403
    for bad in (
        "http://www.khaadi.com/x",
        "https://khaadi.com.evil.pk/x",
        "https://evilkhaadi.com/x",
        "https://khaadi.com@evil.pk/x",
        "https://khaadi.com:8443/x",
        "javascript:alert(1)",
    ):
        r = await api.post("/api/v1/admin/brand-listings", headers=A, json=_listing(brand, w["category_id"], external_url=bad))
        assert r.status_code == 422, bad
    r = await api.post("/api/v1/admin/brand-listings", headers=A,
                       json=_listing(brand, w["category_id"], source_type="scraped"))
    assert r.status_code == 422
    r = await api.post("/api/v1/admin/brand-listings", headers=A,
                       json=_listing(brand, w["category_id"], external_url="https://shop.khaadi.com/item"))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["listing_type"] == "brand_external" and body["purchase_mode"] == "external_redirect"
    assert body["last_verified_at"] and body["source_type"] == "official_website"


async def test_brand_listing_redirect_click_and_separation_from_checkout(api, world, db_maker):
    w = await world()
    brand = await _verified_brand(api, w)
    listing = (await api.post("/api/v1/admin/brand-listings", headers=w["admin"].headers,
                              json=_listing(brand, w["category_id"]))).json()
    found = (await api.get("/api/v1/brand-listings", params={"query": "lawn"})).json()
    assert found["total"] == 1 and found["items"][0]["visit_url"].endswith(f"/brand-listings/{listing['id']}/visit")
    local = (await api.get("/api/v1/search/products", params={"query": "lawn"})).json()
    # Unified search may surface official brand listings, but never as PakFind-checkout products.
    assert all(
        it["listing_type"] == "official_brand" and it["purchase_mode"] == "external_brand_site"
        for it in local["items"]
    )
    assert not any(it.get("purchase_mode") == "pakfind_checkout" for it in local["items"])
    only_local = (await api.get("/api/v1/search/products", params={"query": "lawn", "listing_type": "local_shop"})).json()
    assert only_local["total"] == 0
    r = await api.get(f"/api/v1/brand-listings/{listing['id']}/visit", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "https://www.khaadi.com/pk/lawn-3pc.html"
    assert await _scalar(db_maker, "SELECT count(*) FROM brand_listing_clicks WHERE listing_id=:l", l=listing["id"]) == 1
    B = w["buyer"].headers
    assert (await api.post("/api/v1/cart", headers=B, json={"product_id": listing["id"]})).status_code == 404
    assert (await api.post("/api/v1/bargains", headers=B, json={"product_id": listing["id"], "offered_price_paisa": 100})).status_code == 404
    r = await api.post("/api/v1/enquiries", headers=B, json={"product_id": listing["id"], "subject": "Price", "initial_message": "Discount?"})
    assert r.status_code == 404


async def test_local_search_results_are_labelled(api, world):
    w = await world()
    await create_product(api, w["seller"], w["category_id"], title="Handmade Rug")
    item = (await api.get("/api/v1/search/products", params={"query": "rug"})).json()["items"][0]
    assert item["listing_type"] == "local_shop" and item["purchase_mode"] == "pakfind_checkout"


async def test_brand_listing_hidden_when_inactive_or_brand_unverified(api, world):
    w = await world()
    A = w["admin"].headers
    brand = await _verified_brand(api, w)
    listing = (await api.post("/api/v1/admin/brand-listings", headers=A, json=_listing(brand, w["category_id"], price_paisa=None))).json()
    assert listing["price_paisa"] is None
    assert (await api.get(f"/api/v1/brand-listings/{listing['slug']}")).status_code == 200
    await api.patch(f"/api/v1/brands/{brand['id']}", headers=A, json={"is_verified": False})
    assert (await api.get(f"/api/v1/brand-listings/{listing['slug']}")).status_code == 404
    assert (await api.get(f"/api/v1/brand-listings/{listing['id']}/visit", follow_redirects=False)).status_code == 404
    await api.patch(f"/api/v1/brands/{brand['id']}", headers=A, json={"is_verified": True})
    r = await api.patch(f"/api/v1/admin/brand-listings/{listing['id']}", headers=A, json={"is_active": False})
    assert r.status_code == 200
    assert (await api.get("/api/v1/brand-listings")).json()["total"] == 0


async def test_brand_listing_reverification_updates_timestamp_only_when_asked(api, world):
    w = await world()
    A = w["admin"].headers
    brand = await _verified_brand(api, w)
    listing = (await api.post("/api/v1/admin/brand-listings", headers=A, json=_listing(brand, w["category_id"]))).json()
    r = await api.patch(f"/api/v1/admin/brand-listings/{listing['id']}", headers=A, json={"price_paisa": 950000})
    assert r.json()["last_verified_at"] == listing["last_verified_at"]
    r = await api.patch(f"/api/v1/admin/brand-listings/{listing['id']}", headers=A, json={"mark_verified": True})
    assert r.json()["last_verified_at"] > listing["last_verified_at"]
    r = await api.patch(f"/api/v1/admin/brand-listings/{listing['id']}", headers=A,
                        json={"external_url": "https://not-khaadi.pk/x"})
    assert r.status_code == 422
