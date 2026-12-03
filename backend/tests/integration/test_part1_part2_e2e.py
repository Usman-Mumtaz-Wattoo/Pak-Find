"""Real-PostgreSQL Integration Tests for Part 1 & Part 2 Workflows."""

from __future__ import annotations

import uuid

from tests.integration.conftest import SHIPPING, register


async def test_part1_and_part2_real_postgresql_e2e(api, world):
    w = await world()
    seller = w["seller"]
    cat_id = w["category_id"]

    # 1. Seller creates a product with min_bargain_price_paisa and auto_bargain_allowance_paisa
    create_res = await api.post(
        "/api/v1/products",
        headers=seller.headers,
        json={
            "category_id": str(cat_id),
            "title": "Heritage Lawn Kurta",
            "description": "Original summer lawn kurta",
            "base_price_paisa": 70_000,  # Rs 700
            "stock_quantity": 5,
            "is_published": True,
            "bargaining_enabled": True,
            "min_bargain_price_paisa": 65_000,  # Rs 650
            "auto_bargain_allowance_paisa": 1_500,  # Rs 15 -> auto-approve >= Rs 685
        },
    )
    assert create_res.status_code == 201, create_res.text
    product = create_res.json()
    pid = product["id"]
    vid = product["variants"][0]["id"]

    # 2. Register two buyers to verify ownership isolation
    buyer = await register(api, f"p1p2_b1_{uuid.uuid4().hex[:8]}@example.com", "buyer")
    other_buyer = await register(api, f"p1p2_b2_{uuid.uuid4().hex[:8]}@example.com", "buyer")

    # 3. Saved Addresses: create, default, ownership isolation, delete
    addr1 = await api.post(
        "/api/v1/addresses",
        headers=buyer.headers,
        json={
            "label": "Home",
            "recipient_name": "Amina Khan",
            "phone_number": "03001234567",
            "city": "Lahore",
            "area": "Gulberg",
            "address_line": "House 12, Street 4",
            "is_default": True,
        },
    )
    assert addr1.status_code == 201, addr1.text
    addr1_id = addr1.json()["id"]

    # Other buyer cannot delete buyer's address
    forbidden_del = await api.delete(f"/api/v1/addresses/{addr1_id}", headers=other_buyer.headers)
    assert forbidden_del.status_code == 404

    # 4. Recent Searches & Recently Viewed Products
    srch = await api.get("/api/v1/search/products", headers=buyer.headers, params={"query": "Heritage Lawn"})
    assert srch.status_code == 200
    recents = await api.get("/api/v1/search/recent", headers=buyer.headers)
    assert recents.status_code == 200
    assert any("Heritage Lawn" in r["query_text"] for r in recents.json())

    view_res = await api.post(f"/api/v1/products/{pid}/view", headers=buyer.headers)
    assert view_res.status_code == 204
    rv = await api.get("/api/v1/products/recently-viewed", headers=buyer.headers)
    assert rv.status_code == 200
    assert any(i["product_id"] == pid for i in rv.json())

    # 5. Seller Automatic Bargain Allowance
    # Offer Rs 640 (below Rs 650 min) -> rejected
    low_offer = await api.post(
        "/api/v1/bargains",
        headers=buyer.headers,
        json={"product_id": pid, "variant_id": vid, "quantity": 1, "offered_price_paisa": 64_000},
    )
    assert low_offer.status_code == 400

    # Offer Rs 685 (within Rs 15 allowance) -> auto-accepted
    auto_offer = await api.post(
        "/api/v1/bargains",
        headers=buyer.headers,
        json={"product_id": pid, "variant_id": vid, "quantity": 1, "offered_price_paisa": 68_500},
    )
    assert auto_offer.status_code == 201, auto_offer.text
    bargain_data = auto_offer.json()
    assert bargain_data["status"] == "accepted"
    assert bargain_data["final_agreed_price_paisa"] == 68_500

    # 6. Checkout with auto-accepted bargain -> Order Item Title Snapshot
    add_cart = await api.post(
        "/api/v1/cart",
        headers=buyer.headers,
        json={"product_id": pid, "variant_id": vid, "quantity": 1, "bargain_session_id": bargain_data["id"]},
    )
    assert add_cart.status_code in (200, 201), add_cart.text

    checkout = await api.post(
        "/api/v1/orders/checkout",
        headers=buyer.headers,
        json={**SHIPPING, "fulfilment_method": "delivery"},
    )
    assert checkout.status_code == 201, checkout.text
    order = checkout.json()[0]
    order_id = order["id"]
    assert order["items"][0]["product_title"] == "Heritage Lawn Kurta"
    assert order["items"][0]["agreed_unit_price_paisa"] == 68_500

    # Rename product -> historical order snapshot stays "Heritage Lawn Kurta"
    await api.patch(f"/api/v1/products/{pid}", headers=seller.headers, json={"title": "Renamed Kurta"})
    refetched = await api.get(f"/api/v1/orders/{order_id}", headers=buyer.headers)
    assert refetched.status_code == 200
    assert refetched.json()["items"][0]["product_title"] == "Heritage Lawn Kurta"

    # 7. Part 2: Gateways, Courier Tracking, Video Reels & Payment Protection
    gw = await api.get("/api/v1/payments/gateways")
    assert gw.status_code == 200
    assert any(g["gateway"] == "cod" and g["configured"] is True for g in gw.json())

    couriers = await api.get("/api/v1/orders/couriers/status")
    assert couriers.status_code == 200
    assert {c["courier"] for c in couriers.json()} == {"tcs", "leopards", "postex", "mp"}

    ship = await api.post(
        f"/api/v1/orders/{order_id}/shipment",
        headers=seller.headers,
        json={"courier_code": "tcs", "tracking_number": "TCS-123456", "tracking_status": "in_transit"},
    )
    assert ship.status_code == 200, ship.text
    assert ship.json()["tracking_number"] == "TCS-123456"

    trk = await api.get(f"/api/v1/orders/{order_id}/tracking", headers=buyer.headers)
    assert trk.status_code == 200
    assert trk.json()["courier_code"] == "tcs"

    pp = await api.get(f"/api/v1/payment-protection/orders/{order_id}", headers=buyer.headers)
    assert pp.status_code == 200
    assert pp.json()["protection_status"] == "not_applicable_cod"

    reel = await api.post(
        "/api/v1/reels",
        headers=seller.headers,
        json={"product_id": pid, "title": "Lawn Showcase", "video_url": "https://cdn.example.com/clip.mp4"},
    )
    assert reel.status_code == 201, reel.text
    reels_feed = await api.get("/api/v1/reels")
    assert reels_feed.status_code == 200
    assert any(r["id"] == reel.json()["id"] for r in reels_feed.json())
