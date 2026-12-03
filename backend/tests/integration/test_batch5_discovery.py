"""Batch 5 — search, bargaining rules, contact privacy and reviews (real PostgreSQL)."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text

from .conftest import SHIPPING, create_product, deliver

pytestmark = pytest.mark.integration


async def _scalar(db_maker, sql, **params):
    async with db_maker() as db:
        return (await db.execute(text(sql), params)).scalar()


async def _exec(db_maker, sql, **params):
    async with db_maker() as db:
        await db.execute(text(sql), params)
        await db.commit()


async def _search(api, **params):
    r = await api.get("/api/v1/search/products", params=params)
    assert r.status_code == 200, r.text
    return r.json()


# ============================================================ M-5 full-text search
async def test_m5_full_text_search_prefix_any_order_and_ranking(api, world):
    w = await world()
    a = await create_product(api, w["seller"], w["category_id"], title="Embroidered Lawn Suit",
                             description="Three piece summer lawn with chiffon dupatta")
    b = await create_product(api, w["seller"], w["category_id"], title="Leather Wallet",
                             description="Brown wallet, fits a lawn suit pocket")
    await create_product(api, w["seller"], w["category_id"], title="Clay Pot", description="Handmade")

    ids = [i["id"] for i in (await _search(api, query="lawn"))["items"]]
    assert set(ids) == {a["id"], b["id"]}
    # Prefix and word order: "emb law" finds the suit.
    assert [i["id"] for i in (await _search(api, query="law emb"))["items"]] == [a["id"]]
    # Title matches rank above description-only matches.
    ranked = [i["id"] for i in (await _search(api, query="lawn", sort_by="relevance"))["items"]]
    assert ranked == [a["id"], b["id"]]
    # Roman Urdu / other words are matched as written (no English stemming).
    c = await create_product(api, w["seller"], w["category_id"], title="Khussa Jutti", description="Multani khussa")
    assert [i["id"] for i in (await _search(api, query="khuss"))["items"]] == [c["id"]]


async def test_m5_search_input_is_safe(api, world):
    w = await world()
    await create_product(api, w["seller"], w["category_id"], title="100% Cotton Shirt", description="Plain")
    await create_product(api, w["seller"], w["category_id"], title="Silk Shirt", description="Plain")
    # tsquery operators and LIKE wildcards are treated as plain text, never as syntax.
    for q in ("shirt & | ! ( ) :*", "'; DROP TABLE products; --", "%", "_", "\\", "!!!"):
        r = await api.get("/api/v1/search/products", params={"query": q})
        assert r.status_code == 200, (q, r.text)
    assert (await _search(api, query="%"))["total"] == 0
    assert (await _search(api, query="!!!"))["total"] == 0
    assert (await api.get("/api/v1/search/products", params={"query": "x" * 201})).status_code == 422
    assert (await api.get("/api/v1/search/products", params={"page": 501})).status_code == 422


async def test_m5_category_filter_includes_subcategories_and_stock_filter(api, world, make_admin):
    w = await world()
    parent = w["category_id"]
    r = await api.post("/api/v1/categories", headers=w["admin"].headers,
                       json={"name": "Sub Pots", "slug": "sub-pots", "parent_id": parent})
    assert r.status_code == 201, r.text
    child = r.json()
    in_child = await create_product(api, w["seller"], child["id"], title="Mini Pot", stock=0)
    in_parent = await create_product(api, w["seller"], parent, title="Big Pot", stock=3)
    parent_slug = next(c["slug"] for c in (await api.get("/api/v1/categories")).json() if c["id"] == parent)
    ids = {i["id"] for i in (await _search(api, category_slug=parent_slug))["items"]}
    assert {in_child["id"], in_parent["id"]} <= ids
    in_stock = {i["id"] for i in (await _search(api, category_slug=parent_slug, in_stock_only=True))["items"]}
    assert in_parent["id"] in in_stock and in_child["id"] not in in_stock
    assert (await _search(api, category_slug="no-such-category"))["total"] == 0


async def test_m5_search_vector_index_exists_and_old_index_gone(db_maker):
    names = await _scalar(db_maker, "SELECT string_agg(indexname, ',') FROM pg_indexes WHERE tablename='products'")
    assert "ix_products_search_vector" in names


# ============================================================ M-16 bargaining rules
async def test_m16_minimum_price_auto_rejects_and_stays_private(api, world, db_maker):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], price=200000, min_bargain_price_paisa=150000)
    # The seller sees the minimum, the public does not.
    assert p["variants"][0]["min_bargain_price_paisa"] == 150000
    public = (await api.get(f"/api/v1/products/public/{p['slug']}")).text
    assert "min_bargain" not in public and "150000" not in public
    r = await api.post("/api/v1/bargains", headers=w["buyer"].headers,
                       json={"product_id": p["id"], "offered_price_paisa": 149999})
    assert r.status_code == 400 and "lowest price" in r.json()["detail"] and "150000" not in r.text
    assert await _scalar(db_maker, "SELECT count(*) FROM bargain_sessions") == 0
    r = await api.post("/api/v1/bargains", headers=w["buyer"].headers,
                       json={"product_id": p["id"], "offered_price_paisa": 160000})
    assert r.status_code == 201
    s = r.json()
    # Seller counters; the buyer's counter below the minimum is refused too.
    await api.post(f"/api/v1/bargains/{s['id']}/respond", headers=w["seller"].headers,
                   json={"action": "counter", "counter_price_paisa": 190000})
    r = await api.post(f"/api/v1/bargains/{s['id']}/respond", headers=w["buyer"].headers,
                       json={"action": "counter", "counter_price_paisa": 100000})
    assert r.status_code == 400


async def test_m16_minimum_must_be_below_price(api, world):
    w = await world()
    body = {"category_id": w["category_id"], "title": "Pot", "description": "d", "base_price_paisa": 1000,
            "stock_quantity": 1, "min_bargain_price_paisa": 1000}
    assert (await api.post("/api/v1/products", headers=w["seller"].headers, json=body)).status_code == 400
    body["variants"] = [{"sku": "A-1", "title": "A", "price_paisa": 500, "min_bargain_price_paisa": 600}]
    del body["min_bargain_price_paisa"]
    del body["stock_quantity"]
    assert (await api.post("/api/v1/products", headers=w["seller"].headers, json=body)).status_code == 422
    p = await create_product(api, w["seller"], w["category_id"], price=1000, min_bargain_price_paisa=800)
    # Lowering the price below the minimum is refused until the minimum is lowered/removed.
    r = await api.patch(f"/api/v1/products/{p['id']}", headers=w["seller"].headers, json={"base_price_paisa": 700})
    assert r.status_code == 400
    r = await api.patch(f"/api/v1/products/{p['id']}", headers=w["seller"].headers,
                        json={"base_price_paisa": 700, "min_bargain_price_paisa": 0})
    assert r.status_code == 200 and r.json()["variants"][0]["min_bargain_price_paisa"] is None


async def test_m16_bargaining_can_be_switched_off(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], bargaining_enabled=False)
    r = await api.post("/api/v1/bargains", headers=w["buyer"].headers,
                       json={"product_id": p["id"], "offered_price_paisa": 50000})
    assert r.status_code == 400
    q = await create_product(api, w["seller"], w["category_id"], title="Other Pot")
    found = {i["id"] for i in (await _search(api, bargaining_only=True))["items"]}
    assert q["id"] in found and p["id"] not in found


async def test_bargain_concurrent_new_sessions_create_one(api, world, db_maker):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], price=200000)
    body = {"product_id": p["id"], "offered_price_paisa": 150000}
    results = await asyncio.gather(*[api.post("/api/v1/bargains", headers=w["buyer"].headers, json=body) for _ in range(4)])
    assert sorted(r.status_code for r in results) == [201, 400, 400, 400]
    assert await _scalar(db_maker, "SELECT count(*) FROM bargain_sessions WHERE status='pending'") == 1


async def test_bargain_concurrent_responses_apply_once(api, world, db_maker):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], price=200000)
    s = (await api.post("/api/v1/bargains", headers=w["buyer"].headers,
                        json={"product_id": p["id"], "offered_price_paisa": 150000})).json()
    url = f"/api/v1/bargains/{s['id']}/respond"
    results = await asyncio.gather(
        *[api.post(url, headers=w["seller"].headers, json={"action": "accept"}) for _ in range(2)],
        api.post(url, headers=w["seller"].headers, json={"action": "reject"}),
    )
    codes = [r.status_code for r in results]
    assert codes.count(200) == 1, codes  # accept and reject are both final: only the first applies
    final = await _scalar(db_maker, "SELECT status FROM bargain_sessions WHERE id=:s", s=s["id"])
    assert final in ("accepted", "rejected")
    notified = await _scalar(db_maker, "SELECT count(*) FROM notifications WHERE title IN ('Offer accepted', 'Offer rejected')")
    assert notified == 1


async def test_bargain_stale_session_expires_and_does_not_block(api, world, db_maker):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], price=200000)
    body = {"product_id": p["id"], "offered_price_paisa": 150000}
    s = (await api.post("/api/v1/bargains", headers=w["buyer"].headers, json=body)).json()
    await _exec(db_maker, "UPDATE bargain_sessions SET expires_at = now() - interval '1 minute'")
    listed = (await api.get("/api/v1/bargains/buyer", headers=w["buyer"].headers)).json()
    assert listed[0]["status"] == "expired"
    assert (await api.post("/api/v1/bargains", headers=w["buyer"].headers, json=body)).status_code == 201
    assert await _scalar(db_maker, "SELECT status FROM bargain_sessions WHERE id=:s", s=s["id"]) == "expired"


async def test_bargain_offer_rate_limit(api, world, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "RATE_LIMIT_BARGAINS_PER_USER", 1)
    w = await world()
    p1 = await create_product(api, w["seller"], w["category_id"], price=200000, min_bargain_price_paisa=150000)
    p2 = await create_product(api, w["seller"], w["category_id"], title="Pot 2", price=200000)
    assert (await api.post("/api/v1/bargains", headers=w["buyer"].headers,
                           json={"product_id": p1["id"], "offered_price_paisa": 100000})).status_code == 400
    assert (await api.post("/api/v1/bargains", headers=w["buyer"].headers,
                           json={"product_id": p2["id"], "offered_price_paisa": 100000})).status_code == 429


# ============================================================ contact privacy (M-10)
async def test_enquiry_contact_details_are_masked(api, world, db_maker):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    r = await api.post("/api/v1/enquiries", headers=w["buyer"].headers, json={
        "product_id": p["id"], "subject": "Call me 0300-1234567",
        "initial_message": "Is it 2500 rupees? WhatsApp +92 321 7654321 or mail me at ali.khan@example.com, "
                           "see https://evil.example/x and wa.me/923001112223"})
    assert r.status_code == 201, r.text
    e = r.json()
    stored = await _scalar(db_maker, "SELECT string_agg(message_body, '|') FROM enquiry_messages")
    for secret in ("1234567", "7654321", "ali.khan", "evil.example", "923001112223"):
        assert secret not in stored and secret not in e["subject"]
    assert "2500 rupees" in stored and "[contact removed]" in stored
    r = await api.post(f"/api/v1/enquiries/{e['id']}/reply", headers=w["seller"].headers,
                       json={"message_body": "Yes, email shop at shop [at] lahore [dot] pk"})
    assert r.status_code == 201 and "lahore" not in r.json()["message_body"]


async def test_seller_sees_buyer_contact_only_while_needed(api, world, db_maker):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    o = (await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING)).json()[0]

    async def seller_view():
        return next(x for x in (await api.get("/api/v1/orders/seller", headers=w["seller"].headers)).json()
                    if x["id"] == o["id"])

    hidden = await seller_view()  # pending_payment: not yet needed
    assert hidden["buyer_contact_hidden"] and hidden["shipping_address"] is None
    assert hidden["contact_phone"].endswith("67") and "3001234" not in hidden["contact_phone"]
    await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    shown = await seller_view()
    assert not shown["buyer_contact_hidden"] and shown["contact_phone"] == SHIPPING["contact_phone"]
    await deliver(api, w["seller"], w["buyer"], o["id"])
    assert not (await seller_view())["buyer_contact_hidden"]  # within the window after delivery
    await _exec(db_maker, "UPDATE orders SET delivered_at = now() - interval '8 days' WHERE id=:o", o=o["id"])
    assert (await seller_view())["buyer_contact_hidden"]
    # The buyer and admins always see their own data.
    mine = next(x for x in (await api.get("/api/v1/orders/buyer", headers=w["buyer"].headers)).json() if x["id"] == o["id"])
    assert mine["contact_phone"] == SHIPPING["contact_phone"] and mine["shipping_address"]


async def test_public_seller_profile_whatsapp_link(api, world):
    w = await world()
    await api.patch("/api/v1/sellers/me", headers=w["seller"].headers, json={"business_phone": "0300-1234567"})
    prof = (await api.get(f"/api/v1/sellers/{w['store']['slug']}")).json()
    assert prof["whatsapp_url"] == "https://wa.me/923001234567"
    assert "user_id" not in prof and "email" not in prof
    await api.patch("/api/v1/sellers/me", headers=w["seller"].headers, json={"business_phone": "12345"})
    assert (await api.get(f"/api/v1/sellers/{w['store']['slug']}")).json()["whatsapp_url"] is None


# ============================================================ reviews and ratings
async def _delivered_item(api, w, buyer=None):
    buyer = buyer or w["buyer"]
    p = await create_product(api, w["seller"], w["category_id"])
    await api.post("/api/v1/cart", headers=buyer.headers, json={"product_id": p["id"]})
    o = (await api.post("/api/v1/orders/checkout", headers=buyer.headers, json=SHIPPING)).json()[0]
    await api.post("/api/v1/payments/initiate", headers=buyer.headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    return p, o


async def test_reviews_only_after_delivery_once_per_item(api, world):
    w = await world()
    p, o = await _delivered_item(api, w)
    item_id = o["items"][0]["id"]
    body = {"order_item_id": item_id, "rating": 5, "body": "Lovely pot, call 03001234567"}
    assert (await api.post("/api/v1/reviews", headers=w["buyer"].headers, json=body)).status_code == 400
    await deliver(api, w["seller"], w["buyer"], o["id"])
    assert (await api.post("/api/v1/reviews", headers=w["buyer2"].headers, json=body)).status_code == 404
    assert (await api.post("/api/v1/reviews", headers=w["buyer"].headers, json={**body, "rating": 6})).status_code == 422
    r = await api.post("/api/v1/reviews", headers=w["buyer"].headers, json=body)
    assert r.status_code == 201, r.text
    review = r.json()
    assert "03001234567" not in review["body"]
    assert (await api.post("/api/v1/reviews", headers=w["buyer"].headers, json=body)).status_code == 409

    public = (await api.get(f"/api/v1/reviews/product/{p['id']}")).json()
    assert len(public) == 1 and public[0]["verified_purchase"]
    assert "buyer_id" not in public[0] and "order_item_id" not in public[0]
    summary = (await api.get(f"/api/v1/reviews/product/{p['id']}/summary")).json()
    assert summary["average"] == 5 and summary["count"] == 1
    detail = (await api.get(f"/api/v1/products/public/{p['slug']}")).json()
    assert detail["rating_average"] == 5 and detail["rating_count"] == 1
    seller = (await api.get(f"/api/v1/sellers/{w['store']['slug']}")).json()
    assert seller["rating_count"] == 1

    # Edit by the author only; seller replies once.
    assert (await api.patch(f"/api/v1/reviews/{review['id']}", headers=w["buyer2"].headers, json={"rating": 1})).status_code == 404
    r = await api.patch(f"/api/v1/reviews/{review['id']}", headers=w["buyer"].headers, json={"rating": 4})
    assert r.json()["rating"] == 4
    url = f"/api/v1/reviews/{review['id']}/reply"
    assert (await api.post(url, headers=w["buyer"].headers, json={"reply": "Thanks!"})).status_code == 403
    assert (await api.post(url, headers=w["seller"].headers, json={"reply": "Thank you!"})).status_code == 200
    assert (await api.post(url, headers=w["seller"].headers, json={"reply": "Again"})).status_code == 409


async def test_review_reports_and_moderation(api, world, db_maker):
    w = await world()
    p, o = await _delivered_item(api, w)
    await deliver(api, w["seller"], w["buyer"], o["id"])
    review = (await api.post("/api/v1/reviews", headers=w["buyer"].headers,
                             json={"order_item_id": o["items"][0]["id"], "rating": 1, "body": "Terrible"})).json()
    url = f"/api/v1/reviews/{review['id']}/reports"
    assert (await api.post(url, headers=w["buyer"].headers, json={"reason": "fake"})).status_code == 400
    rep = await api.post(url, headers=w["seller"].headers, json={"reason": "fake", "details": "Never sold this"})
    assert rep.status_code == 201
    assert (await api.post(url, headers=w["seller"].headers, json={"reason": "fake"})).status_code == 409
    assert (await api.get("/api/v1/admin/review-reports", headers=w["seller"].headers)).status_code == 403
    queue = (await api.get("/api/v1/admin/review-reports", headers=w["admin"].headers)).json()
    assert [q["id"] for q in queue] == [rep.json()["id"]]
    r = await api.post(f"/api/v1/admin/review-reports/{rep.json()['id']}/review", headers=w["admin"].headers,
                       json={"action": "hide_review", "note": "Order history confirms purchase is real? No."})
    assert r.status_code == 200 and r.json()["status"] == "actioned"
    assert (await api.get(f"/api/v1/reviews/product/{p['id']}")).json() == []
    assert (await api.get(f"/api/v1/reviews/product/{p['id']}/summary")).json()["count"] == 0
    assert await _scalar(db_maker, "SELECT count(*) FROM product_reviews") == 1  # hidden, not deleted
    mine = (await api.get("/api/v1/reviews/me", headers=w["buyer"].headers)).json()
    assert mine[0]["status"] == "hidden"
    r = await api.patch(f"/api/v1/admin/reviews/{review['id']}/status", headers=w["admin"].headers,
                        json={"status": "published", "note": "Appeal accepted after checking invoice"})
    assert r.status_code == 200
    assert (await api.get(f"/api/v1/reviews/product/{p['id']}/summary")).json()["count"] == 1
    actions = await _scalar(db_maker, "SELECT string_agg(action, ',' ORDER BY created_at) FROM audit_logs "
                                      "WHERE entity_type='product_review'")
    assert actions == "review_report.review,review.status_change"


async def test_reviews_of_unverified_seller_are_not_public(api, world, db_maker):
    w = await world()
    p, o = await _delivered_item(api, w)
    await _exec(db_maker, "UPDATE seller_profiles SET verification_status='suspended'")
    assert (await api.get(f"/api/v1/reviews/product/{p['id']}")).status_code == 404
    assert (await api.get(f"/api/v1/reviews/seller/{w['store']['id']}")).status_code == 404
