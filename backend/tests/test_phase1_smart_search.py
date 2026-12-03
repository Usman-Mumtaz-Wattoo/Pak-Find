"""Comprehensive Phase 1 tests for Smart Search, Roman Urdu NLP, Relevance Ranking, Price Comparison & URL Extraction."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.api.v1.endpoints.products import compare_products
from app.schemas.search import ProductSearchSummary
from app.services import url_search_service
from app.services.query_parser import parse_natural_query
from app.services.search_service import compute_relevance_score, escape_like


class TestNaturalLanguageAndRomanUrduParser:
    def test_white_sneakers_for_men_under_8000(self):
        res = parse_natural_query("White sneakers for men under 8000")
        assert res is not None
        assert res.color == "White"
        assert res.product_type == "sneakers"
        assert res.category_hint == "shoes-footwear"
        assert res.gender == "men"
        assert res.max_price_paisa == 800_000

    def test_gift_for_mother_under_3000(self):
        res = parse_natural_query("Gift for my mother under 3000")
        assert res is not None
        assert res.occasion == "gift"
        assert res.recipient == "mother"
        assert res.max_price_paisa == 300_000

    def test_wedding_dress_in_lahore(self):
        res = parse_natural_query("Wedding dress in Lahore")
        assert res is not None
        assert res.occasion == "wedding"
        assert res.product_type == "dress"
        assert res.city == "Lahore"

    def test_best_skincare_for_oily_skin(self):
        res = parse_natural_query("Best skincare products for oily skin")
        assert res is not None
        assert res.category_hint == "beauty-skincare"
        assert res.use_case == "oily skin"

    def test_laptop_for_university(self):
        res = parse_natural_query("Laptop for university")
        assert res is not None
        assert res.product_type == "laptop"
        assert res.category_hint == "electronics-gadgets"
        assert res.use_case == "university"
        assert res.residual_query.lower() == "laptop"

    def test_affordable_pakistani_clothing_brands(self):
        res = parse_natural_query("Affordable Pakistani clothing brands")
        assert res is not None
        assert res.budget_preference == "affordable"
        assert res.category_hint == "fashion-clothing"
        assert res.seller_type_hint == "official_brand"

    def test_shoes_available_near_me(self):
        res = parse_natural_query("Shoes available near me")
        assert res is not None
        assert res.product_type == "shoes"
        assert res.availability_intent == "in_stock"
        assert res.residual_query.lower() == "shoes"

    def test_red_formal_dress_size_medium(self):
        res = parse_natural_query("Red formal dress size medium")
        assert res is not None
        assert res.color == "Red"
        assert res.occasion == "formal"
        assert res.product_type == "dress"
        assert res.size == "M"

    def test_samsung_phone_good_camera_under_60000(self):
        res = parse_natural_query("Samsung phone with good camera under 60000")
        assert res is not None
        assert res.brand_hint == "samsung"
        assert res.product_type == "phone"
        assert "camera" in res.specifications
        assert res.max_price_paisa == 6_000_000

    def test_winter_clothes_for_women(self):
        res = parse_natural_query("Winter clothes for women")
        assert res is not None
        assert res.gender == "women"
        assert res.use_case == "winter"
        assert res.category_hint == "fashion-clothing"

    def test_roman_urdu_gift_2000_ke_andar(self):
        res = parse_natural_query("Achha sa gift 2000 ke andar")
        assert res is not None
        assert res.occasion == "gift"
        assert res.max_price_paisa == 200_000
        assert "gift" in res.residual_query.lower()

    def test_roman_urdu_lahore_mein_black_shoes(self):
        res = parse_natural_query("Lahore mein black shoes")
        assert res is not None
        assert res.city == "Lahore"
        assert res.color == "Black"
        assert res.product_type == "shoes"
        assert res.residual_query.lower() == "black shoes"

    def test_roman_urdu_5_hazar_tak_ladies_handbag(self):
        res = parse_natural_query("5 hazar tak ladies handbag")
        assert res is not None
        assert res.max_price_paisa == 500_000
        assert res.gender == "women"
        assert res.product_type == "handbag"
        assert res.category_hint == "accessories"

    def test_empty_and_whitespace_returns_none(self):
        assert parse_natural_query("") is None
        assert parse_natural_query("   ") is None
        assert parse_natural_query(None) is None


class TestRelevanceScoringAndEscaping:
    def test_escape_like_escapes_wildcards(self):
        assert escape_like("100%_off\\test") == "100\\%\\_off\\\\test"

    def test_relevance_score_prefers_exact_match_in_budget_and_confirmed(self):
        parsed = parse_natural_query("Black kurta under 5000 in Lahore")
        strong = ProductSearchSummary(
            id=uuid.uuid4(),
            title="Black Kurta",
            slug="black-kurta",
            base_price_paisa=350_000,
            seller_name="Lahore Loom",
            seller_city="Lahore",
            seller_area="Gulberg",
            seller_verification_status="verified",
            in_stock=True,
            availability_status="recently_confirmed",
            available_colors=["Black"],
            category_name="Fashion & Clothing",
            primary_image_url="https://img.pakfind.pk/1.jpg",
        )
        weak = ProductSearchSummary(
            id=uuid.uuid4(),
            title="Blue Shawl",
            slug="blue-shawl",
            base_price_paisa=900_000,
            seller_name="Karachi Shop",
            seller_city="Karachi",
            seller_area="Clifton",
            seller_verification_status="verified",
            in_stock=False,
            availability_status="confirmed_unavailable",
            available_colors=["Blue"],
            category_name="Accessories",
            primary_image_url=None,
        )
        s1 = compute_relevance_score(
            strong,
            query="Black kurta under 5000 in Lahore",
            parsed=parsed,
            effective_city="Lahore",
            effective_max_price=500_000,
            effective_color="Black",
            effective_size=None,
        )
        s2 = compute_relevance_score(
            weak,
            query="Black kurta under 5000 in Lahore",
            parsed=parsed,
            effective_city="Lahore",
            effective_max_price=500_000,
            effective_color="Black",
            effective_size=None,
        )
        assert s1 > s2


class TestPriceComparisonAndUrlExtraction:
    def test_url_metadata_extracts_unverified_price(self):
        html_doc = """
        <html><head>
          <meta property="og:title" content="Lawn 3PC Suit" />
          <meta property="product:price:amount" content="4500" />
          <meta property="product:price:currency" content="PKR" />
        </head></html>
        """
        meta = url_search_service.extract_html_metadata(html_doc, "https://brand.pk/suit")
        assert meta.extracted_price_text == "4500"
        assert meta.extracted_currency == "PKR"

    @pytest.mark.asyncio
    async def test_compare_products_fair_cheapest_guard(self):
        id1, id2 = uuid.uuid4(), uuid.uuid4()
        cat_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        def _make_prod(pid, seller_name, price_paisa, zone_fee):
            zone = SimpleNamespace(city="Lahore", area_name="DHA", delivery_fee_paisa=zone_fee, estimated_delivery_days=1)
            seller = SimpleNamespace(
                id=uuid.uuid4(),
                business_name=seller_name,
                city="Lahore",
                slug=seller_name.lower().replace(" ", "-"),
                pickup_enabled=False,
                pickup_address=None,
                delivery_zones=[zone] if zone_fee is not None else [],
                verification_status="verified",
            )
            variant = SimpleNamespace(
                id=uuid.uuid4(),
                product_id=pid,
                sku=f"SKU-{pid.hex[:6]}",
                title="Default",
                price_paisa=price_paisa,
                stock_quantity=5,
                is_active=True,
                is_default=True,
                min_bargain_price_paisa=None,
            )
            return SimpleNamespace(
                id=pid,
                seller_id=seller.id,
                category_id=cat_id,
                brand_id=None,
                title=f"Product {seller_name}",
                slug=f"prod-{pid.hex[:6]}",
                description="Test product description",
                base_price_paisa=price_paisa,
                has_variants=False,
                is_published=True,
                is_active=True,
                bargaining_enabled=True,
                stock_confirmed_at=now,
                stock_confirmed_source="seller_dashboard",
                created_at=now,
                updated_at=now,
                seller_profile=seller,
                category=SimpleNamespace(id=cat_id, name="Clothing", slug="clothing"),
                brand=None,
                variants=[variant],
                images=[],
            )

        # Seller A has lower base price (3000) + 500 delivery = 3500
        # Seller B has higher base price (3200) + 100 delivery = 3300 -> cheapest total!
        p1 = _make_prod(id1, "Seller A", 300_000, 50_000)
        p2 = _make_prod(id2, "Seller B", 320_000, 10_000)

        with (
            patch("app.services.product_service.get_public_products_by_ids", return_value=[p1, p2]),
            patch("app.services.review_service.summary", return_value=SimpleNamespace(average=4.5, count=2)),
        ):
            res = await compare_products(ids=[id1, id2], city="Lahore", area="DHA", db=AsyncMock())

        assert res[0].estimated_total_paisa == 350_000
        assert res[1].estimated_total_paisa == 330_000
        assert res[0].is_cheapest_total is False
        assert res[1].is_cheapest_total is True

        # If one seller has unknown delivery fee, is_cheapest_total must be None (never guessed)
        p2_unknown = _make_prod(id2, "Seller B", 320_000, None)
        with (
            patch("app.services.product_service.get_public_products_by_ids", return_value=[p1, p2_unknown]),
            patch("app.services.review_service.summary", return_value=SimpleNamespace(average=4.5, count=2)),
        ):
            res_unk = await compare_products(ids=[id1, id2], city="Lahore", area="DHA", db=AsyncMock())

        assert res_unk[0].is_cheapest_total is None
        assert res_unk[1].is_cheapest_total is None
        assert any("unknown" in w.lower() for w in res_unk[0].comparison_warnings)
