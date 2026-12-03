"""Batch 2 — business logic and data integrity (real PostgreSQL, no mocks).

H-4 categories · H-6 product deletion / variant updates · H-5 default variants ·
H-7 verified-seller visibility · M-15/M-3 notifications.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import text

from app.services import notification_service

from .conftest import SHIPPING, create_product

pytestmark = pytest.mark.integration


async def _scalar(db_maker, sql, **params):
    async with db_maker() as db:
        return (await db.execute(text(sql), params)).scalar()


# =========================================================== H-4 categories
async def test_h4_admin_category_crud_and_deep_tree(api, world):
    w = await world()
    A = w["admin"].headers
    r = await api.post("/api/v1/categories", headers=A, json={"name": "Textiles"})
    assert r.status_code == 201, r.text
    assert r.json()["children"] == []
    parent = r.json()["id"]
    ids = [parent]
    for name in ("Lawn", "Printed Lawn", "Digital Printed Lawn"):
        r = await api.post("/api/v1/categories", headers=A, json={"name": name, "parent_id": ids[-1]})
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    r = await api.patch(f"/api/v1/categories/{ids[1]}", headers=A, json={"description": "Summer fabric"})
    assert r.status_code == 200, r.text
    assert r.json()["children"][0]["children"][0]["name"] == "Digital Printed Lawn"

    tree = (await api.get("/api/v1/categories")).json()
    node = next(c for c in tree if c["id"] == parent)
    depth = 1
    while node["children"]:
        node = node["children"][0]
        depth += 1
    assert depth == 4


async def test_h4_category_cycles_rejected_and_not_saved(api, world, db_maker):
    w = await world()
    A = w["admin"].headers
    a = (await api.post("/api/v1/categories", headers=A, json={"name": "Root A"})).json()["id"]
    b = (await api.post("/api/v1/categories", headers=A, json={"name": "Child B", "parent_id": a})).json()["id"]
    c = (await api.post("/api/v1/categories", headers=A, json={"name": "Grandchild C", "parent_id": b})).json()["id"]
    assert (await api.patch(f"/api/v1/categories/{a}", headers=A, json={"parent_id": a})).status_code == 400
    assert (await api.patch(f"/api/v1/categories/{a}", headers=A, json={"parent_id": c})).status_code == 400
    assert await _scalar(db_maker, "SELECT parent_id FROM categories WHERE id=:i", i=a) is None
    assert (await api.patch(f"/api/v1/categories/{c}", headers=A, json={"parent_id": a})).status_code == 200


async def test_h4_inactive_branch_hidden_from_public_tree(api, world):
    w = await world()
    A = w["admin"].headers
    p = (await api.post("/api/v1/categories", headers=A, json={"name": "Seasonal"})).json()["id"]
    await api.post("/api/v1/categories", headers=A, json={"name": "Winter Shawls", "parent_id": p})
    await api.patch(f"/api/v1/categories/{p}", headers=A, json={"is_active": False})
    names = {c["name"] for c in (await api.get("/api/v1/categories")).json()}
    assert "Seasonal" not in names


async def test_h4_category_permissions_and_delete_rules(api, world):
    w = await world()
    A = w["admin"].headers
    assert (await api.post("/api/v1/categories", headers=w["seller"].headers, json={"name": "Hack"})).status_code == 403
    assert (await api.post("/api/v1/categories", json={"name": "Hack"})).status_code == 401
    parent = (await api.post("/api/v1/categories", headers=A, json={"name": "Parent Cat"})).json()["id"]
    child = (await api.post("/api/v1/categories", headers=A, json={"name": "Child Cat", "parent_id": parent})).json()["id"]
    assert (await api.delete(f"/api/v1/categories/{parent}", headers=A)).status_code == 409  # has children
    await create_product(api, w["seller"], child)
    assert (await api.delete(f"/api/v1/categories/{child}", headers=A)).status_code == 409  # has products
    empty = (await api.post("/api/v1/categories", headers=A, json={"name": "Empty Cat"})).json()["id"]
    assert (await api.delete(f"/api/v1/categories/{empty}", headers=w["seller"].headers)).status_code == 403
    assert (await api.delete(f"/api/v1/categories/{empty}", headers=A)).status_code == 204
    assert (await api.delete(f"/api/v1/categories/{uuid.uuid4()}", headers=A)).status_code == 404


# =========================================================== H-6 product deletion / variants
async def _buy(api, buyer, product, variant_id=None, quantity=1):
    body = {"product_id": product["id"], "quantity": quantity}
    if variant_id:
        body["variant_id"] = variant_id
    r = await api.post("/api/v1/cart", headers=buyer.headers, json=body)
    assert r.status_code == 201, r.text
    r = await api.post("/api/v1/orders/checkout", headers=buyer.headers, json=SHIPPING)
    assert r.status_code == 201, r.text
    return r.json()[0]


async def test_h6_unordered_product_is_deleted(api, world, db_maker):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    assert (await api.delete(f"/api/v1/products/{p['id']}", headers=w["seller"].headers)).status_code == 204
    assert await _scalar(db_maker, "SELECT count(*) FROM products WHERE id=:i", i=p["id"]) == 0


async def test_h6_ordered_product_is_hidden_not_deleted(api, world, db_maker):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    o = await _buy(api, w["buyer"], p)
    await api.post("/api/v1/cart", headers=w["buyer2"].headers, json={"product_id": p["id"]})
    assert (await api.delete(f"/api/v1/products/{p['id']}", headers=w["buyer"].headers)).status_code == 403
    assert (await api.delete(f"/api/v1/products/{p['id']}", headers=w["seller"].headers)).status_code == 204
    assert (await api.get(f"/api/v1/products/public/{p['slug']}")).status_code == 404
    assert (await api.post("/api/v1/cart", headers=w["buyer2"].headers, json={"product_id": p["id"]})).status_code == 404
    assert (await api.get("/api/v1/cart", headers=w["buyer2"].headers)).json()["items"] == []
    orders = (await api.get("/api/v1/orders/buyer", headers=w["buyer"].headers)).json()
    assert orders[0]["id"] == o["id"] and orders[0]["items"][0]["product_id"] == p["id"]
    mine = [x for x in (await api.get("/api/v1/products/me", headers=w["seller"].headers)).json() if x["id"] == p["id"]]
    assert mine and mine[0]["is_active"] is False


async def test_h6_variant_update_by_sku_preserves_ordered_variants(api, world, db_maker):
    w = await world()
    p = await create_product(
        api, w["seller"], w["category_id"],
        variants=[
            {"sku": "KUR-S", "title": "S", "price_paisa": 300000, "stock_quantity": 5},
            {"sku": "KUR-M", "title": "M", "price_paisa": 300000, "stock_quantity": 5},
        ],
    )
    s_id = next(v["id"] for v in p["variants"] if v["sku"] == "KUR-S")
    await _buy(api, w["buyer"], p, variant_id=s_id)
    r = await api.patch(f"/api/v1/products/{p['id']}", headers=w["seller"].headers, json={"variants": [
        {"sku": "KUR-M", "title": "M", "price_paisa": 310000, "stock_quantity": 9},
        {"sku": "KUR-L", "title": "L", "price_paisa": 320000, "stock_quantity": 2},
    ]})
    assert r.status_code == 200, r.text
    by_sku = {v["sku"]: v for v in r.json()["variants"]}
    assert by_sku["KUR-S"]["is_active"] is False  # ordered -> deactivated, not deleted
    assert by_sku["KUR-M"]["stock_quantity"] == 9 and by_sku["KUR-M"]["price_paisa"] == 310000
    assert by_sku["KUR-L"]["is_active"] is True
    assert await _scalar(db_maker, "SELECT count(*) FROM order_items WHERE variant_id=:v", v=s_id) == 1


async def test_h6_variant_sku_of_another_product_conflicts(api, world):
    w = await world()
    await create_product(api, w["seller"], w["category_id"], title="First",
                         variants=[{"sku": "TAKEN-1", "title": "A", "price_paisa": 1000, "stock_quantity": 1}])
    p2 = await create_product(api, w["seller"], w["category_id"], title="Second")
    r = await api.patch(f"/api/v1/products/{p2['id']}", headers=w["seller"].headers,
                        json={"variants": [{"sku": "TAKEN-1", "title": "B", "price_paisa": 1000}]})
    assert r.status_code == 409


# =========================================================== H-5 default variants
async def test_h5_simple_product_gets_default_variant_with_stock(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], stock=3)
    assert p["has_variants"] is False
    assert len(p["variants"]) == 1 and p["variants"][0]["is_default"] is True
    assert p["variants"][0]["stock_quantity"] == 3 and p["variants"][0]["price_paisa"] == p["base_price_paisa"]


async def test_h5_stock_defaults_to_zero_and_blocks_sale(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], stock=None)
    assert p["variants"][0]["stock_quantity"] == 0
    assert (await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})).status_code == 400


async def test_h5_stock_is_enforced_reserved_and_restored(api, world, db_maker):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], stock=2)
    r = await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"], "quantity": 3})
    assert r.status_code == 400
    o = await _buy(api, w["buyer"], p, quantity=2)
    assert await _scalar(db_maker, "SELECT stock_quantity FROM product_variants WHERE product_id=:p", p=p["id"]) == 0
    r = await api.post(f"/api/v1/orders/{o['id']}/cancel", headers=w["buyer"].headers)
    assert r.status_code == 200
    assert await _scalar(db_maker, "SELECT stock_quantity FROM product_variants WHERE product_id=:p", p=p["id"]) == 2


async def test_h5_last_unit_of_simple_product_not_oversold(api, world, db_maker):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], stock=1)
    for b in (w["buyer"], w["buyer2"]):
        assert (await api.post("/api/v1/cart", headers=b.headers, json={"product_id": p["id"]})).status_code == 201
    results = await asyncio.gather(
        api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING),
        api.post("/api/v1/orders/checkout", headers=w["buyer2"].headers, json=SHIPPING),
    )
    assert sorted(r.status_code for r in results) == [201, 400]
    assert await _scalar(db_maker, "SELECT stock_quantity FROM product_variants WHERE product_id=:p", p=p["id"]) == 0


async def test_h5_stock_and_price_updates(api, world):
    w = await world()
    S = w["seller"].headers
    p = await create_product(api, w["seller"], w["category_id"], stock=1, price=50000)
    r = await api.patch(f"/api/v1/products/{p['id']}", headers=S, json={"stock_quantity": 7, "base_price_paisa": 60000})
    assert r.status_code == 200
    assert r.json()["variants"][0]["stock_quantity"] == 7 and r.json()["variants"][0]["price_paisa"] == 60000
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    assert (await api.get("/api/v1/cart", headers=w["buyer"].headers)).json()["items"][0]["unit_price_paisa"] == 60000
    v = await create_product(api, w["seller"], w["category_id"], title="Variant item",
                             variants=[{"sku": "V-1", "title": "One", "price_paisa": 1000, "stock_quantity": 1}])
    assert (await api.patch(f"/api/v1/products/{v['id']}", headers=S, json={"stock_quantity": 5})).status_code == 400


async def test_h5_variant_choice_rules(api, world):
    w = await world()
    S = w["seller"].headers
    r = await api.post("/api/v1/products", headers=S, json={
        "category_id": w["category_id"], "title": "Bad combo", "description": "x", "base_price_paisa": 1000,
        "stock_quantity": 5, "variants": [{"sku": "X-1", "title": "X", "price_paisa": 1000}]})
    assert r.status_code == 400
    v = await create_product(api, w["seller"], w["category_id"], title="Two sizes", variants=[
        {"sku": "T-S", "title": "S", "price_paisa": 1000, "stock_quantity": 1},
        {"sku": "T-M", "title": "M", "price_paisa": 1000, "stock_quantity": 1}])
    assert (await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": v["id"]})).status_code == 400
    r = await api.patch(f"/api/v1/products/{v['id']}", headers=S, json={"variants": []})
    assert r.status_code == 200 and r.json()["has_variants"] is False
    active = [x for x in r.json()["variants"] if x["is_active"]]
    assert len(active) == 1 and active[0]["is_default"] is True


# =========================================================== H-7 verified sellers only
async def test_h7_unverified_seller_products_are_not_public(api, world):
    w = await world(verify_seller=False)
    p = await create_product(api, w["seller"], w["category_id"], title="Hidden Shawl")
    assert (await api.get("/api/v1/search/products", params={"query": "hidden"})).json()["total"] == 0
    assert (await api.get(f"/api/v1/products/public/{p['slug']}")).status_code == 404
    assert (await api.get(f"/api/v1/sellers/{w['store']['slug']}")).status_code == 404
    assert "Lahore" not in (await api.get("/api/v1/search/cities")).json()
    B = w["buyer"].headers
    assert (await api.post("/api/v1/cart", headers=B, json={"product_id": p["id"]})).status_code == 404
    assert (await api.post("/api/v1/bargains", headers=B, json={"product_id": p["id"], "offered_price_paisa": 500})).status_code == 404
    r = await api.post("/api/v1/enquiries", headers=B, json={"product_id": p["id"], "subject": "Hello", "initial_message": "Available?"})
    assert r.status_code == 404
    # the seller still manages the draft catalogue
    assert any(x["id"] == p["id"] for x in (await api.get("/api/v1/products/me", headers=w["seller"].headers)).json())

    r = await api.patch(f"/api/v1/admin/sellers/{w['store']['id']}/verify", headers=w["admin"].headers, json={"status": "verified"})
    assert r.status_code == 200
    assert (await api.get("/api/v1/search/products", params={"query": "hidden"})).json()["total"] == 1
    assert (await api.get(f"/api/v1/products/public/{p['slug']}")).status_code == 200


@pytest.mark.parametrize("decision", [{"status": "suspended"}, {"status": "rejected", "rejection_reason": "Fake CNIC"}])
async def test_h7_suspended_or_rejected_seller_blocked_at_checkout(api, world, decision):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], title="Soon gone")
    assert (await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})).status_code == 201
    await api.patch(f"/api/v1/admin/sellers/{w['store']['id']}/verify", headers=w["admin"].headers, json=decision)
    r = await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING)
    assert r.status_code == 400
    assert len((await api.get("/api/v1/cart", headers=w["buyer"].headers)).json()["items"]) == 1
    assert (await api.get("/api/v1/search/products", params={"query": "soon"})).json()["total"] == 0
    assert (await api.get(f"/api/v1/sellers/{w['store']['slug']}")).status_code == 404


# =========================================================== M-15 / M-3 notifications
async def _titles(api, actor):
    return [n["title"] for n in (await api.get("/api/v1/notifications", headers=actor.headers)).json()]


async def test_m15_order_and_payment_notifications(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    o = await _buy(api, w["buyer"], p)
    assert "New order received" in await _titles(api, w["seller"])
    await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    assert "Order confirmed (Cash on Delivery)" in await _titles(api, w["seller"])
    await api.patch(f"/api/v1/orders/{o['id']}/status", headers=w["seller"].headers, json={"status": "processing"})
    await api.patch(f"/api/v1/orders/{o['id']}/status", headers=w["seller"].headers, json={"status": "shipped"})
    assert "Order shipped" in await _titles(api, w["buyer"])
    await api.patch(f"/api/v1/orders/{o['id']}/status", headers=w["seller"].headers, json={"status": "out_for_delivery"})
    otp = (await api.post(f"/api/v1/orders/{o['id']}/delivery-otp", headers=w["buyer"].headers)).json()["otp"]
    await api.post(f"/api/v1/orders/{o['id']}/confirm-delivery", headers=w["seller"].headers, json={"otp": otp})
    assert "Order delivered" in await _titles(api, w["buyer"])
    await api.post(f"/api/v1/orders/{o['id']}/cod-collection", headers=w["seller"].headers, json={"amount_paisa": o["total_amount_paisa"]})
    assert "Cash payment recorded" in await _titles(api, w["buyer"])

    o2 = await _buy(api, w["buyer2"], p)
    await api.post(f"/api/v1/orders/{o2['id']}/cancel", headers=w["buyer2"].headers)
    assert "Order cancelled by buyer" in await _titles(api, w["seller"])


async def test_m15_enquiry_bargain_and_verification_notifications(api, world):
    w = await world(verify_seller=False)
    assert "Storefront verified" not in await _titles(api, w["seller"])
    await api.patch(f"/api/v1/admin/sellers/{w['store']['id']}/verify", headers=w["admin"].headers, json={"status": "verified"})
    assert "Storefront verified" in await _titles(api, w["seller"])
    p = await create_product(api, w["seller"], w["category_id"], price=200000)
    e = (await api.post("/api/v1/enquiries", headers=w["buyer"].headers,
                        json={"product_id": p["id"], "subject": "Size", "initial_message": "Is it large?"})).json()
    assert "New product enquiry" in await _titles(api, w["seller"])
    await api.post(f"/api/v1/enquiries/{e['id']}/reply", headers=w["seller"].headers, json={"message_body": "Yes"})
    assert "New reply to enquiry" in await _titles(api, w["buyer"])
    s = (await api.post("/api/v1/bargains", headers=w["buyer"].headers, json={"product_id": p["id"], "offered_price_paisa": 150000})).json()
    assert "New price offer" in await _titles(api, w["seller"])
    await api.post(f"/api/v1/bargains/{s['id']}/respond", headers=w["seller"].headers, json={"action": "counter", "counter_price_paisa": 180000})
    assert "Offer countered" in await _titles(api, w["buyer"])


async def test_m15_notifications_are_private(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    await _buy(api, w["buyer"], p)
    seller_notes = (await api.get("/api/v1/notifications", headers=w["seller"].headers)).json()
    assert seller_notes
    assert "New order received" not in await _titles(api, w["buyer2"])
    r = await api.patch(f"/api/v1/notifications/{seller_notes[0]['id']}/read", headers=w["buyer2"].headers)
    assert r.status_code == 404
    assert (await api.get("/api/v1/notifications/unread-count", headers=w["seller"].headers)).json()["unread_count"] >= 1


async def test_m3_create_notification_does_not_commit(db_maker, world):
    w = await world()
    async with db_maker() as db:
        await notification_service.create_notification(
            db, user_id=uuid.UUID(w["buyer"].id), title="Probe", message="x", notification_type="test"
        )
        await db.rollback()
    assert await _scalar(db_maker, "SELECT count(*) FROM notifications WHERE title='Probe'") == 0
