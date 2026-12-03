"""Unit tests for Milestones C & D: unified discovery and delivery-inclusive comparison."""

from __future__ import annotations

from app.schemas.search import DeliveryAreaSummary
from app.services.search_service import _compute_delivery_summary


def test_delivery_summary_matches_requested_city_and_area():
    areas = [
        DeliveryAreaSummary(city="Lahore", area="DHA", fee_paisa=20_000, estimated_days=1),
        DeliveryAreaSummary(city="Lahore", area="Gulberg", fee_paisa=15_000, estimated_days=1),
        DeliveryAreaSummary(city="Karachi", area="Clifton", fee_paisa=35_000, estimated_days=3),
    ]
    fee, total, status = _compute_delivery_summary(areas, False, 250_000, "Lahore", "Gulberg")
    assert fee == 15_000
    assert total == 265_000
    assert status == "known"


def test_delivery_summary_falls_back_to_min_fee():
    areas = [
        DeliveryAreaSummary(city="Lahore", area="DHA", fee_paisa=20_000),
        DeliveryAreaSummary(city="Karachi", area="Clifton", fee_paisa=35_000),
    ]
    fee, total, status = _compute_delivery_summary(areas, False, 200_000, None, None)
    assert fee == 20_000
    assert total == 220_000
    assert status == "known"


def test_delivery_summary_pickup_only_when_no_delivery_areas():
    fee, total, status = _compute_delivery_summary([], True, 180_000, None, None)
    assert fee == 0
    assert total == 180_000
    assert status == "pickup_only"


def test_delivery_summary_unknown_when_no_delivery_or_pickup():
    fee, total, status = _compute_delivery_summary([], False, 180_000, None, None)
    assert fee is None
    assert total is None
    assert status == "unknown"
