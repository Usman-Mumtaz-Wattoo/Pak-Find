"""Unit tests for Milestone A: availability classification and variant attribute extraction."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.services.availability_service import (
    compute_brand_availability,
    compute_product_availability,
    extract_variant_attributes,
)


def _variant(title: str, stock: int, active: bool = True):
    return SimpleNamespace(title=title, stock_quantity=stock, is_active=active)


def test_extract_variant_attributes_parses_sizes_and_colors():
    variants = [
        _variant("Black / Medium", 3),
        _variant("Maroon - Large", 2),
        _variant("White / Size 39", 0),  # out of stock: excluded
        _variant("Navy / XL", 1, active=False),  # inactive: excluded
        _variant("Default", 5),
    ]
    sizes, colors = extract_variant_attributes(variants)
    assert sizes == ["M", "L"]
    assert colors == ["Black", "Maroon"]


def test_extract_variant_attributes_numeric_sizes():
    variants = [_variant("White Sneakers Size 39", 4), _variant("White Sneakers 42", 1)]
    sizes, colors = extract_variant_attributes(variants)
    assert sizes == ["39", "42"]
    assert colors == ["White"]


def test_availability_recently_confirmed_requires_explicit_timestamp():
    now = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)
    prod = SimpleNamespace(
        variants=[_variant("Red / M", 5)],
        stock_confirmed_at=now - timedelta(days=2),
        stock_confirmed_source="seller_dashboard",
        updated_at=now - timedelta(days=2),
        created_at=now - timedelta(days=10),
    )
    res = compute_product_availability(prod, now=now)
    assert res.in_stock is True
    assert res.status == "recently_confirmed"
    assert res.source == "seller_dashboard"


def test_availability_in_stock_without_confirmation_is_unconfirmed():
    now = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)
    prod = SimpleNamespace(
        variants=[_variant("Default", 5)],
        stock_confirmed_at=None,
        stock_confirmed_source=None,
        updated_at=now - timedelta(days=2),
        created_at=now - timedelta(days=2),
    )
    res = compute_product_availability(prod, now=now)
    assert res.in_stock is True
    assert res.status == "unconfirmed"
    assert res.confirmed_at is None


def test_availability_stale_listing_is_outdated():
    now = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)
    prod = SimpleNamespace(
        variants=[_variant("Default", 5)],
        stock_confirmed_at=now - timedelta(days=45),
        stock_confirmed_source="seller_dashboard",
        updated_at=now - timedelta(days=45),
        created_at=now - timedelta(days=60),
    )
    res = compute_product_availability(prod, now=now)
    assert res.in_stock is True
    assert res.status == "outdated"


def test_availability_zero_stock_is_confirmed_unavailable():
    now = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)
    prod = SimpleNamespace(
        variants=[_variant("Default", 0)],
        stock_confirmed_at=now - timedelta(days=1),
        stock_confirmed_source="seller_enquiry_reply",
        updated_at=now - timedelta(days=1),
        created_at=now - timedelta(days=10),
    )
    res = compute_product_availability(prod, now=now)
    assert res.in_stock is False
    assert res.status == "confirmed_unavailable"
    assert res.source == "seller_enquiry_reply"


def test_brand_availability_uses_last_verified_at():
    now = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)
    fresh = SimpleNamespace(is_active=True, last_verified_at=now - timedelta(days=1), source_type="official_website")
    stale = SimpleNamespace(is_active=True, last_verified_at=now - timedelta(days=40), source_type="official_website")
    inactive = SimpleNamespace(is_active=False, last_verified_at=now, source_type="official_website")

    assert compute_brand_availability(fresh, now=now).status == "recently_confirmed"
    assert compute_brand_availability(stale, now=now).status == "outdated"
    assert compute_brand_availability(inactive, now=now).status == "confirmed_unavailable"
