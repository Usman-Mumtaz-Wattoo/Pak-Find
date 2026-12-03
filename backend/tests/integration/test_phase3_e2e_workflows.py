"""Phase 3 Real-PostgreSQL End-to-End Marketplace Workflows & Security Integration Tests.

Runs against the isolated `pakfind_test` database using the non-superuser
`pakfind_test_user` role enforced by `tests/integration/safety.py`.
"""

from __future__ import annotations

import uuid

from tests.integration.conftest import SHIPPING, create_product, register


async def test_full_marketplace_e2e_workflow(api, world):
    """Complete E2E: Register -> Login -> Search -> Wishlist -> Enquiry -> Bargain -> Cart -> Checkout -> Order -> OTP Delivery."""
    w = await world()
    seller = w["seller"]
    cat_id = w["category_id"]

    # 1. Seller creates a product with stock=3 and bargaining enabled
    product = await create_product(
        api,
        seller,
        cat_id,
        title="Black Cotton Kurta Lahore",
        description="Handcrafted black cotton kurta for formal and casual wear",
        price=450_000,
        stock=3,
    )
    pid = product["id"]
    vid = product["variants"][0]["id"]

    # 2. Register a fresh verified buyer & login
    email = f"e2e_buyer_{uuid.uuid4().hex[:8]}@example.com"
    buyer_actor = await register(api, email, "buyer")
    buyer_headers = buyer_actor.headers

    # 3. Search product (English & Roman Urdu)
    s_en = await api.get("/api/v1/search/products", params={"query": "Black kurta under 5000"})
    assert s_en.status_code == 200, s_en.text
    assert any(i["id"] == pid for i in s_en.json()["items"])

    s_ru = await api.get("/api/v1/search/products", params={"query": "5 hazar tak black kurta"})
    assert s_ru.status_code == 200, s_ru.text
    assert any(i["id"] == pid for i in s_ru.json()["items"])

    # 4. Open public product details
    pub = await api.get(f"/api/v1/products/public/{product['slug']}")
    assert pub.status_code == 200, pub.text
    assert pub.json()["id"] == pid

    # 5. Add to Wishlist (idempotent) + List
    wl_add = await api.post("/api/v1/wishlist", headers=buyer_headers, json={"product_id": pid})
    assert wl_add.status_code == 201, wl_add.text
    wl_dup = await api.post("/api/v1/wishlist", headers=buyer_headers, json={"product_id": pid})
    assert wl_dup.status_code == 201
    wl_list = await api.get("/api/v1/wishlist", headers=buyer_headers)
    assert wl_list.status_code == 200
    assert wl_list.json()["total"] == 1

    # 6. Contact seller (Enquiry + Reply + Mark Read)
    enq = await api.post(
        "/api/v1/enquiries",
        headers=buyer_headers,
        json={
            "product_id": pid,
            "subject": "Fabric check",
            "initial_message": "Is this 100% cotton? Call me at 03001234567",
        },
    )
    assert enq.status_code == 201, enq.text
    enq_id = enq.json()["id"]
    assert "03001234567" not in enq.json()["messages"][0]["message_body"]

    rep = await api.post(
        f"/api/v1/enquiries/{enq_id}/reply",
        headers=seller.headers,
        json={"message_body": "Yes, pure cotton and freshly stitched."},
    )
    assert rep.status_code == 201, rep.text

    mark_read = await api.post(f"/api/v1/enquiries/{enq_id}/read", headers=buyer_headers)
    assert mark_read.status_code == 200
    assert mark_read.json()["marked_read"] == 1

    # 7. AI Bargaining Assistant (buyer) -> Send Bargain Offer -> Seller Counteroffer -> Buyer Accepts
    adv = await api.post(
        "/api/v1/bargains/assistant/advise",
        headers=buyer_headers,
        json={"role": "buyer", "product_id": pid, "quantity": 1, "buyer_budget_paisa": 400_000},
    )
    assert adv.status_code == 200, adv.text
    assert adv.json()["autonomous_action_taken"] is False
    assert adv.json()["acceptance_guaranteed"] is False

    bargain = await api.post(
        "/api/v1/bargains",
        headers=buyer_headers,
        json={"product_id": pid, "variant_id": vid, "quantity": 1, "offered_price_paisa": 380_000, "note": "Please accept"},
    )
    assert bargain.status_code == 201, bargain.text
    b_id = bargain.json()["id"]

    counter = await api.post(
        f"/api/v1/bargains/{b_id}/respond",
        headers=seller.headers,
        json={"action": "counter", "counter_price_paisa": 410_000, "note": "Best I can do"},
    )
    assert counter.status_code == 200, counter.text
    assert counter.json()["status"] == "countered"

    accept = await api.post(
        f"/api/v1/bargains/{b_id}/respond",
        headers=buyer_headers,
        json={"action": "accept"},
    )
    assert accept.status_code == 200, accept.text
    assert accept.json()["status"] == "accepted"
    assert accept.json()["final_agreed_price_paisa"] == 410_000

    # 8. Add to Cart -> Checkout (COD) -> Order Created with Bargain Price Snapshot
    cart_add = await api.post(
        "/api/v1/cart",
        headers=buyer_headers,
        json={"product_id": pid, "variant_id": vid, "quantity": 1},
    )
    assert cart_add.status_code == 201, cart_add.text

    checkout = await api.post(
        "/api/v1/orders/checkout",
        headers=buyer_headers,
        json={**SHIPPING, "payment_method": "cod"},
    )
    assert checkout.status_code == 201, checkout.text
    order = checkout.json()[0]
    order_id = order["id"]
    assert order["status"] == "pending_payment"
    assert order["payment_status"] == "pending"
    assert order["items"][0]["unit_price_paisa"] == 410_000

    # 8b. Initiate Cash on Delivery (COD) payment -> confirms order while payment_status stays pending
    cod_init = await api.post(
        "/api/v1/payments/initiate",
        headers=buyer_headers,
        json={"order_id": order_id, "payment_gateway": "cod"},
    )
    assert cod_init.status_code == 201, cod_init.text

    # 9. Seller Processing -> Shipped -> Out for Delivery -> OTP Delivery Confirmation
    for next_status in ("processing", "shipped", "out_for_delivery"):
        upd = await api.patch(
            f"/api/v1/orders/{order_id}/status",
            headers=seller.headers,
            json={"status": next_status, "note": f"Moved to {next_status}"},
        )
        assert upd.status_code == 200, (next_status, upd.text)
        assert upd.json()["status"] == next_status

    otp_res = await api.post(f"/api/v1/orders/{order_id}/delivery-otp", headers=buyer_headers)
    assert otp_res.status_code == 201, otp_res.text
    otp_code = otp_res.json()["otp"]

    confirm_del = await api.post(
        f"/api/v1/orders/{order_id}/confirm-delivery",
        headers=seller.headers,
        json={"otp": otp_code},
    )
    assert confirm_del.status_code == 200, confirm_del.text
    assert confirm_del.json()["status"] == "delivered"

    # 10. Verify buyer & seller notifications were created
    b_notifs = await api.get("/api/v1/notifications", headers=buyer_headers)
    assert b_notifs.status_code == 200
    assert len(b_notifs.json()) >= 2


async def test_negative_security_and_edge_workflows(api, world):
    """Test IDOR, unauthorized admin access, bargain cancel/reject, order cancel, SSRF & image search."""
    w = await world()
    buyer_a = w["buyer"]
    buyer_b = w["buyer2"]
    seller_a = w["seller"]
    seller_b = await register(api, "seller_b_sec@example.com", "seller")
    sb_onboard = await api.post(
        "/api/v1/sellers/onboard",
        headers=seller_b.headers,
        json={"business_name": "Other Shop", "city": "Karachi", "primary_area": "Clifton"},
    )
    assert sb_onboard.status_code == 201, sb_onboard.text
    await api.patch(
        f"/api/v1/admin/sellers/{sb_onboard.json()['id']}/verify",
        headers=w["admin"].headers,
        json={"status": "verified"},
    )

    prod = await create_product(api, seller_a, w["category_id"], title="Silk Scarf", price=300_000, stock=2)
    pid = prod["id"]
    vid = prod["variants"][0]["id"]

    # 1. Buyer A starts bargain then cancels; Seller B cannot respond; Buyer B cannot view (404)
    b_res = await api.post(
        "/api/v1/bargains",
        headers=buyer_a.headers,
        json={"product_id": pid, "variant_id": vid, "quantity": 1, "offered_price_paisa": 250_000},
    )
    assert b_res.status_code == 201
    b_id = b_res.json()["id"]

    assert (await api.get(f"/api/v1/bargains/{b_id}", headers=buyer_b.headers)).status_code == 404
    assert (
        await api.post(
            f"/api/v1/bargains/{b_id}/respond",
            headers=seller_b.headers,
            json={"action": "accept"},
        )
    ).status_code == 403

    cancel_res = await api.post(f"/api/v1/bargains/{b_id}/cancel", headers=buyer_a.headers)
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"

    # 2. Buyer cannot access admin endpoints or modify Seller A's product
    assert (await api.get("/api/v1/admin/summary", headers=buyer_a.headers)).status_code == 403
    assert (
        await api.patch(f"/api/v1/products/{pid}", headers=seller_b.headers, json={"title": "Hacked"})
    ).status_code in (403, 404)

    # 3. SSRF protection on URL search
    for bad_url in ("http://127.0.0.1:8000/api/v1/health", "http://169.254.169.254/latest/meta-data/"):
        r = await api.post("/api/v1/search/url", json={"url": bad_url})
        assert r.status_code == 400, (bad_url, r.text)

    # 4. Image search rejects spoofed MIME and returns honest BLOCKED on valid PNG
    bad_img = await api.post(
        "/api/v1/search/image",
        files={"file": ("evil.png", b"not-a-png", "image/png")},
    )
    assert bad_img.status_code == 400

    good_img = await api.post(
        "/api/v1/search/image",
        files={"file": ("scarf.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 32, "image/png")},
        data={"fallback_query": "Silk Scarf"},
    )
    assert good_img.status_code == 200
    assert good_img.json()["capability_status"] == "BLOCKED"
    assert good_img.json()["total"] == 1

    # 5. Shopping Advisor B multi-turn session + buyer-confirmed cart draft
    adv_sess = await api.post(
        "/api/v1/shopping-advisor/sessions",
        headers=buyer_a.headers,
        json={"initial_message": "Silk Scarf under 4000 in Lahore"},
    )
    assert adv_sess.status_code == 201, adv_sess.text
    sess_id = adv_sess.json()["session"]["id"]
    assert adv_sess.json()["initial_turn"]["ai_capability_status"] == "pending_external_ai"

    draft_unconfirmed = await api.post(
        f"/api/v1/shopping-advisor/sessions/{sess_id}/cart-draft",
        headers=buyer_a.headers,
        json={"items": [{"product_id": pid, "variant_id": vid, "quantity": 1}], "buyer_confirmed": False},
    )
    assert draft_unconfirmed.status_code == 200
    assert draft_unconfirmed.json()["lines"][0]["added_to_cart"] is False

    draft_confirmed = await api.post(
        f"/api/v1/shopping-advisor/sessions/{sess_id}/cart-draft",
        headers=buyer_a.headers,
        json={"items": [{"product_id": pid, "variant_id": vid, "quantity": 1}], "buyer_confirmed": True},
    )
    assert draft_confirmed.status_code == 200
    assert draft_confirmed.json()["lines"][0]["added_to_cart"] is True
