"""Batch 12: guest cart (no account until checkout) and merging it into the account cart.

The guest cart lives in the visitor's browser; the server prices and checks it on every
request and never accepts a price, title or seller from the client.
"""

from __future__ import annotations

import pytest

from .conftest import SHIPPING, create_product

pytestmark = pytest.mark.integration

PREVIEW = "/api/v1/cart/guest/preview"
MERGE = "/api/v1/cart/merge"


async def test_guest_preview_prices_from_the_server_and_needs_no_account(api, world):
    w = await world()
    pot = await create_product(api, w["seller"], w["category_id"], price=150000, stock=3, title="Clay Pot")
    api.cookies.clear()
    # Client-supplied prices and titles are ignored (not part of the schema).
    body = {"items": [
        {"product_id": pot["id"], "quantity": 1, "unit_price_paisa": 1, "product_title": "Free pot"},
        {"product_id": pot["id"], "quantity": 1},  # same product twice: one line
    ]}
    r = await api.post(PREVIEW, json=body)
    assert r.status_code == 200, r.text
    cart = r.json()
    assert len(cart["items"]) == 1 and cart["issues"] == []
    line = cart["items"][0]
    assert line["quantity"] == 2 and line["unit_price_paisa"] == 150000 and line["product_title"] == "Clay Pot"
    assert line["seller_slug"] == w["store"]["slug"] and line["available_stock"] == 3
    assert cart["total_amount_paisa"] == 300000 and cart["total_items"] == 2

    # Above stock: reduced to what exists, with a reason.
    r = await api.post(PREVIEW, json={"items": [{"product_id": pot["id"], "quantity": 9}]})
    assert r.json()["items"][0]["quantity"] == 3 and r.json()["issues"][0]["reason"] == "quantity_reduced"

    # Nothing is stored and checkout still needs an account.
    assert (await api.get("/api/v1/cart")).status_code == 401
    assert (await api.post("/api/v1/orders/checkout", json=SHIPPING)).status_code == 401


async def test_guest_preview_drops_what_cannot_be_bought(api, world):
    w = await world()
    sold_out = await create_product(api, w["seller"], w["category_id"], stock=0, title="Sold Out Pot")
    sized = await create_product(
        api, w["seller"], w["category_id"], title="Kurta",
        variants=[{"sku": "K-S", "title": "Small", "price_paisa": 300000, "stock_quantity": 2},
                  {"sku": "K-M", "title": "Medium", "price_paisa": 320000, "stock_quantity": 2}],
    )
    hidden = await create_product(api, w["seller"], w["category_id"], title="Hidden Pot")
    r = await api.patch(f"/api/v1/products/{hidden['id']}", headers=w["seller"].headers, json={"is_published": False})
    assert r.status_code == 200, r.text
    medium = next(v for v in sized["variants"] if v["title"] == "Medium")
    api.cookies.clear()
    r = await api.post(PREVIEW, json={"items": [
        {"product_id": sold_out["id"]},
        {"product_id": sized["id"]},  # needs an option
        {"product_id": sized["id"], "variant_id": medium["id"], "quantity": 1},
        {"product_id": hidden["id"]},
        {"product_id": "00000000-0000-0000-0000-000000000000"},
    ]})
    cart = r.json()
    assert [(i["product_title"], i["variant_title"], i["unit_price_paisa"]) for i in cart["items"]] == [("Kurta", "Medium", 320000)]
    reasons = sorted(i["reason"] for i in cart["issues"])
    assert reasons == ["choose_variant", "out_of_stock", "unavailable", "unavailable"]
    # Too many lines are refused outright.
    assert (await api.post(PREVIEW, json={"items": [{"product_id": sized["id"]}] * 51})).status_code == 422


async def test_merge_after_login_adds_new_lines_without_doubling_existing_ones(api, world):
    w = await world()
    pot = await create_product(api, w["seller"], w["category_id"], price=100000, stock=5, title="Clay Pot")
    lamp = await create_product(api, w["seller"], w["category_id"], price=200000, stock=4, title="Lamp")
    buyer = w["buyer"]
    # Already in the account cart: 2 pots.
    assert (await api.post("/api/v1/cart", headers=buyer.headers, json={"product_id": pot["id"], "quantity": 2})).status_code == 201

    guest = {"items": [{"product_id": pot["id"], "quantity": 3}, {"product_id": lamp["id"], "quantity": 1}]}
    api.cookies.clear()
    assert (await api.post(MERGE, json=guest)).status_code == 401  # needs an account

    r = await api.post(MERGE, headers=buyer.headers, json=guest)
    assert r.status_code == 200, r.text
    lines = {i["product_title"]: i["quantity"] for i in r.json()["cart"]["items"]}
    assert lines == {"Clay Pot": 3, "Lamp": 1}  # max(2, 3), not 5
    # Merging the same guest cart again changes nothing.
    again = await api.post(MERGE, headers=buyer.headers, json=guest)
    assert {i["product_title"]: i["quantity"] for i in again.json()["cart"]["items"]} == lines
    assert again.json()["cart"]["total_amount_paisa"] == 3 * 100000 + 200000

    # Stock still applies: a guest asking for more than exists gets what exists.
    r = await api.post(MERGE, headers=buyer.headers, json={"items": [{"product_id": lamp["id"], "quantity": 50}]})
    assert {i["product_title"]: i["quantity"] for i in r.json()["cart"]["items"]}["Lamp"] == 4
    assert r.json()["issues"][0]["reason"] == "quantity_reduced"

    # And the merged cart checks out as usual.
    r = await api.post("/api/v1/orders/checkout", headers=buyer.headers, json=SHIPPING)
    assert r.status_code == 201, r.text
