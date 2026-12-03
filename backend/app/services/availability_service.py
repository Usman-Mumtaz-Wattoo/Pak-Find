"""Availability classification and variant attribute extraction (Milestone A)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, List, Literal, Optional, Tuple

from app.core.config import settings

AvailabilityStatus = Literal[
    "recently_confirmed",
    "confirmed_unavailable",
    "unconfirmed",
    "outdated",
]

# Canonical size tokens and aliases found in Pakistani retail variant titles.
_SIZE_ALIASES = {
    "xs": "XS",
    "x-small": "XS",
    "extra small": "XS",
    "s": "S",
    "small": "S",
    "m": "M",
    "med": "M",
    "medium": "M",
    "l": "L",
    "large": "L",
    "xl": "XL",
    "x-large": "XL",
    "xxl": "XXL",
    "2xl": "XXL",
    "xxxl": "XXXL",
    "3xl": "XXXL",
    "free size": "Free Size",
    "one size": "One Size",
    "unstitched": "Unstitched",
    "stitched": "Stitched",
}

_NUMERIC_SIZE_RE = re.compile(r"\b(?:size\s*)?(2[6-9]|3[0-9]|4[0-8])\b", re.IGNORECASE)
_WORD_RE = re.compile(r"[a-zA-Z0-9-]+")

COLOR_LEXICON = {
    "black": "Black",
    "white": "White",
    "off-white": "Off-White",
    "ivory": "Ivory",
    "cream": "Cream",
    "beige": "Beige",
    "khaki": "Khaki",
    "brown": "Brown",
    "tan": "Tan",
    "red": "Red",
    "maroon": "Maroon",
    "crimson": "Crimson",
    "rust": "Rust",
    "pink": "Pink",
    "rose": "Rose",
    "magenta": "Magenta",
    "purple": "Purple",
    "plum": "Plum",
    "lavender": "Lavender",
    "blue": "Blue",
    "navy": "Navy",
    "sky": "Sky Blue",
    "teal": "Teal",
    "turquoise": "Turquoise",
    "green": "Green",
    "emerald": "Emerald",
    "olive": "Olive",
    "mint": "Mint",
    "yellow": "Yellow",
    "mustard": "Mustard",
    "gold": "Gold",
    "golden": "Gold",
    "orange": "Orange",
    "peach": "Peach",
    "grey": "Grey",
    "gray": "Grey",
    "charcoal": "Charcoal",
    "silver": "Silver",
}


@dataclass(frozen=True)
class AvailabilityAssessment:
    """Structured availability classification without fabricating real-time claims."""

    in_stock: bool
    status: AvailabilityStatus
    confirmed_at: Optional[datetime]
    source: Optional[str]


def _safe_attr(obj: object, name: str):
    """Read an attribute without triggering a lazy load on deferred ORM columns."""
    try:
        from sqlalchemy import inspect as sa_inspect

        state = sa_inspect(obj, raiseerr=False)
        if state is not None and name in state.unloaded:
            return None
    except Exception:
        pass
    return getattr(obj, name, None)


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def extract_variant_attributes(variants: Iterable[object]) -> Tuple[List[str], List[str]]:
    """Extract sorted unique available sizes and colors from active in-stock variants."""
    sizes: List[str] = []
    colors: List[str] = []
    seen_sizes: set[str] = set()
    seen_colors: set[str] = set()

    for v in variants or ():
        if not getattr(v, "is_active", False) or getattr(v, "stock_quantity", 0) <= 0:
            continue
        title = (getattr(v, "title", None) or "").strip()
        if not title or title.lower() == "default":
            continue
        lower = title.lower()

        # Multi-word size aliases first
        for alias, canonical in _SIZE_ALIASES.items():
            if " " in alias and alias in lower and canonical not in seen_sizes:
                seen_sizes.add(canonical)
                sizes.append(canonical)

        # Numeric sizes (e.g. Size 39, 42)
        for m in _NUMERIC_SIZE_RE.finditer(lower):
            num = m.group(1)
            if num not in seen_sizes:
                seen_sizes.add(num)
                sizes.append(num)

        # Single-word tokens for sizes and colors
        for tok in _WORD_RE.findall(lower):
            if tok in _SIZE_ALIASES:
                canonical = _SIZE_ALIASES[tok]
                if canonical not in seen_sizes:
                    seen_sizes.add(canonical)
                    sizes.append(canonical)
            if tok in COLOR_LEXICON:
                canonical_color = COLOR_LEXICON[tok]
                if canonical_color not in seen_colors:
                    seen_colors.add(canonical_color)
                    colors.append(canonical_color)

    return sizes, colors


def compute_product_availability(
    product: object,
    *,
    now: Optional[datetime] = None,
) -> AvailabilityAssessment:
    """Classify local-shop product availability using actual confirmation timestamps.

    Never claims ``recently_confirmed`` from raw database stock alone unless
    ``stock_confirmed_at`` is present and within ``AVAILABILITY_RECENT_DAYS``.
    """
    ref_now = _ensure_utc(now) or datetime.now(timezone.utc)
    recent_cutoff = ref_now - timedelta(days=settings.AVAILABILITY_RECENT_DAYS)
    outdated_cutoff = ref_now - timedelta(days=settings.AVAILABILITY_OUTDATED_DAYS)

    variants = getattr(product, "variants", None) or []
    in_stock = any(
        getattr(v, "is_active", False) and getattr(v, "stock_quantity", 0) > 0
        for v in variants
    )

    confirmed_at = _ensure_utc(_safe_attr(product, "stock_confirmed_at"))
    confirmed_source = _safe_attr(product, "stock_confirmed_source")
    updated_at = _ensure_utc(getattr(product, "updated_at", None)) or _ensure_utc(
        getattr(product, "created_at", None)
    )

    if not in_stock:
        if confirmed_at is not None and confirmed_at >= outdated_cutoff:
            return AvailabilityAssessment(
                in_stock=False,
                status="confirmed_unavailable",
                confirmed_at=confirmed_at,
                source=confirmed_source or "seller_confirmation",
            )
        if updated_at is not None and updated_at < outdated_cutoff:
            return AvailabilityAssessment(
                in_stock=False,
                status="outdated",
                confirmed_at=confirmed_at,
                source=confirmed_source,
            )
        return AvailabilityAssessment(
            in_stock=False,
            status="confirmed_unavailable",
            confirmed_at=confirmed_at,
            source=confirmed_source or "inventory",
        )

    # in_stock is True
    if confirmed_at is not None:
        if confirmed_at >= recent_cutoff:
            return AvailabilityAssessment(
                in_stock=True,
                status="recently_confirmed",
                confirmed_at=confirmed_at,
                source=confirmed_source or "seller_confirmation",
            )
        if confirmed_at < outdated_cutoff:
            return AvailabilityAssessment(
                in_stock=True,
                status="outdated",
                confirmed_at=confirmed_at,
                source=confirmed_source,
            )
        return AvailabilityAssessment(
            in_stock=True,
            status="unconfirmed",
            confirmed_at=confirmed_at,
            source=confirmed_source,
        )

    # No explicit seller confirmation timestamp recorded
    if updated_at is not None and updated_at < outdated_cutoff:
        return AvailabilityAssessment(
            in_stock=True,
            status="outdated",
            confirmed_at=None,
            source=None,
        )
    return AvailabilityAssessment(
        in_stock=True,
        status="unconfirmed",
        confirmed_at=None,
        source=None,
    )


def compute_brand_availability(
    listing: object,
    *,
    now: Optional[datetime] = None,
) -> AvailabilityAssessment:
    """Classify external brand listing availability from ``last_verified_at``."""
    ref_now = _ensure_utc(now) or datetime.now(timezone.utc)
    recent_cutoff = ref_now - timedelta(days=settings.AVAILABILITY_RECENT_DAYS)
    outdated_cutoff = ref_now - timedelta(days=settings.AVAILABILITY_OUTDATED_DAYS)

    is_active = bool(getattr(listing, "is_active", False))
    verified_at = _ensure_utc(getattr(listing, "last_verified_at", None))
    source_type = getattr(listing, "source_type", None) or "brand_verified"

    if not is_active:
        return AvailabilityAssessment(
            in_stock=False,
            status="confirmed_unavailable",
            confirmed_at=verified_at,
            source=source_type,
        )
    if verified_at is not None and verified_at >= recent_cutoff:
        return AvailabilityAssessment(
            in_stock=True,
            status="recently_confirmed",
            confirmed_at=verified_at,
            source=source_type,
        )
    if verified_at is not None and verified_at < outdated_cutoff:
        return AvailabilityAssessment(
            in_stock=True,
            status="outdated",
            confirmed_at=verified_at,
            source=source_type,
        )
    return AvailabilityAssessment(
        in_stock=True,
        status="unconfirmed",
        confirmed_at=verified_at,
        source=source_type,
    )
