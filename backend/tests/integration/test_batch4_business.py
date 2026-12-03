"""Batch 4 — owner decisions D-OTP and D-Brand (real PostgreSQL)."""

from __future__ import annotations

import asyncio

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


async def _status(api, actor, oid, status):
    return await api.patch(f"/api/v1/orders/{oid}/status", headers=actor.headers, json={"status": status})


async def _cod_order(api, w, buyer=None, body=None):
    buyer = buyer or w["buyer"]
    p = await create_product(api, w["seller"], w["category_id"])
    assert (await api.post("/api/v1/cart", headers=buyer.headers, json={"product_id": p["id"]})).status_code == 201
    r = await api.post("/api/v1/orders/checkout", headers=buyer.headers, json=body or SHIPPING)
    assert r.status_code == 201, r.text
    o = r.json()[0]
    r = await api.post("/api/v1/payments/initiate", headers=buyer.headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    assert r.status_code == 201, r.text
    return o


async def _otp(api, buyer, o):
    return await api.post(f"/api/v1/orders/{o['id']}/delivery-otp", headers=buyer.headers)


async def _confirm(api, actor, o, code):
    return await api.post(f"/api/v1/orders/{o['id']}/confirm-delivery", headers=actor.headers, json={"otp": code})


def _wrong(code: str) -> str:
    return "000000" if code != "000000" else "111111"


# ============================================================ D-OTP
async def test_dotp_code_only_from_out_for_delivery(api, world):
    w = await world()
    o = await _cod_order(api, w)
    for step in ("processing", "shipped"):
        assert (await _status(api, w["seller"], o["id"], step)).status_code == 200
        assert (await _otp(api, w["buyer"], o)).status_code == 400
    assert (await _status(api, w["seller"], o["id"], "out_for_delivery")).status_code == 200
    r = await _otp(api, w["buyer"], o)
    assert r.status_code == 201
    titles = [n["title"] for n in (await api.get("/api/v1/notifications", headers=w["buyer"].headers)).json()]
    assert "Order out_for_delivery" in titles


async def test_dotp_seller_cannot_confirm_at_shipped_even_with_old_code(api, world, db_maker):
    """Codes issued under the old trigger were revoked by the migration; none can be created at 'shipped' now."""
    w = await world()
    o = await _cod_order(api, w)
    await deliver(api, w["seller"], w["buyer"], o["id"], through="shipped")
    r = await _confirm(api, w["seller"], o, "123456")
    assert r.status_code == 400 and "out for delivery" in r.json()["detail"]


async def test_dotp_status_order_is_enforced(api, world):
    w = await world()
    o = await _cod_order(api, w)
    await _status(api, w["seller"], o["id"], "processing")
    assert (await _status(api, w["seller"], o["id"], "out_for_delivery")).status_code == 400  # skip shipped
    assert (await _status(api, w["seller"], o["id"], "ready_for_pickup")).status_code == 400  # delivery order
    assert (await _status(api, w["seller"], o["id"], "shipped")).status_code == 200
    assert (await _status(api, w["seller"], o["id"], "cancelled")).status_code == 400
    assert (await _status(api, w["seller"], o["id"], "out_for_delivery")).status_code == 200
    assert (await _status(api, w["seller"], o["id"], "cancelled")).status_code == 400
    assert (await _status(api, w["buyer"], o["id"], "delivered")).status_code == 403


async def test_dotp_pickup_uses_ready_for_pickup(api, world):
    w = await world()
    await api.patch("/api/v1/sellers/me", headers=w["seller"].headers, json={
        "pickup_enabled": True, "pickup_address": "Shop 12, Main Boulevard, Gulberg III"})
    o = await _cod_order(api, w, body={"fulfilment_method": "pickup", "contact_phone": "03001234567"})
    await _status(api, w["seller"], o["id"], "processing")
    assert (await _status(api, w["seller"], o["id"], "shipped")).status_code == 400
    assert (await _otp(api, w["buyer"], o)).status_code == 400
    assert (await _status(api, w["seller"], o["id"], "ready_for_pickup")).status_code == 200
    code = (await _otp(api, w["buyer"], o)).json()["otp"]
    assert (await _confirm(api, w["seller"], o, code)).status_code == 200


async def test_dotp_only_buyer_can_view_and_admin_never_sees_code(api, world):
    w = await world()
    o = await _cod_order(api, w)
    await deliver(api, w["seller"], w["buyer"], o["id"], through="out_for_delivery")
    for actor in (w["seller"], w["buyer2"], w["admin"]):
        assert (await _otp(api, actor, o)).status_code == 404
    code = (await _otp(api, w["buyer"], o)).json()["otp"]
    r = await api.get(f"/api/v1/admin/orders/{o['id']}/delivery-otps", headers=w["admin"].headers)
    assert r.status_code == 200
    assert code not in r.text and "code_hash" not in r.text
    assert (await api.get(f"/api/v1/admin/orders/{o['id']}/delivery-otps", headers=w["seller"].headers)).status_code == 403


async def test_dotp_resend_revokes_and_every_issue_is_logged(api, world, db_maker):
    w = await world()
    o = await _cod_order(api, w)
    await deliver(api, w["seller"], w["buyer"], o["id"], through="out_for_delivery")
    first = (await _otp(api, w["buyer"], o)).json()["otp"]
    second = first
    for _ in range(5):
        second = (await _otp(api, w["buyer"], o)).json()["otp"]
        if second != first:
            break
    assert second != first
    assert (await _confirm(api, w["seller"], o, first)).status_code == 400
    history = (await api.get(f"/api/v1/admin/orders/{o['id']}/delivery-otps", headers=w["admin"].headers)).json()
    assert history[0]["issue_reason"] == "initial" and history[0]["revoked_reason"] == "resend"
    assert all(h["issue_reason"] == "buyer_resend" for h in history[1:])
    issued = await _scalar(db_maker, "SELECT count(*) FROM audit_logs WHERE action='delivery_otp.issue'")
    assert issued == len(history)


async def test_dotp_ttl_is_24_hours(api, world, db_maker):
    w = await world()
    o = await _cod_order(api, w)
    await deliver(api, w["seller"], w["buyer"], o["id"], through="out_for_delivery")
    await _otp(api, w["buyer"], o)
    hours = await _scalar(
        db_maker, "SELECT round(extract(epoch FROM expires_at - created_at) / 3600) FROM delivery_otps WHERE order_id=:o",
        o=o["id"],
    )
    assert int(hours) == 24


async def test_dotp_expired_code_cannot_be_used(api, world, db_maker):
    w = await world()
    o = await _cod_order(api, w)
    await deliver(api, w["seller"], w["buyer"], o["id"], through="out_for_delivery")
    code = (await _otp(api, w["buyer"], o)).json()["otp"]
    await _exec(db_maker, "UPDATE delivery_otps SET expires_at = now() - interval '1 second' WHERE order_id=:o", o=o["id"])
    assert (await _confirm(api, w["seller"], o, code)).status_code == 400
    assert (await _confirm(api, w["seller"], o, code)).status_code == 400
    assert await _scalar(db_maker, "SELECT revoked_reason FROM delivery_otps WHERE order_id=:o", o=o["id"]) == "expired"
    # An expired code is not a block: the buyer may request a fresh one.
    assert (await _otp(api, w["buyer"], o)).status_code == 201


async def test_dotp_five_wrong_attempts_block_until_admin_reissue(api, world, db_maker):
    w = await world()
    o = await _cod_order(api, w)
    await deliver(api, w["seller"], w["buyer"], o["id"], through="out_for_delivery")
    code = (await _otp(api, w["buyer"], o)).json()["otp"]
    for i in range(5):
        r = await _confirm(api, w["seller"], o, _wrong(code))
        assert r.status_code == 400
    assert "blocked" in r.json()["detail"]
    assert (await _confirm(api, w["seller"], o, code)).status_code == 400  # the right code no longer works
    r = await _otp(api, w["buyer"], o)
    assert r.status_code == 409 and "support" in r.json()["detail"]

    url = f"/api/v1/admin/orders/{o['id']}/delivery-otp/reissue"
    assert (await api.post(url, headers=w["seller"].headers, json={"reason": "Seller wants a new code"})).status_code == 403
    assert (await api.post(url, headers=w["admin"].headers, json={"reason": "short"})).status_code == 422
    r = await api.post(url, headers=w["admin"].headers, json={"reason": "Buyer verified by phone; ticket 77"})
    assert r.status_code == 200 and "otp" not in r.json()
    assert (await api.post(url, headers=w["admin"].headers, json={"reason": "Second reissue attempt"})).status_code == 409

    new = await _otp(api, w["buyer"], o)
    assert new.status_code == 201
    assert (await _confirm(api, w["seller"], o, new.json()["otp"])).status_code == 200
    reasons = await _scalar(
        db_maker,
        "SELECT string_agg(issue_reason || ':' || coalesce(revoked_reason, '-'), ',' ORDER BY created_at) "
        "FROM delivery_otps WHERE order_id=:o",
        o=o["id"],
    )
    assert reasons == "initial:max_attempts,after_admin_reissue:-"
    audited = await _scalar(
        db_maker, "SELECT details->>'reason' FROM audit_logs WHERE action='delivery_otp.reissue_authorized'"
    )
    assert audited == "Buyer verified by phone; ticket 77"


async def test_dotp_reissue_requires_a_blocked_code(api, world):
    w = await world()
    o = await _cod_order(api, w)
    url = f"/api/v1/admin/orders/{o['id']}/delivery-otp/reissue"
    body = {"reason": "Buyer asked for a new code"}
    assert (await api.post(url, headers=w["admin"].headers, json=body)).status_code == 400  # not out for delivery
    await deliver(api, w["seller"], w["buyer"], o["id"], through="out_for_delivery")
    await _otp(api, w["buyer"], o)
    assert (await api.post(url, headers=w["admin"].headers, json=body)).status_code == 409


async def test_dotp_concurrent_wrong_attempts_never_exceed_limit(api, world, db_maker):
    w = await world()
    o = await _cod_order(api, w)
    await deliver(api, w["seller"], w["buyer"], o["id"], through="out_for_delivery")
    code = (await _otp(api, w["buyer"], o)).json()["otp"]
    await asyncio.gather(*[_confirm(api, w["seller"], o, _wrong(code)) for _ in range(8)])
    attempts = await _scalar(db_maker, "SELECT failed_attempts FROM delivery_otps WHERE order_id=:o", o=o["id"])
    assert attempts == 5
    assert await _scalar(db_maker, "SELECT status FROM orders WHERE id=:o", o=o["id"]) == "out_for_delivery"


async def test_dotp_concurrent_correct_confirmations_deliver_once(api, world, db_maker):
    w = await world()
    o = await _cod_order(api, w)
    await deliver(api, w["seller"], w["buyer"], o["id"], through="out_for_delivery")
    code = (await _otp(api, w["buyer"], o)).json()["otp"]
    results = await asyncio.gather(*[_confirm(api, w["seller"], o, code) for _ in range(4)])
    assert sorted(r.status_code for r in results) == [200, 400, 400, 400]
    assert await _scalar(db_maker, "SELECT count(*) FROM delivery_confirmations WHERE order_id=:o", o=o["id"]) == 1


async def test_dotp_admin_override_from_out_for_delivery(api, world, db_maker):
    w = await world()
    o = await _cod_order(api, w)
    await deliver(api, w["seller"], w["buyer"], o["id"], through="out_for_delivery")
    await _otp(api, w["buyer"], o)
    r = await api.post(f"/api/v1/admin/orders/{o['id']}/delivery-override", headers=w["admin"].headers,
                       json={"reason": "Courier signed receipt reviewed"})
    assert r.status_code == 200 and r.json()["status"] == "delivered"
    assert await _scalar(db_maker, "SELECT revoked_reason FROM delivery_otps WHERE order_id=:o", o=o["id"]) == "admin_override"
    assert await _scalar(db_maker, "SELECT count(*) FROM audit_logs WHERE action='order.delivery_override'") == 1


# ============================================================ D-Brand
async def _verified_brand(api, w, name="Khaadi"):
    brand = w["brands"][name]
    r = await api.patch(f"/api/v1/brands/{brand['id']}", headers=w["admin"].headers, json={"is_verified": True})
    assert r.status_code == 200, r.text
    return brand


async def test_dbrand_only_approved_brands_and_verified_sellers(api, world, db_maker):
    w = await world()
    unapproved = w["brands"]["Khaadi"]
    body = {"category_id": w["category_id"], "title": "Lawn Suit", "description": "Genuine", "base_price_paisa": 500000,
            "stock_quantity": 2, "brand_id": unapproved["id"]}
    r = await api.post("/api/v1/products", headers=w["seller"].headers, json=body)
    assert r.status_code == 404 and "approved brand catalogue" in r.json()["detail"]
    brand = await _verified_brand(api, w)
    r = await api.post("/api/v1/products", headers=w["seller"].headers, json=body)
    assert r.status_code == 201, r.text

    # An unverified seller cannot tag, even with an approved brand.
    other = await register(api, "new@test.pk", "seller")
    await api.post("/api/v1/sellers/onboard", headers=other.headers, json={
        "business_name": "New Shop", "city": "Lahore", "primary_area": "DHA"})
    r = await api.post("/api/v1/products", headers=other.headers, json={**body, "title": "Lawn Suit 2"})
    assert r.status_code == 403

    # Updating to an unapproved/inactive brand is rejected too.
    await _exec(db_maker, "UPDATE brands SET is_active=false WHERE id=:b", b=brand["id"])
    p = await create_product(api, w["seller"], w["category_id"], title="Plain Kurta")
    r = await api.patch(f"/api/v1/products/{p['id']}", headers=w["seller"].headers, json={"brand_id": brand["id"]})
    assert r.status_code == 404


async def test_dbrand_responses_show_seller_and_disclaimer(api, world):
    w = await world()
    brand = await _verified_brand(api, w)
    p = await create_product(api, w["seller"], w["category_id"], title="Khaadi Lawn 3pc", brand_id=brand["id"])
    assert p["seller"]["business_name"] == "Lahore Crafts"
    assert p["brand_tag"]["relationship"] == "independent_reseller"
    assert "Not an official Khaadi store" in p["brand_tag"]["disclaimer"]
    assert "Lahore Crafts" in p["brand_tag"]["disclaimer"]

    public = (await api.get(f"/api/v1/products/public/{p['slug']}")).json()
    assert public["seller"]["business_name"] == "Lahore Crafts" and public["brand_tag"]["brand_name"] == "Khaadi"

    search = (await api.get("/api/v1/search/products", params={"query": "Khaadi"})).json()
    item = next(i for i in search["items"] if i["id"] == p["id"])
    assert item["seller_name"] == "Lahore Crafts" and item["listing_type"] == "local_shop"
    assert item["brand_relationship"] == "independent_reseller" and "Not an official" in item["brand_disclaimer"]

    plain = await create_product(api, w["seller"], w["category_id"], title="No brand pot")
    assert plain["brand_tag"] is None and plain["seller"]["slug"] == w["store"]["slug"]


async def test_dbrand_report_and_admin_review_actions(api, world, db_maker):
    w = await world()
    brand = await _verified_brand(api, w)
    p = await create_product(api, w["seller"], w["category_id"], title="Khaadi Lawn", brand_id=brand["id"])
    url = f"/api/v1/products/{p['id']}/reports"
    body = {"reason": "counterfeit", "details": "Stitching and label do not match the original"}

    assert (await api.post(url, headers=w["seller"].headers, json=body)).status_code == 400  # own product
    assert (await api.post(url, json=body)).status_code == 401
    assert (await api.post(url, headers=w["buyer"].headers, json={**body, "details": "bad"})).status_code == 422
    r = await api.post(url, headers=w["buyer"].headers, json=body)
    assert r.status_code == 201, r.text
    report = r.json()
    assert report["brand_id_at_report"] == brand["id"] and report["status"] == "open"
    assert (await api.post(url, headers=w["buyer"].headers, json=body)).status_code == 409  # duplicate open report
    r2 = (await api.post(url, headers=w["buyer2"].headers, json={**body, "reason": "misleading_brand"})).json()

    assert (await api.get("/api/v1/admin/product-reports", headers=w["buyer"].headers)).status_code == 403
    queue = (await api.get("/api/v1/admin/product-reports", headers=w["admin"].headers)).json()
    assert {q["id"] for q in queue} == {report["id"], r2["id"]}

    review = f"/api/v1/admin/product-reports/{report['id']}/review"
    note = {"action": "remove_brand_tag", "note": "Seller could not show purchase invoices"}
    assert (await api.post(review, headers=w["seller"].headers, json=note)).status_code == 403
    r = await api.post(review, headers=w["admin"].headers, json=note)
    assert r.status_code == 200 and r.json()["status"] == "actioned"
    assert (await api.post(review, headers=w["admin"].headers, json=note)).status_code == 409  # already reviewed
    assert await _scalar(db_maker, "SELECT brand_id FROM products WHERE id=:p", p=p["id"]) is None
    titles = [n["title"] for n in (await api.get("/api/v1/notifications", headers=w["seller"].headers)).json()]
    assert "Product reviewed after a report" in titles

    # Second report: the tag is already gone, so unpublish instead.
    review2 = f"/api/v1/admin/product-reports/{r2['id']}/review"
    assert (await api.post(review2, headers=w["admin"].headers, json=note)).status_code == 409
    r = await api.post(review2, headers=w["admin"].headers, json={"action": "unpublish", "note": "Repeat complaint upheld"})
    assert r.status_code == 200
    assert (await api.get(f"/api/v1/products/public/{p['slug']}")).status_code == 404
    assert await _scalar(db_maker, "SELECT count(*) FROM products WHERE id=:p", p=p["id"]) == 1  # not deleted
    actions = await _scalar(
        db_maker, "SELECT string_agg(details->>'action', ',' ORDER BY created_at) FROM audit_logs WHERE action='product_report.review'"
    )
    assert actions == "remove_brand_tag,unpublish"


async def test_dbrand_dismissed_report_changes_nothing(api, world, db_maker):
    w = await world()
    brand = await _verified_brand(api, w)
    p = await create_product(api, w["seller"], w["category_id"], title="Khaadi Shirt", brand_id=brand["id"])
    report = (await api.post(f"/api/v1/products/{p['id']}/reports", headers=w["buyer"].headers,
                             json={"reason": "counterfeit", "details": "Looks different from the shop"})).json()
    r = await api.post(f"/api/v1/admin/product-reports/{report['id']}/review", headers=w["admin"].headers,
                       json={"action": "dismiss", "note": "Invoice from authorised distributor checked"})
    assert r.status_code == 200 and r.json()["status"] == "dismissed"
    assert await _scalar(db_maker, "SELECT brand_id::text FROM products WHERE id=:p", p=p["id"]) == brand["id"]
    # After dismissal the same user may report again (new evidence).
    r = await api.post(f"/api/v1/products/{p['id']}/reports", headers=w["buyer"].headers,
                       json={"reason": "counterfeit", "details": "New evidence: serial numbers invalid"})
    assert r.status_code == 201


async def test_dbrand_report_rate_limit(api, world, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "RATE_LIMIT_REPORTS_PER_USER", 1)
    w = await world()
    p1 = await create_product(api, w["seller"], w["category_id"], title="Pot A")
    p2 = await create_product(api, w["seller"], w["category_id"], title="Pot B")
    body = {"reason": "other", "details": "Testing the per-user limit"}
    assert (await api.post(f"/api/v1/products/{p1['id']}/reports", headers=w["buyer"].headers, json=body)).status_code == 201
    assert (await api.post(f"/api/v1/products/{p2['id']}/reports", headers=w["buyer"].headers, json=body)).status_code == 429
