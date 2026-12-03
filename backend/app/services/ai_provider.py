"""Modular AI Provider interface for Buyer-Seller Communication Assistant (Milestone E).

When no external LLM provider is configured, the deterministic rule-based provider
handles question classification and inventory lookup while clearly reporting
``ai_capability_status="pending_external_ai"``. It never fabricates seller replies.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, Optional, Protocol

from app.services.availability_service import COLOR_LEXICON
from app.services.query_parser import KNOWN_CITIES

QuestionTopic = Literal[
    "availability",
    "size",
    "color",
    "variants",
    "price",
    "delivery",
    "specifications",
    "returns",
    "general",
]


@dataclass(frozen=True)
class QuestionAnalysis:
    """Structured interpretation of a buyer's product question."""

    topic: QuestionTopic
    requested_size: Optional[str] = None
    requested_color: Optional[str] = None
    requested_city: Optional[str] = None
    provider_name: str = "rule_based_assistant"
    ai_capability_status: str = "pending_external_ai"


class AIProvider(Protocol):
    """Pluggable provider interface for natural-language product Q&A."""

    provider_name: str
    ai_capability_status: str

    def classify_question(self, question: str) -> QuestionAnalysis: ...


_SIZE_RE = re.compile(
    r"\b(?:size\s*[:\-]?\s*)?(xs|s|m|l|xl|xxl|2xl|xxxl|small|medium|large|\d{2})\b",
    re.IGNORECASE,
)


class RuleBasedCommunicationProvider:
    """Deterministic fallback provider when no external AI service is configured."""

    provider_name: str = "rule_based_assistant"
    ai_capability_status: str = "pending_external_ai"

    def classify_question(self, question: str) -> QuestionAnalysis:
        lower = (question or "").strip().lower()

        requested_color: Optional[str] = None
        for tok in re.findall(r"[a-zA-Z-]+", lower):
            if tok in COLOR_LEXICON:
                requested_color = COLOR_LEXICON[tok]
                break

        requested_size: Optional[str] = None
        m_size = _SIZE_RE.search(lower)
        if m_size:
            raw = m_size.group(1).lower()
            size_map = {"small": "S", "medium": "M", "large": "L"}
            requested_size = size_map.get(raw, raw.upper())

        requested_city: Optional[str] = None
        for c_key, c_val in KNOWN_CITIES.items():
            if re.search(rf"\b{re.escape(c_key)}\b", lower):
                requested_city = c_val
                break

        topic: QuestionTopic = "general"
        if any(w in lower for w in ("return", "refund", "exchange", "warranty")):
            topic = "returns"
        elif any(w in lower for w in ("deliver", "shipping", "courier", "fee", "charges", "days", "cod")):
            topic = "delivery"
        elif any(w in lower for w in ("price", "cost", "discount", "bargain", "rs", "pkr")):
            topic = "price"
        elif any(w in lower for w in ("size", "fit", "measurement", "small", "medium", "large")) or requested_size:
            topic = "size"
        elif any(w in lower for w in ("color", "colour", "shade")) or requested_color:
            topic = "color"
        elif any(w in lower for w in ("variant", "option", "version", "edition")):
            topic = "variants"
        elif any(w in lower for w in ("fabric", "material", "spec", "battery", "camera", "ram", "storage", "cotton", "lawn")):
            topic = "specifications"
        elif any(w in lower for w in ("available", "stock", "in stock", "left", "ready", "confirm")):
            topic = "availability"

        return QuestionAnalysis(
            topic=topic,
            requested_size=requested_size,
            requested_color=requested_color,
            requested_city=requested_city,
            provider_name=self.provider_name,
            ai_capability_status=self.ai_capability_status,
        )


_active_provider: AIProvider = RuleBasedCommunicationProvider()


def get_ai_provider() -> AIProvider:
    """Return the configured AI communication provider."""
    return _active_provider
