"""Unit tests for Milestone E: modular AI provider & question classification."""

from __future__ import annotations

from app.services.ai_provider import RuleBasedCommunicationProvider


def test_rule_based_provider_reports_pending_external_ai():
    provider = RuleBasedCommunicationProvider()
    assert provider.ai_capability_status == "pending_external_ai"
    assert provider.provider_name == "rule_based_assistant"


def test_classify_all_supported_question_topics():
    p = RuleBasedCommunicationProvider()

    assert p.classify_question("Is this kurta still in stock?").topic == "availability"
    s = p.classify_question("Do you have size 39 available?")
    assert s.topic == "size" and s.requested_size == "39"

    c = p.classify_question("Is it available in maroon?")
    assert c.topic == "color" and c.requested_color == "Maroon"

    assert p.classify_question("What variants or options do you have?").topic == "variants"
    assert p.classify_question("What is the final price with discount?").topic == "price"

    d = p.classify_question("What are delivery charges to Lahore?")
    assert d.topic == "delivery" and d.requested_city == "Lahore"

    assert p.classify_question("What is the fabric material and battery spec?").topic == "specifications"
    assert p.classify_question("What is your return and exchange policy?").topic == "returns"
