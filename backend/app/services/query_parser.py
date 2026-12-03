"""Deterministic natural-language requirement extractor for PakFind search (Milestone B / Phase 1).

Supports English and Roman Urdu / Urdu retail queries (budget, city, gender,
category, brand, color, size, material, occasion, recipient, use case, and
availability intent). Designed with a modular ``QueryInterpreter`` protocol so
an AI-powered interpreter can be plugged in without changing ``search_service``
or API routes. Never depends on an unavailable external AI API.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Protocol

from app.schemas.limits import MAX_PAISA
from app.services.availability_service import COLOR_LEXICON

_PKR_UNIT = r"(?:rs\.?|pkr|rupees?|rupay|rupaiye)?"
_NUM = r"(\d[\d,]*(?:\.\d+)?)\s*(k|hazar|hazaar)?"

_BETWEEN_RE = re.compile(
    rf"\b(?:between|from)\s+{_PKR_UNIT}\s*{_NUM}\s+(?:to|and|-)\s+{_PKR_UNIT}\s*{_NUM}\b",
    re.IGNORECASE,
)
# Supports English ("under 5000", "below Rs 5k") and Roman Urdu ("2000 ke andar", "5 hazar tak")
_UNDER_RE = re.compile(
    rf"\b(?:under|below|less\s+than|max|upto|up\s+to|within|budget(?:\s+of)?)\s+{_PKR_UNIT}\s*{_NUM}\b"
    rf"|\b{_PKR_UNIT}\s*{_NUM}\s*(?:ke\s+andar|k\s+andar|say\s+kam|se\s+kam|tak|mein)\b",
    re.IGNORECASE,
)
_ABOVE_RE = re.compile(
    rf"\b(?:above|over|more\s+than|min|minimum|starting\s+from)\s+{_PKR_UNIT}\s*{_NUM}\b"
    rf"|\b{_PKR_UNIT}\s*{_NUM}\s*(?:se\s+zyada|say\s+zyada|se\s+upar|say\s+upar)\b",
    re.IGNORECASE,
)
_SIZE_EXPLICIT_RE = re.compile(
    r"\bsize\s*[:\-]?\s*(xs|s|m|l|xl|xxl|2xl|xxxl|3xl|small|medium|large|free\s*size|\d{2})\b",
    re.IGNORECASE,
)
_SIZE_WORD_RE = re.compile(
    r"\b(x-?small|extra\s+small|small|medium|large|x-?large|xxl|2xl|xxxl|3xl|unstitched|stitched)\b",
    re.IGNORECASE,
)

_SIZE_CANONICAL = {
    "xs": "XS",
    "x-small": "XS",
    "extra small": "XS",
    "s": "S",
    "small": "S",
    "m": "M",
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
    "unstitched": "Unstitched",
    "stitched": "Stitched",
}

KNOWN_CITIES = {
    "lahore": "Lahore",
    "karachi": "Karachi",
    "islamabad": "Islamabad",
    "rawalpindi": "Rawalpindi",
    "pindi": "Rawalpindi",
    "faisalabad": "Faisalabad",
    "multan": "Multan",
    "peshawar": "Peshawar",
    "quetta": "Quetta",
    "sialkot": "Sialkot",
    "gujranwala": "Gujranwala",
    "hyderabad": "Hyderabad",
    "bahawalpur": "Bahawalpur",
    "abbottabad": "Abbottabad",
}

KNOWN_BRANDS = {
    "khaadi": "khaadi",
    "sapphire": "sapphire",
    "ethnic": "ethnic",
    "gul ahmed": "gul-ahmed",
    "gul-ahmed": "gul-ahmed",
    "junaid jamshed": "junaid-jamshed",
    "j.": "junaid-jamshed",
    "nishat": "nishat-linen",
    "nishat linen": "nishat-linen",
    "sana safinaz": "sana-safinaz",
    "alkaram": "alkaram",
    "maria b": "maria-b",
    "bonanza": "bonanza",
    "outfitters": "outfitters",
    "samsung": "samsung",
    "apple": "apple",
    "iphone": "apple",
    "xiaomi": "xiaomi",
    "redmi": "xiaomi",
    "oppo": "oppo",
    "vivo": "vivo",
    "infinix": "infinix",
    "tecno": "tecno",
    "dell": "dell",
    "hp": "hp",
    "lenovo": "lenovo",
    "bata": "bata",
    "servis": "servis",
    "ndure": "ndure",
    "borjan": "borjan",
    "stylo": "stylo",
    "metro": "metro",
}

CATEGORY_HINTS = {
    "kurta": "fashion-clothing",
    "kameez": "fashion-clothing",
    "shalwar": "fashion-clothing",
    "kapray": "fashion-clothing",
    "kapde": "fashion-clothing",
    "clothing": "fashion-clothing",
    "clothes": "fashion-clothing",
    "outfit": "fashion-clothing",
    "suit": "fashion-clothing",
    "dress": "fashion-clothing",
    "shirt": "fashion-clothing",
    "lawn": "fashion-clothing",
    "dupatta": "fashion-clothing",
    "jacket": "fashion-clothing",
    "sweater": "fashion-clothing",
    "hoodie": "fashion-clothing",
    "shoes": "shoes-footwear",
    "jootay": "shoes-footwear",
    "joota": "shoes-footwear",
    "sneakers": "shoes-footwear",
    "sandals": "shoes-footwear",
    "khussa": "shoes-footwear",
    "chappal": "shoes-footwear",
    "heels": "shoes-footwear",
    "phone": "electronics-gadgets",
    "smartphone": "electronics-gadgets",
    "mobile": "electronics-gadgets",
    "laptop": "electronics-gadgets",
    "earbuds": "electronics-gadgets",
    "charger": "electronics-gadgets",
    "skincare": "beauty-skincare",
    "serum": "beauty-skincare",
    "cream": "beauty-skincare",
    "cleanser": "beauty-skincare",
    "facewash": "beauty-skincare",
    "perfume": "beauty-skincare",
    "rice": "groceries",
    "basmati": "groceries",
    "tea": "groceries",
    "handbag": "accessories",
    "bag": "accessories",
    "purse": "accessories",
    "watch": "accessories",
    "jewellery": "accessories",
    "jewelry": "accessories",
}

GENDER_LEXICON = {
    "men": "men",
    "man": "men",
    "mens": "men",
    "men's": "men",
    "gents": "men",
    "mardana": "men",
    "boys": "boys",
    "boy": "boys",
    "women": "women",
    "woman": "women",
    "womens": "women",
    "women's": "women",
    "ladies": "women",
    "zanana": "women",
    "girls": "girls",
    "girl": "girls",
    "kids": "kids",
    "bachon": "kids",
    "unisex": "unisex",
}

RECIPIENTS = {
    "mother": "mother",
    "mom": "mother",
    "ammi": "mother",
    "ummi": "mother",
    "father": "father",
    "dad": "father",
    "abbu": "father",
    "wife": "wife",
    "husband": "husband",
    "sister": "sister",
    "brother": "brother",
    "friend": "friend",
}

USE_CASES = {
    "oily skin": "oily skin",
    "dry skin": "dry skin",
    "sensitive skin": "sensitive skin",
    "university": "university",
    "college": "university",
    "school": "school",
    "coding": "coding",
    "gaming": "gaming",
    "travel": "travel",
    "winter": "winter",
    "summer": "summer",
}

OCCASIONS = {
    "wedding": "wedding",
    "shaadi": "wedding",
    "shadi": "wedding",
    "bridal": "wedding",
    "mehndi": "wedding",
    "barat": "wedding",
    "walima": "wedding",
    "eid": "eid",
    "festive": "festive",
    "party": "party",
    "formal": "formal",
    "casual": "casual",
    "office": "office",
    "daily": "casual",
    "gym": "sports",
    "running": "sports",
    "gift": "gift",
    "tohfa": "gift",
}

STYLES = {
    "embroidered": "embroidered",
    "printed": "printed",
    "plain": "plain",
    "solid": "plain",
    "unstitched": "unstitched",
    "stitched": "stitched",
    "traditional": "traditional",
    "modern": "modern",
    "minimal": "minimal",
}

MATERIALS = (
    "cotton",
    "lawn",
    "silk",
    "chiffon",
    "linen",
    "khaddar",
    "karandi",
    "leather",
    "denim",
    "wool",
    "velvet",
)

SPECIFICATIONS = (
    "cotton",
    "lawn",
    "silk",
    "chiffon",
    "linen",
    "khaddar",
    "leather",
    "good battery",
    "battery",
    "camera",
    "5g",
    "amoled",
    "fast charging",
    "waterproof",
    "128gb",
    "256gb",
)

ROMAN_URDU_COLOR_ALIASES = {
    "kala": "Black",
    "kali": "Black",
    "safed": "White",
    "laal": "Red",
    "lal": "Red",
    "neela": "Blue",
    "hara": "Green",
    "peela": "Yellow",
    "gulabi": "Pink",
}

# Connector & filler words stripped from residual FTS query so PostgreSQL AND-matching stays accurate
_STOP_PHRASES_RE = re.compile(
    r"\b(?:with|good|best|achha|acha|accha|sa|si|se|ke|ka|ki|ko|mein|me|tak|andar|near\s+me|"
    r"available|in\s+stock|looking\s+for|i\s+want|i\s+need|show\s+me|find\s+me|"
    r"pakistani|brands?|products?|items?|in|for|my|of|a|an|the)\b",
    re.IGNORECASE,
)


def _to_paisa(num_str: str, k_suffix: Optional[str]) -> Optional[int]:
    try:
        val = float(num_str.replace(",", ""))
    except ValueError:
        return None
    if k_suffix:
        val *= 1000.0
    paisa = int(round(val * 100))
    if paisa < 0 or paisa > MAX_PAISA:
        return None
    return paisa


@dataclass
class ParsedSearchIntent:
    """Structured customer requirements extracted from a natural-language query."""

    original_query: str
    residual_query: str
    parser_mode: str = "rule_based"
    product_type: Optional[str] = None
    category_hint: Optional[str] = None
    brand_hint: Optional[str] = None
    gender: Optional[str] = None
    material: Optional[str] = None
    recipient: Optional[str] = None
    use_case: Optional[str] = None
    availability_intent: Optional[str] = None
    seller_type_hint: Optional[str] = None
    min_price_paisa: Optional[int] = None
    max_price_paisa: Optional[int] = None
    budget_preference: Optional[str] = None
    color: Optional[str] = None
    size: Optional[str] = None
    city: Optional[str] = None
    occasion: Optional[str] = None
    style: Optional[str] = None
    specifications: List[str] = field(default_factory=list)


class QueryInterpreter(Protocol):
    """Modular interface for deterministic or future AI-backed query interpreters."""

    def parse(self, query: str) -> ParsedSearchIntent: ...


class RuleBasedQueryInterpreter:
    """Deterministic rule-based parser for Pakistani English & Roman Urdu retail queries."""

    def parse(self, query: str) -> ParsedSearchIntent:
        text = (query or "").strip()
        working = text
        min_paisa: Optional[int] = None
        max_paisa: Optional[int] = None
        budget_pref: Optional[str] = None

        # 1. Price ranges / budgets (English + Roman Urdu)
        m_between = _BETWEEN_RE.search(working)
        if m_between:
            p1 = _to_paisa(m_between.group(1), m_between.group(2))
            p2 = _to_paisa(m_between.group(3), m_between.group(4))
            if p1 is not None and p2 is not None:
                min_paisa, max_paisa = min(p1, p2), max(p1, p2)
            working = working[: m_between.start()] + " " + working[m_between.end() :]

        m_under = _UNDER_RE.search(working)
        if m_under:
            num = m_under.group(1) or m_under.group(3)
            suf = m_under.group(2) or m_under.group(4)
            p = _to_paisa(num, suf) if num else None
            if p is not None:
                max_paisa = p
            working = working[: m_under.start()] + " " + working[m_under.end() :]

        m_above = _ABOVE_RE.search(working)
        if m_above:
            num = m_above.group(1) or m_above.group(3)
            suf = m_above.group(2) or m_above.group(4)
            p = _to_paisa(num, suf) if num else None
            if p is not None:
                min_paisa = p
            working = working[: m_above.start()] + " " + working[m_above.end() :]

        lower_full = text.lower()
        if any(w in lower_full for w in ("affordable", "cheap", "budget", "low price", "sasta", "sasti", "kam qeemat")):
            budget_pref = "affordable"
            working = re.sub(
                r"\b(affordable|cheap|budget|low\s+price|sasta|sasti|kam\s+qeemat)\b",
                " ",
                working,
                flags=re.IGNORECASE,
            )

        # 2. Size extraction
        size: Optional[str] = None
        m_size = _SIZE_EXPLICIT_RE.search(working)
        if m_size:
            raw_size = re.sub(r"\s+", " ", m_size.group(1).strip().lower())
            size = _SIZE_CANONICAL.get(raw_size, raw_size.upper())
            working = working[: m_size.start()] + " " + working[m_size.end() :]
        else:
            m_word_size = _SIZE_WORD_RE.search(working)
            if m_word_size:
                raw_size = re.sub(r"\s+", " ", m_word_size.group(1).strip().lower())
                size = _SIZE_CANONICAL.get(raw_size, raw_size.upper())
                working = working[: m_word_size.start()] + " " + working[m_word_size.end() :]

        # 3. City extraction (handles "in Lahore" and "Lahore mein")
        city: Optional[str] = None
        for key, canonical_city in KNOWN_CITIES.items():
            m_city = re.search(rf"\b(?:in\s+)?{re.escape(key)}(?:\s+mein)?\b", working, re.IGNORECASE)
            if m_city:
                city = canonical_city
                working = working[: m_city.start()] + " " + working[m_city.end() :]
                break

        # 4. Color extraction (English + Roman Urdu)
        color: Optional[str] = None
        for tok in re.findall(r"[a-zA-Z-]+", lower_full):
            if tok in COLOR_LEXICON:
                color = COLOR_LEXICON[tok]
                break
            if tok in ROMAN_URDU_COLOR_ALIASES:
                color = ROMAN_URDU_COLOR_ALIASES[tok]
                break

        # 5. Brand hint
        brand_hint: Optional[str] = None
        for b_key, b_slug in KNOWN_BRANDS.items():
            if re.search(rf"\b{re.escape(b_key)}\b", lower_full):
                brand_hint = b_slug
                break

        # 6. Product type & category hint
        product_type: Optional[str] = None
        category_hint: Optional[str] = None
        for p_key, c_slug in CATEGORY_HINTS.items():
            if re.search(rf"\b{re.escape(p_key)}\b", lower_full):
                product_type = p_key
                category_hint = c_slug
                break

        # 7. Gender, recipient, use case, material
        gender: Optional[str] = None
        for g_key, g_val in GENDER_LEXICON.items():
            if re.search(rf"\b{re.escape(g_key)}\b", lower_full):
                gender = g_val
                break

        recipient: Optional[str] = None
        for r_key, r_val in RECIPIENTS.items():
            if re.search(rf"\b{re.escape(r_key)}\b", lower_full):
                recipient = r_val
                working = re.sub(rf"\b{re.escape(r_key)}\b", " ", working, flags=re.IGNORECASE)
                break

        use_case: Optional[str] = None
        for u_key, u_val in USE_CASES.items():
            if re.search(rf"\b{re.escape(u_key)}\b", lower_full):
                use_case = u_val
                if u_key not in ("winter", "summer"):
                    working = re.sub(rf"\b{re.escape(u_key)}\b", " ", working, flags=re.IGNORECASE)
                break

        material: Optional[str] = None
        for mat in MATERIALS:
            if re.search(rf"\b{re.escape(mat)}\b", lower_full):
                material = mat
                break

        # 8. Availability & seller type intent
        availability_intent: Optional[str] = None
        if any(w in lower_full for w in ("available", "in stock", "near me", "ready")):
            availability_intent = "in_stock"

        seller_type_hint: Optional[str] = None
        if re.search(r"\bbrands?\b", lower_full) or brand_hint in (
            "khaadi", "sapphire", "ethnic", "gul-ahmed", "junaid-jamshed",
            "nishat-linen", "sana-safinaz", "alkaram", "maria-b", "bonanza", "outfitters",
        ):
            seller_type_hint = "official_brand"

        # 9. Occasion, style, specifications
        occasion: Optional[str] = None
        for o_key, o_val in OCCASIONS.items():
            if re.search(rf"\b{re.escape(o_key)}\b", lower_full):
                occasion = o_val
                break

        style: Optional[str] = None
        for s_key, s_val in STYLES.items():
            if re.search(rf"\b{re.escape(s_key)}\b", lower_full):
                style = s_val
                break

        specs = [sp for sp in SPECIFICATIONS if re.search(rf"\b{re.escape(sp)}\b", lower_full)]

        # Clean connector words from residual query (preserve meaningful product tokens)
        cleaned = _STOP_PHRASES_RE.sub(" ", working)
        cleaned = re.sub(r"[.,!?]+", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()

        return ParsedSearchIntent(
            original_query=text,
            residual_query=cleaned,
            parser_mode="rule_based",
            product_type=product_type,
            category_hint=category_hint,
            brand_hint=brand_hint,
            gender=gender,
            material=material,
            recipient=recipient,
            use_case=use_case,
            availability_intent=availability_intent,
            seller_type_hint=seller_type_hint,
            min_price_paisa=min_paisa,
            max_price_paisa=max_paisa,
            budget_preference=budget_pref,
            color=color,
            size=size,
            city=city,
            occasion=occasion,
            style=style,
            specifications=specs,
        )


_default_interpreter = RuleBasedQueryInterpreter()


def parse_natural_query(query: Optional[str]) -> Optional[ParsedSearchIntent]:
    """Parse a free-text customer query using the active interpreter."""
    if not query or not query.strip():
        return None
    return _default_interpreter.parse(query)
