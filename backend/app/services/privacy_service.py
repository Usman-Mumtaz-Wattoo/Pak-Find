"""Privacy helpers (audit M-10): contact-detail masking and buyer-contact visibility.

Reversible defaults chosen for Batch 5 (owner decision D-11 still open):
* Free-text messages between buyers and sellers (enquiries, bargaining notes) have
  phone numbers, e-mail addresses and links replaced by "[contact removed]".
  Sellers' business phone/WhatsApp stays public on their profile (roadmap section G).
* A seller sees the buyer's phone and address only while the order needs them:
  from confirmation until handover, and for BUYER_CONTACT_VISIBLE_DAYS_AFTER_DELIVERY
  days after delivery. Admins and the buyer always see them.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.core.config import settings

MASK = "[contact removed]"

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+\s*(?:@|\(at\)|\[at\])\s*[A-Za-z0-9.\-]+\s*(?:\.|\(dot\)|\[dot\])\s*[A-Za-z]{2,}")
_URL_RE = re.compile(r"(?:https?://|www\.)\S+|\b(?:wa\.me|chat\.whatsapp\.com|t\.me|m\.me)/\S*", re.IGNORECASE)
# Runs of 10+ digits possibly separated by spaces, dashes, dots or brackets (+92 300-1234567, 03001234567).
_PHONE_RE = re.compile(r"\+?\d(?:[\s\-.()]{0,2}\d){9,14}")


def mask_contact_details(text: Optional[str]) -> tuple[Optional[str], bool]:
    """Return (masked_text, changed). Prices and short numbers are left alone."""
    if not text or not settings.ENQUIRY_MASK_CONTACT_DETAILS:
        return text, False
    masked = _URL_RE.sub(MASK, text)
    masked = _EMAIL_RE.sub(MASK, masked)
    masked = _PHONE_RE.sub(MASK, masked)
    return masked, masked != text


CONTACT_VISIBLE_STATUSES = frozenset(
    {"confirmed", "paid", "processing", "shipped", "out_for_delivery", "ready_for_pickup"}
)


def seller_may_see_buyer_contact(order, *, now: Optional[datetime] = None) -> bool:
    if order.status in CONTACT_VISIBLE_STATUSES:
        return True
    if order.status == "delivered" and order.delivered_at is not None:
        now = now or datetime.now(timezone.utc)
        delivered = order.delivered_at if order.delivered_at.tzinfo else order.delivered_at.replace(tzinfo=timezone.utc)
        return now - delivered <= timedelta(days=settings.BUYER_CONTACT_VISIBLE_DAYS_AFTER_DELIVERY)
    return False


def mask_phone(phone: Optional[str]) -> Optional[str]:
    if not phone:
        return phone
    digits = re.sub(r"\D", "", phone)
    return "*" * max(len(digits) - 2, 0) + digits[-2:] if digits else "***"
