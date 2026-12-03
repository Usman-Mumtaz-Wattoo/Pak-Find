"""Batch 11: what the new cart, checkout and photo upload pages rely on."""

from __future__ import annotations

import pytest

from .conftest import SHIPPING, create_product

pytestmark = pytest.mark.integration

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


async def test_cart_lines_carry_what_the_cart_page_shows(api, world):
    w = await world()
    product = await create_product(api, w["seller"], w["category_id"], price=250000, stock=4)
    r = await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": product["id"], "quantity": 2})
    assert r.status_code == 201, r.text
    cart = (await api.get("/api/v1/cart", headers=w["buyer"].headers)).json()
    line = cart["items"][0]
    assert line["product_slug"] == product["slug"]
    assert line["seller_slug"] == w["store"]["slug"] and line["seller_city"] == "Lahore"
    assert line["available_stock"] == 4 and line["bargain_applied"] is False
    assert line["list_price_paisa"] == 250000 and cart["total_amount_paisa"] == 500000

    # Quantity above stock is refused; within stock it is accepted.
    assert (await api.patch(f"/api/v1/cart/{line['id']}", headers=w["buyer"].headers, json={"quantity": 5})).status_code == 400
    r = await api.patch(f"/api/v1/cart/{line['id']}", headers=w["buyer"].headers, json={"quantity": 3})
    assert r.status_code == 200 and r.json()["total_items"] == 3


async def test_checkout_then_cash_on_delivery_confirms_the_order(api, world):
    w = await world()
    product = await create_product(api, w["seller"], w["category_id"], price=100000, stock=5)
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": product["id"], "quantity": 2})
    r = await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json={**SHIPPING, "fulfilment_method": "delivery"})
    assert r.status_code == 201, r.text
    [order] = r.json()
    assert order["status"] == "pending_payment" and order["delivery_fee_paisa"] == 20000
    assert order["total_amount_paisa"] == 220000
    r = await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": order["id"], "payment_gateway": "cod"})
    assert r.status_code in (200, 201), r.text
    after = (await api.get(f"/api/v1/orders/{order['id']}", headers=w["buyer"].headers)).json()
    assert after["status"] == "confirmed" and after["payment_method"] == "cod"
    # Order pages name what was ordered (buyer list and seller list alike).
    assert after["items"][0]["product_title"] == product["title"]
    assert (await api.get("/api/v1/orders/buyer", headers=w["buyer"].headers)).json()[0]["items"][0]["product_title"] == product["title"]
    assert (await api.get("/api/v1/orders/seller", headers=w["seller"].headers)).json()[0]["items"][0]["product_title"] == product["title"]
    assert (await api.get("/api/v1/cart", headers=w["buyer"].headers)).json()["items"] == []
    # Stock was reserved.
    mine = (await api.get("/api/v1/products/me", headers=w["seller"].headers)).json()
    assert mine[0]["variants"][0]["stock_quantity"] == 3


async def test_seller_uploads_photo_and_uses_it(api, world):
    w = await world()
    r = await api.post(
        "/api/v1/media/product-images",
        headers=w["seller"].headers,
        files={"file": ("pot.png", PNG, "image/png")},
    )
    assert r.status_code == 201, r.text
    url = r.json()["url"]
    assert url.startswith("/api/v1/media/") and r.json()["content_type"] == "image/png"

    served = await api.get(url)
    assert served.status_code == 200 and served.content == PNG
    assert served.headers["content-type"] == "image/png" and "immutable" in served.headers["cache-control"]
    assert served.headers["x-content-type-options"] == "nosniff"

    product = await create_product(
        api, w["seller"], w["category_id"], images=[{"image_url": url, "is_primary": True, "display_order": 0}]
    )
    assert product["images"][0]["image_url"] == url


async def test_photo_upload_rules(api, world):
    w = await world()
    # Buyers cannot upload.
    r = await api.post("/api/v1/media/product-images", headers=w["buyer"].headers, files={"file": ("x.png", PNG, "image/png")})
    assert r.status_code == 403
    # Content decides the type: a script named .png is refused.
    r = await api.post(
        "/api/v1/media/product-images", headers=w["seller"].headers, files={"file": ("x.png", b"<script>alert(1)</script>", "image/png")}
    )
    assert r.status_code == 400
    # Over 2 MB is refused.
    big = PNG + b"0" * (2 * 1024 * 1024)
    r = await api.post("/api/v1/media/product-images", headers=w["seller"].headers, files={"file": ("big.png", big, "image/png")})
    assert r.status_code == 400
    # Only PakFind media paths are accepted besides https links.
    for bad in ("/api/v1/media/../../etc/passwd", "/somewhere/else.png", "javascript:alert(1)"):
        r = await api.post(
            "/api/v1/products",
            headers=w["seller"].headers,
            json={"category_id": w["category_id"], "title": "Bad", "description": "x", "base_price_paisa": 100, "stock_quantity": 1, "images": [{"image_url": bad}]},
        )
        assert r.status_code == 422, bad
    assert (await api.get("/api/v1/media/00000000-0000-0000-0000-000000000000")).status_code == 404


async def test_public_store_directory_lists_only_verified_stores(api, world):
    w = await world(verify_seller=False)
    assert (await api.get("/api/v1/sellers")).json() == []  # pending store is not public
    r = await api.patch(f"/api/v1/admin/sellers/{w['store']['id']}/verify", headers=w["admin"].headers, json={"status": "verified"})
    assert r.status_code == 200, r.text
    stores = (await api.get("/api/v1/sellers")).json()
    assert stores == [{"business_name": "Lahore Crafts", "slug": w["store"]["slug"], "city": "Lahore", "primary_area": "Gulberg", "pickup_enabled": False}]
    assert (await api.get("/api/v1/sellers", params={"city": " lahore "})).json() == stores
    assert (await api.get("/api/v1/sellers", params={"city": "Karachi"})).json() == []
    # The directory never exposes contact details or documents.
    assert "business_phone" not in stores[0] and "address" not in stores[0]
    # /sellers/me still works for the seller (not swallowed by the directory route).
    assert (await api.get("/api/v1/sellers/me", headers=w["seller"].headers)).status_code == 200


async def test_search_results_say_who_sells_and_whether_it_is_in_stock(api, world):
    w = await world()
    product = await create_product(api, w["seller"], w["category_id"], price=90000, stock=2)
    [item] = (await api.get("/api/v1/search/products", params={"query": product["title"]})).json()["items"]
    assert item["in_stock"] is True and item["seller_slug"] == w["store"]["slug"]
    r = await api.patch(f"/api/v1/products/{product['id']}", headers=w["seller"].headers, json={"stock_quantity": 0})
    assert r.status_code == 200, r.text
    [item] = (await api.get("/api/v1/search/products", params={"query": product["title"]})).json()["items"]
    assert item["in_stock"] is False


async def test_search_results_carry_delivery_pickup_and_source_for_price_comparison(api, world):
    w = await world()
    product = await create_product(api, w["seller"], w["category_id"], price=90000, stock=2)
    [item] = (await api.get("/api/v1/search/products", params={"query": product["title"]})).json()["items"]
    assert item["source"] == "pakfind"
    assert item["pickup_available"] is False
    # Exactly the seller's own delivery settings (none yet); nothing invented.
    zones = (await api.get("/api/v1/sellers/me", headers=w["seller"].headers)).json().get("delivery_zones", [])
    assert [(d["city"], d["area"], d["fee_paisa"]) for d in item["delivery_areas"]] == [
        (z["city"], z["area_name"], z["delivery_fee_paisa"]) for z in sorted(zones, key=lambda z: z["delivery_fee_paisa"])
    ]
