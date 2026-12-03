"""Integration tests against real PostgreSQL (pakfind_test) for Combined Phase 2 + 3."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import pytest

from app.models.brand_listing import BrandListing

from .conftest import create_product, register

pytestmark = pytest.mark.integration


async def test_phase2_unified_nlp_search_and_delivery_total_cost(api, db_maker, world):
    w = await world()
    seller = w["seller"]
    cat_id = w["category_id"]
    khaadi_id = w["brands"]["Khaadi"]["id"]

    # Approve Khaadi brand so local shop can tag it as independent reseller
    from sqlalchemy import text
    async with db_maker() as db:
        await db.execute(text("UPDATE brands SET is_verified = true WHERE id = :bid"), {"bid": khaadi_id})
        await db.commit()

    # Seller in world() has Lahore/Gulberg delivery zone with fee_paisa=20000 (Rs 200)
    prod = await create_product(
        api,
        seller,
        cat_id,
        title="Black Cotton Kurta Formal",
        price=350_000,
        brand_id=khaadi_id,
        description="Embroidered wedding black cotton kurta",
        variants=[
            {"sku": "BLK-M-01", "title": "Black / Medium", "price_paisa": 350_000, "stock_quantity": 4},
        ],
    )

    # Add an official brand listing for Khaadi
    async with db_maker() as db:
        bl = BrandListing(
            brand_id=khaadi_id,
            category_id=cat_id,
            title="Khaadi Official Black Kurta",
            slug="khaadi-official-black-kurta",
            description="Official Khaadi black cotton kurta",
            price_paisa=420_000,
            external_url="https://www.khaadi.com/black-kurta",
            source_type="official_website",
            source_reference="https://www.khaadi.com",
            last_verified_at=datetime.now(timezone.utc) - timedelta(days=1),
            is_active=True,
        )
        db.add(bl)
        await db.commit()

    # 1. Natural language search: "Black kurta under Rs. 5000."
    r = await api.get("/api/v1/search/products", params={"query": "Black kurta under Rs. 5000.", "sort_by": "price_asc"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["applied_filters"]["color"] == "Black"
    assert data["applied_filters"]["max_price_paisa"] == 500_000
    assert data["total"] == 2
    listing_types = {item["listing_type"] for item in data["items"]}
    assert listing_types == {"local_shop", "official_brand"}

    local_item = next(i for i in data["items"] if i["listing_type"] == "local_shop")
    assert local_item["id"] == prod["id"]
    assert local_item["availability_status"] == "unconfirmed"
    assert local_item["available_sizes"] == ["M"]
    assert local_item["available_colors"] == ["Black"]
    assert local_item["estimated_delivery_paisa"] == 20_000
    assert local_item["estimated_total_paisa"] == 370_000
    assert local_item["delivery_status"] == "known"

    brand_item = next(i for i in data["items"] if i["listing_type"] == "official_brand")
    assert brand_item["purchase_mode"] == "external_brand_site"
    assert brand_item["external_url"] == "https://www.khaadi.com/black-kurta"
    assert brand_item["availability_status"] == "recently_confirmed"
    assert brand_item["delivery_status"] == "external_brand"

    # 2. Filter by listing_type=official_brand
    r_brand = await api.get("/api/v1/search/products", params={"query": "kurta", "listing_type": "official_brand"})
    assert r_brand.status_code == 200
    assert len(r_brand.json()["items"]) == 1
    assert r_brand.json()["items"][0]["listing_type"] == "official_brand"


async def test_phase3_assistant_and_seller_confirmation_workflow(api, db_maker, world):
    w = await world()
    seller = w["seller"]
    buyer = w["buyer"]
    cat_id = w["category_id"]

    other_seller = await register(api, "other_p3@test.pk", role="seller")
    r_onb = await api.post(
        "/api/v1/sellers/onboard",
        headers=other_seller.headers,
        json={
            "business_name": "Other Shop",
            "city": "Karachi",
            "primary_area": "Clifton",
            "delivery_zones": [{"city": "Karachi", "area_name": "Clifton", "delivery_fee_paisa": 15000}],
        },
    )
    assert r_onb.status_code == 201, r_onb.text

    prod = await create_product(
        api,
        seller,
        cat_id,
        title="White Sneakers",
        price=450_000,
        description="Comfortable white sneakers",
        variants=[
            {"sku": "SNK-39", "title": "White / Size 39", "price_paisa": 450_000, "stock_quantity": 2},
        ],
    )

    # 1. Buyer asks about size 39 availability when stock is unconfirmed -> creates seller confirmation request
    r_ask = await api.post(
        "/api/v1/assistant/ask",
        headers=buyer.headers,
        json={"product_id": prod["id"], "question": "Is size 39 available in white?"},
    )
    assert r_ask.status_code == 200, r_ask.text
    ask_data = r_ask.json()
    assert ask_data["resolution_status"] == "awaiting_seller_confirmation"
    assert ask_data["seller_confirmation_requested"] is True
    assert ask_data["duplicate_prevented"] is False
    assert ask_data["availability_status"] == "unconfirmed"
    assert ask_data["ai_capability_status"] == "pending_external_ai"
    enquiry_id = ask_data["enquiry_id"]
    assert enquiry_id is not None

    # 2. Duplicate request for same product + topic is prevented
    r_dup = await api.post(
        "/api/v1/assistant/ask",
        headers=buyer.headers,
        json={"product_id": prod["id"], "question": "Checking again, is size 39 in stock?"},
    )
    assert r_dup.status_code == 200
    assert r_dup.json()["duplicate_prevented"] is True
    assert r_dup.json()["enquiry_id"] == enquiry_id

    # 3. Other seller cannot confirm (403)
    r_forbid = await api.post(
        f"/api/v1/enquiries/{enquiry_id}/confirm",
        headers=other_seller.headers,
        json={"confirmed_available": True, "message_body": "Not mine"},
    )
    assert r_forbid.status_code == 403

    # 4. Owning seller confirms availability + replies
    r_confirm = await api.post(
        f"/api/v1/enquiries/{enquiry_id}/confirm",
        headers=seller.headers,
        json={"confirmed_available": True, "message_body": "Yes, size 39 white is ready to ship today!"},
    )
    assert r_confirm.status_code == 200, r_confirm.text
    conf_data = r_confirm.json()
    assert conf_data["status"] == "confirmed"
    assert conf_data["confirmed_available"] is True
    assert conf_data["confirmed_at"] is not None
    assert conf_data["confirmation_source"] == "seller_dashboard"
    assert len(conf_data["messages"]) == 2

    # 5. Subsequent buyer question on size 39 now answers directly from verified listing!
    r_ask2 = await api.post(
        "/api/v1/assistant/ask",
        headers=buyer.headers,
        json={"product_id": prod["id"], "question": "Is size 39 in stock?"},
    )
    assert r_ask2.status_code == 200
    assert r_ask2.json()["resolution_status"] == "answered_from_verified_listing"
    assert r_ask2.json()["availability_status"] == "recently_confirmed"
    assert r_ask2.json()["seller_confirmation_requested"] is False

    # 6. Direct seller dashboard confirmation endpoint works & enforces ownership
    r_direct_403 = await api.post(
        f"/api/v1/products/{prod['id']}/confirm-availability",
        headers=other_seller.headers,
        json={"in_stock": False},
    )
    assert r_direct_403.status_code == 403

    r_direct_ok = await api.post(
        f"/api/v1/products/{prod['id']}/confirm-availability",
        headers=seller.headers,
        json={"in_stock": False},
    )
    assert r_direct_ok.status_code == 200
    assert r_direct_ok.json()["availability_status"] == "confirmed_unavailable"
