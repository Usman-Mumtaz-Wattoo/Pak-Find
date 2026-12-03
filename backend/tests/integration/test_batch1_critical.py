"""Batch 1 — critical security and financial integrity (real PostgreSQL, no mocks).

Each test reproduces a finding from the consolidated audit register (C-1 … C-7, H-10, H-12)
and asserts the secure behaviour.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import text

from app.core.config import Settings
from app.core.security import create_refresh_token
from app.services import auth_service

from .conftest import SHIPPING, create_product, deliver

pytestmark = pytest.mark.integration


# ---------------------------------------------------------------- C-7 token types
async def test_c7_refresh_token_cannot_authenticate(api, world):
    w = await world()
    refresh = create_refresh_token(subject=w["buyer"].id)
    r = await api.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {refresh}"})
    assert r.status_code == 401


async def test_c7_password_reset_token_cannot_authenticate(api, world):
    w = await world()
    tok = auth_service.generate_password_reset_token(uuid.UUID(w["buyer"].id))
    r = await api.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401


async def test_c7_email_verification_token_cannot_authenticate(api, world):
    w = await world()
    tok = auth_service.generate_verification_token(uuid.UUID(w["buyer"].id))
    r = await api.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401


async def test_c7_tokens_unusable_after_logout(api, world):
    await world()
    r = await api.post("/api/v1/auth/login", json={"email": "buyer@test.pk", "password": "Str0ngPass!"})
    access, refresh, csrf = (r.cookies.get(k) for k in ("access_token", "refresh_token", "csrf_token"))
    r = await api.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    api.cookies.clear()
    for tok in (access, refresh):
        assert (await api.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"})).status_code == 401


async def test_c7_access_token_still_works(api, world):
    w = await world()
    assert (await api.get("/api/v1/auth/me", headers=w["buyer"].headers)).status_code == 200


# ---------------------------------------------------------------- C-2 bargain acceptance
async def _session(api, w, offer=150000, variant=None):
    p = await create_product(api, w["seller"], w["category_id"], price=200000, variants=variant)
    body = {"product_id": p["id"], "offered_price_paisa": offer}
    if variant:
        body["variant_id"] = p["variants"][0]["id"]
    r = await api.post("/api/v1/bargains", headers=w["buyer"].headers, json=body)
    assert r.status_code == 201, r.text
    return p, r.json()


async def test_c2_buyer_cannot_accept_own_offer(api, world):
    w = await world()
    _, s = await _session(api, w, offer=1)
    r = await api.post(f"/api/v1/bargains/{s['id']}/respond", headers=w["buyer"].headers, json={"action": "accept"})
    assert r.status_code == 403


async def test_c2_seller_cannot_accept_own_counter(api, world):
    w = await world()
    _, s = await _session(api, w)
    r = await api.post(
        f"/api/v1/bargains/{s['id']}/respond",
        headers=w["seller"].headers,
        json={"action": "counter", "counter_price_paisa": 190000},
    )
    assert r.status_code == 200, r.text
    r = await api.post(f"/api/v1/bargains/{s['id']}/respond", headers=w["seller"].headers, json={"action": "accept"})
    assert r.status_code == 403


async def test_c2_counterparties_can_accept(api, world):
    w = await world()
    _, s = await _session(api, w)
    r = await api.post(f"/api/v1/bargains/{s['id']}/respond", headers=w["seller"].headers, json={"action": "accept"})
    assert r.status_code == 200 and r.json()["final_agreed_price_paisa"] == 150000

    _, s2 = await _session(api, w)
    await api.post(
        f"/api/v1/bargains/{s2['id']}/respond",
        headers=w["seller"].headers,
        json={"action": "counter", "counter_price_paisa": 180000},
    )
    r = await api.post(f"/api/v1/bargains/{s2['id']}/respond", headers=w["buyer"].headers, json={"action": "accept"})
    assert r.status_code == 200 and r.json()["final_agreed_price_paisa"] == 180000


async def test_c2_buyer_cannot_counter_own_offer_twice_in_a_row(api, world):
    w = await world()
    _, s = await _session(api, w)
    r = await api.post(
        f"/api/v1/bargains/{s['id']}/respond",
        headers=w["buyer"].headers,
        json={"action": "counter", "counter_price_paisa": 140000},
    )
    assert r.status_code == 403


# ---------------------------------------------------------------- C-3 bargain reuse / expiry / quantity
async def _accepted(api, w, offer=150000):
    p, s = await _session(api, w, offer=offer)
    r = await api.post(f"/api/v1/bargains/{s['id']}/respond", headers=w["seller"].headers, json={"action": "accept"})
    assert r.status_code == 200
    return p, s


async def test_c3_bargain_consumed_after_checkout(api, world, db_maker):
    w = await world()
    p, s = await _accepted(api, w)
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    r = await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING)
    assert r.status_code == 201 and r.json()[0]["subtotal_paisa"] == 150000
    async with db_maker() as db:
        status = (await db.execute(text("SELECT status FROM bargain_sessions WHERE id=:i"), {"i": s["id"]})).scalar()
    assert status == "used"
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    cart = (await api.get("/api/v1/cart", headers=w["buyer"].headers)).json()
    assert cart["items"][0]["unit_price_paisa"] == 200000


async def test_c3_expired_bargain_not_applied(api, world, db_maker):
    w = await world()
    p, s = await _accepted(api, w)
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    async with db_maker() as db:
        await db.execute(text("UPDATE bargain_sessions SET expires_at = now() - interval '1 hour'"))
        await db.commit()
    cart = (await api.get("/api/v1/cart", headers=w["buyer"].headers)).json()
    assert cart["items"][0]["unit_price_paisa"] == 200000
    r = await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING)
    assert r.status_code == 201 and r.json()[0]["subtotal_paisa"] == 200000


async def test_c3_bargain_price_limited_to_one_unit(api, world):
    w = await world()
    p, _ = await _accepted(api, w)
    r = await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"], "quantity": 2})
    assert r.status_code == 400  # bargained price covers one unit
    r = await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"], "quantity": 1000})
    assert r.status_code == 422  # Batch 7: per-request quantity bound
    r = await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    assert r.status_code == 201
    r = await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    assert r.status_code == 400


# ---------------------------------------------------------------- C-6 concurrency
async def test_c6_last_unit_cannot_be_sold_twice(api, world, db_maker):
    w = await world()
    p = await create_product(
        api, w["seller"], w["category_id"], price=1000,
        variants=[{"sku": "LAST-1", "title": "One", "price_paisa": 1000, "stock_quantity": 1}],
    )
    vid = p["variants"][0]["id"]
    for b in (w["buyer"], w["buyer2"]):
        r = await api.post("/api/v1/cart", headers=b.headers, json={"product_id": p["id"], "variant_id": vid})
        assert r.status_code == 201
    results = await asyncio.gather(
        api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING),
        api.post("/api/v1/orders/checkout", headers=w["buyer2"].headers, json=SHIPPING),
    )
    assert sorted(r.status_code for r in results) == [201, 400]
    async with db_maker() as db:
        stock = (await db.execute(text("SELECT stock_quantity FROM product_variants WHERE sku='LAST-1'"))).scalar()
        items = (await db.execute(text("SELECT count(*) FROM order_items"))).scalar()
    assert stock == 0 and items == 1


async def test_c6_failed_checkout_leaves_cart_and_stock_untouched(api, world, db_maker):
    w = await world()
    p = await create_product(
        api, w["seller"], w["category_id"], price=1000,
        variants=[
            {"sku": "A-1", "title": "A", "price_paisa": 1000, "stock_quantity": 5},
            {"sku": "B-1", "title": "B", "price_paisa": 1000, "stock_quantity": 1},
        ],
    )
    a, b = p["variants"][0]["id"], p["variants"][1]["id"]
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"], "variant_id": a, "quantity": 2})
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"], "variant_id": b})
    async with db_maker() as db:
        await db.execute(text("UPDATE product_variants SET stock_quantity=0 WHERE sku='B-1'"))
        await db.commit()
    r = await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING)
    assert r.status_code == 400
    async with db_maker() as db:
        a_stock = (await db.execute(text("SELECT stock_quantity FROM product_variants WHERE sku='A-1'"))).scalar()
        orders = (await db.execute(text("SELECT count(*) FROM orders"))).scalar()
    assert a_stock == 5 and orders == 0
    assert len((await api.get("/api/v1/cart", headers=w["buyer"].headers)).json()["items"]) == 2


# ---------------------------------------------------------------- C-1 payments
async def _order(api, w, buyer=None):
    buyer = buyer or w["buyer"]
    p = await create_product(api, w["seller"], w["category_id"])
    await api.post("/api/v1/cart", headers=buyer.headers, json={"product_id": p["id"]})
    r = await api.post("/api/v1/orders/checkout", headers=buyer.headers, json=SHIPPING)
    assert r.status_code == 201, r.text
    return r.json()[0]


async def test_c1_unsigned_webhook_cannot_mark_order_paid(api, world):
    w = await world()
    o = await _order(api, w)
    r = await api.post(
        "/api/v1/payments/verify",
        json={"order_id": o["id"], "payment_gateway": "jazzcash", "gateway_transaction_id": "FAKE", "status": "completed"},
    )
    assert r.status_code == 501  # no signed provider integration exists
    orders = (await api.get("/api/v1/orders/buyer", headers=w["buyer"].headers)).json()
    assert orders[0]["status"] == "pending_payment"


async def test_c1_unconfigured_online_gateway_is_rejected(api, world):
    w = await world()
    o = await _order(api, w)
    for gw in ("card", "jazzcash", "easypaisa"):
        r = await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": gw})
        assert r.status_code == 400, gw
    r = await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    assert r.status_code == 201


async def test_c1_cannot_pay_someone_elses_order(api, world):
    w = await world()
    o = await _order(api, w)
    r = await api.post("/api/v1/payments/initiate", headers=w["buyer2"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    assert r.status_code == 404  # existence of other buyers' orders is not revealed


# ---------------------------------------------------------------- C-4 / H-10 order state machine
async def _status(api, actor, oid, status):
    return await api.patch(f"/api/v1/orders/{oid}/status", headers=actor.headers, json={"status": status})


async def test_c4_invalid_transitions_rejected(api, world):
    w = await world()
    o = await _order(api, w)
    assert (await _status(api, w["seller"], o["id"], "delivered")).status_code == 400   # skip ahead
    assert (await _status(api, w["seller"], o["id"], "shipped")).status_code == 400
    assert (await _status(api, w["seller"], o["id"], "cancelled")).status_code == 200
    assert (await _status(api, w["seller"], o["id"], "processing")).status_code == 400  # terminal
    assert (await _status(api, w["seller"], o["id"], "delivered")).status_code == 400


async def test_c4_happy_path_and_history(api, world, db_maker):
    w = await world()
    o = await _order(api, w)
    await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    await deliver(api, w["seller"], w["buyer"], o["id"])
    async with db_maker() as db:
        hist = (await db.execute(text(
            "SELECT from_status, to_status FROM order_status_history WHERE order_id=:o ORDER BY created_at, id"
        ), {"o": o["id"]})).all()
        delivered_at = (await db.execute(text("SELECT delivered_at FROM orders WHERE id=:o"), {"o": o["id"]})).scalar()
    assert [h[1] for h in hist][-4:] == ["processing", "shipped", "out_for_delivery", "delivered"]
    assert delivered_at is not None


async def test_c4_buyer_cannot_set_fulfilment_status_but_can_cancel_early(api, world):
    w = await world()
    o = await _order(api, w)
    assert (await _status(api, w["buyer"], o["id"], "processing")).status_code == 403
    r = await api.post(f"/api/v1/orders/{o['id']}/cancel", headers=w["buyer"].headers)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    r = await api.post(f"/api/v1/orders/{o['id']}/cancel", headers=w["buyer2"].headers)
    assert r.status_code == 404  # other buyers cannot see the order


async def test_c4_buyer_cannot_cancel_after_shipping(api, world):
    w = await world()
    o = await _order(api, w)
    await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    await _status(api, w["seller"], o["id"], "processing")
    await _status(api, w["seller"], o["id"], "shipped")
    r = await api.post(f"/api/v1/orders/{o['id']}/cancel", headers=w["buyer"].headers)
    assert r.status_code == 400


async def test_h10_cancel_restores_variant_stock(api, world, db_maker):
    w = await world()
    p = await create_product(
        api, w["seller"], w["category_id"],
        variants=[{"sku": "KUR-M", "title": "M", "price_paisa": 300000, "stock_quantity": 3}],
    )
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"], "variant_id": p["variants"][0]["id"], "quantity": 2})
    o = (await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING)).json()[0]
    async with db_maker() as db:
        assert (await db.execute(text("SELECT stock_quantity FROM product_variants WHERE sku='KUR-M'"))).scalar() == 1
    assert (await _status(api, w["seller"], o["id"], "cancelled")).status_code == 200
    async with db_maker() as db:
        assert (await db.execute(text("SELECT stock_quantity FROM product_variants WHERE sku='KUR-M'"))).scalar() == 3


# ---------------------------------------------------------------- C-5 payouts
async def _age_commissions(db_maker, days):
    async with db_maker() as db:
        await db.execute(text("UPDATE platform_commissions SET created_at = now() - make_interval(days => :d)"), {"d": days})
        await db.execute(text("UPDATE orders SET delivered_at = now() - make_interval(days => :d) WHERE delivered_at IS NOT NULL"), {"d": days})
        await db.commit()


async def test_c5_undelivered_order_never_paid_out(api, world, db_maker):
    w = await world()
    o = await _order(api, w)
    await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    await _age_commissions(db_maker, 30)
    r = await api.post(f"/api/v1/admin/settlements/process/{w['store']['id']}", headers=w["admin"].headers)
    assert r.status_code == 400


async def test_c5_cancelled_order_never_paid_out(api, world, db_maker):
    w = await world()
    o = await _order(api, w)
    await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    await _status(api, w["seller"], o["id"], "cancelled")
    await _age_commissions(db_maker, 30)
    r = await api.post(f"/api/v1/admin/settlements/process/{w['store']['id']}", headers=w["admin"].headers)
    assert r.status_code == 400


async def test_c5_cod_order_is_never_paid_out_even_after_collection(api, world, db_maker):
    """COD cash is held by the seller, so PakFind never owes a payout for it."""
    w = await world()
    o = await _order(api, w)
    await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    await deliver(api, w["seller"], w["buyer"], o["id"])
    r = await api.post(
        f"/api/v1/orders/{o['id']}/cod-collection",
        headers=w["seller"].headers,
        json={"amount_paisa": o["total_amount_paisa"]},
    )
    assert r.status_code == 200, r.text
    await _age_commissions(db_maker, 30)
    r = await api.post(f"/api/v1/admin/settlements/process/{w['store']['id']}", headers=w["admin"].headers)
    assert r.status_code == 400


async def test_c5_platform_held_funds_wait_for_dispute_window(api, world, db_maker):
    """Eligibility rule for funds PakFind actually holds (online payments, not yet integrated).

    The commission row is inserted directly because no online gateway can be used yet.
    """
    w = await world()
    o = await _order(api, w)
    await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    await deliver(api, w["seller"], w["buyer"], o["id"])
    async with db_maker() as db:
        await db.execute(text(
            "INSERT INTO platform_commissions (id, order_id, seller_id, gross_amount_paisa, commission_rate, "
            "commission_amount_paisa, net_seller_amount_paisa, status) "
            "VALUES (gen_random_uuid(), :o, :s, 100000, '0.05', 5000, 95000, 'pending')"
        ), {"o": o["id"], "s": w["store"]["id"]})
        await db.execute(text("UPDATE orders SET payment_status='unverified' WHERE id=:o"), {"o": o["id"]})
        await db.commit()
    await _age_commissions(db_maker, 8)
    r = await api.post(f"/api/v1/admin/settlements/process/{w['store']['id']}", headers=w["admin"].headers)
    assert r.status_code == 400  # payment not evidenced as received
    async with db_maker() as db:
        await db.execute(text("UPDATE orders SET payment_status='collected', delivered_at=now() WHERE id=:o"), {"o": o["id"]})
        await db.commit()
    r = await api.post(f"/api/v1/admin/settlements/process/{w['store']['id']}", headers=w["admin"].headers)
    assert r.status_code == 400  # window still open
    await _age_commissions(db_maker, 8)
    r = await api.post(f"/api/v1/admin/settlements/process/{w['store']['id']}", headers=w["admin"].headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["total_payout_paisa"] == 95000
    assert body["status"] == "pending_transfer"  # no money has actually moved
    assert body["processed_at"] is None


# ---------------------------------------------------------------- H-12 config guard
def test_h12_production_refuses_default_secrets():
    with pytest.raises(ValueError):
        Settings(ENVIRONMENT="production", _env_file=None)


def test_h12_production_accepts_real_secrets():
    s = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="x" * 48,
        CSRF_SECRET_KEY="y" * 48,
        COOKIE_SECURE=True,
        # Batch 6: production also needs a real e-mail setting and an https frontend URL.
        EMAIL_BACKEND="disabled",
        FRONTEND_BASE_URL="https://pakfind.pk",
        SMS_BACKEND="disabled",  # Batch 9
        _env_file=None,
    )
    assert s.ENVIRONMENT == "production"


def test_h12_development_keeps_defaults():
    assert Settings(ENVIRONMENT="development", _env_file=None).SECRET_KEY
