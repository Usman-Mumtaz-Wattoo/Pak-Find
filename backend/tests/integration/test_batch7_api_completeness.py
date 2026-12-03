"""Batch 7 — detail endpoints, account management, admin browsing, input bounds (real PostgreSQL)."""

from __future__ import annotations

import pytest

from .conftest import PASSWORD, SHIPPING, create_product, login, register

pytestmark = pytest.mark.integration


async def _order(api, w):
    p = await create_product(api, w["seller"], w["category_id"])
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    return p, (await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING)).json()[0]


async def test_order_detail_visibility_and_privacy(api, world):
    w = await world()
    _, o = await _order(api, w)
    url = f"/api/v1/orders/{o['id']}"
    mine = (await api.get(url, headers=w["buyer"].headers)).json()
    assert mine["contact_phone"] == SHIPPING["contact_phone"]
    seller_view = (await api.get(url, headers=w["seller"].headers)).json()
    assert seller_view["buyer_contact_hidden"]  # pending_payment
    assert (await api.get(url, headers=w["admin"].headers)).json()["contact_phone"] == SHIPPING["contact_phone"]
    assert (await api.get(url, headers=w["buyer2"].headers)).status_code == 404
    assert (await api.get(url)).status_code == 401


async def test_bargain_enquiry_dispute_details_are_participant_only(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], price=200000)
    s = (await api.post("/api/v1/bargains", headers=w["buyer"].headers,
                        json={"product_id": p["id"], "offered_price_paisa": 150000})).json()
    assert (await api.get(f"/api/v1/bargains/{s['id']}", headers=w["buyer"].headers)).status_code == 200
    assert (await api.get(f"/api/v1/bargains/{s['id']}", headers=w["seller"].headers)).status_code == 200
    assert (await api.get(f"/api/v1/bargains/{s['id']}", headers=w["buyer2"].headers)).status_code == 404

    e = (await api.post("/api/v1/enquiries", headers=w["buyer"].headers,
                        json={"product_id": p["id"], "subject": "Size?", "initial_message": "Is it big?"})).json()
    assert (await api.get(f"/api/v1/enquiries/{e['id']}", headers=w["seller"].headers)).json()["messages"]
    assert (await api.get(f"/api/v1/enquiries/{e['id']}", headers=w["buyer2"].headers)).status_code == 404

    _, o = await _order(api, w)
    await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    await api.patch(f"/api/v1/orders/{o['id']}/status", headers=w["seller"].headers, json={"status": "processing"})
    d = (await api.post("/api/v1/disputes", headers=w["buyer"].headers,
                        json={"order_id": o["id"], "reason": "wrong_item", "description": "Wrong colour sent"})).json()
    for actor, code in ((w["buyer"], 200), (w["seller"], 200), (w["admin"], 200), (w["buyer2"], 404)):
        assert (await api.get(f"/api/v1/disputes/{d['id']}", headers=actor.headers)).status_code == code


async def test_cart_quantity_update_respects_stock_and_owner(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], stock=3)
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    item = (await api.get("/api/v1/cart", headers=w["buyer"].headers)).json()["items"][0]
    url = f"/api/v1/cart/{item['id']}"
    r = await api.patch(url, headers=w["buyer"].headers, json={"quantity": 3})
    assert r.status_code == 200 and r.json()["items"][0]["quantity"] == 3
    assert (await api.patch(url, headers=w["buyer"].headers, json={"quantity": 4})).status_code == 400
    assert (await api.patch(url, headers=w["buyer"].headers, json={"quantity": 0})).status_code == 422
    assert (await api.patch(url, headers=w["buyer2"].headers, json={"quantity": 1})).status_code == 404


async def test_bargained_cart_line_stays_single_unit(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], price=200000)
    s = (await api.post("/api/v1/bargains", headers=w["buyer"].headers,
                        json={"product_id": p["id"], "offered_price_paisa": 150000})).json()
    await api.post(f"/api/v1/bargains/{s['id']}/respond", headers=w["seller"].headers, json={"action": "accept"})
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    item = (await api.get("/api/v1/cart", headers=w["buyer"].headers)).json()["items"][0]
    r = await api.patch(f"/api/v1/cart/{item['id']}", headers=w["buyer"].headers, json={"quantity": 2})
    assert r.status_code == 400


async def test_search_by_storefront(api, world):
    w = await world()
    a = await create_product(api, w["seller"], w["category_id"], title="Store Pot")
    r = await api.get("/api/v1/search/products", params={"seller_slug": w["store"]["slug"]})
    assert [i["id"] for i in r.json()["items"]] == [a["id"]]
    r = await api.get("/api/v1/search/products", params={"seller_slug": "other-shop"})
    assert r.json()["total"] == 0


async def test_profile_update_and_change_password(api):
    user = await register(api, "b@test.pk")
    r = await api.patch("/api/v1/auth/me", headers=user.headers, json={"full_name": "Ayesha Khan", "phone_number": "03001112223"})
    assert r.status_code == 200 and r.json()["full_name"] == "Ayesha Khan"
    assert (await api.patch("/api/v1/auth/me", headers=user.headers, json={"full_name": "A"})).status_code == 422

    url = "/api/v1/auth/change-password"
    r = await api.post(url, headers=user.headers, json={"current_password": "wrong", "new_password": "N3wPassword!x"})
    assert r.status_code == 400
    r = await api.post(url, headers=user.headers, json={"current_password": PASSWORD, "new_password": PASSWORD})
    assert r.status_code == 400
    r = await api.post(url, headers=user.headers, json={"current_password": PASSWORD, "new_password": "N3wPassword!x"})
    assert r.status_code == 200, r.text
    fresh = r.cookies.get("access_token")
    api.cookies.clear()
    assert (await api.get("/api/v1/auth/me", headers=user.headers)).status_code == 401  # old session ended
    assert (await api.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {fresh}"})).status_code == 200
    await login(api, "b@test.pk", "N3wPassword!x")


async def test_change_password_wrong_attempts_are_limited(api, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_FAILURES_PER_ACCOUNT", 2)
    user = await register(api, "b@test.pk")
    for _ in range(2):
        r = await api.post("/api/v1/auth/change-password", headers=user.headers,
                           json={"current_password": "guess-guess", "new_password": "N3wPassword!x"})
        assert r.status_code == 400
    r = await api.post("/api/v1/auth/change-password", headers=user.headers,
                       json={"current_password": PASSWORD, "new_password": "N3wPassword!x"})
    assert r.status_code == 429


async def test_admin_browsing_endpoints(api, world):
    w = await world()
    _, o = await _order(api, w)
    A = w["admin"].headers
    users = (await api.get("/api/v1/admin/users", headers=A, params={"q": "buyer2@"})).json()
    assert [u["email"] for u in users] == ["buyer2@test.pk"]
    sellers = (await api.get("/api/v1/admin/users", headers=A, params={"role": "seller"})).json()
    assert [u["email"] for u in sellers] == ["seller@test.pk"]
    assert (await api.get("/api/v1/admin/users", headers=A, params={"q": "%"})).json() == []
    orders = (await api.get("/api/v1/admin/orders", headers=A, params={"status": "pending_payment"})).json()
    assert [x["id"] for x in orders] == [o["id"]]
    assert (await api.get("/api/v1/admin/orders", headers=A, params={"order_number": o["order_number"]})).json()[0]["id"] == o["id"]
    stores = (await api.get("/api/v1/admin/sellers", headers=A, params={"verification_status": "verified"})).json()
    assert [s["id"] for s in stores] == [w["store"]["id"]]
    for path in ("/api/v1/admin/users", "/api/v1/admin/orders", "/api/v1/admin/sellers"):
        assert (await api.get(path, headers=w["seller"].headers)).status_code == 403


async def test_money_and_quantity_bounds_return_422_not_500(api, world):
    w = await world()
    body = {"category_id": w["category_id"], "title": "Pot", "description": "d", "base_price_paisa": 10**15, "stock_quantity": 1}
    assert (await api.post("/api/v1/products", headers=w["seller"].headers, json=body)).status_code == 422
    body.update(base_price_paisa=1000, stock_quantity=2**31)
    assert (await api.post("/api/v1/products", headers=w["seller"].headers, json=body)).status_code == 422
    p = await create_product(api, w["seller"], w["category_id"])
    r = await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"], "quantity": 10**9})
    assert r.status_code == 422
    r = await api.get("/api/v1/search/products", params={"max_price_paisa": 10**18})
    assert r.status_code == 422
