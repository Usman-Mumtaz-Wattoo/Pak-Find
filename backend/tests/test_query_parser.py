"""Unit tests for Milestone B: deterministic natural-language query parser."""

from __future__ import annotations

from app.services.query_parser import parse_natural_query


def test_parse_black_kurta_under_5000():
    res = parse_natural_query("Black kurta under Rs. 5000.")
    assert res is not None
    assert res.parser_mode == "rule_based"
    assert res.color == "Black"
    assert res.max_price_paisa == 500_000
    assert res.product_type == "kurta"
    assert res.category_hint == "fashion-clothing"
    assert "kurta" in res.residual_query.lower()


def test_parse_white_shoes_size_39():
    res = parse_natural_query("White shoes size 39.")
    assert res is not None
    assert res.color == "White"
    assert res.size == "39"
    assert res.product_type == "shoes"
    assert res.category_hint == "shoes-footwear"


def test_parse_wedding_outfit_maroon_under_10000():
    res = parse_natural_query("Wedding outfit in maroon under Rs. 10000.")
    assert res is not None
    assert res.occasion == "wedding"
    assert res.color == "Maroon"
    assert res.max_price_paisa == 1_000_000
    assert res.product_type == "outfit"


def test_parse_affordable_samsung_phone_with_good_battery():
    res = parse_natural_query("Affordable Samsung phone with good battery.")
    assert res is not None
    assert res.budget_preference == "affordable"
    assert res.brand_hint == "samsung"
    assert res.product_type == "phone"
    assert res.category_hint == "electronics-gadgets"
    assert "good battery" in res.specifications


def test_parse_price_range_and_city_and_k_notation():
    res = parse_natural_query("Embroidered lawn kurta between 2k and 4.5k medium in Lahore")
    assert res is not None
    assert res.style == "embroidered"
    assert res.min_price_paisa == 200_000
    assert res.max_price_paisa == 450_000
    assert res.size == "M"
    assert res.city == "Lahore"
    assert "lawn" in res.specifications
