"""Pakistani mobile number handling (Batch 9).

Accepted inputs: ``03001234567``, ``3001234567``, ``923001234567``, ``+92 300 1234567``,
``0092-300-1234567``. Stored form: E.164 ``+923001234567``. Only mobile numbers
(``3xx`` after the country code) can receive SMS verification codes.
"""

from __future__ import annotations

import re

_SEPARATORS = re.compile(r"[\s\-().]")
_PK_MOBILE = re.compile(r"^3\d{9}$")


def normalize_pk_mobile(value: str) -> str:
    """Return the E.164 form or raise ``ValueError`` with a user-facing message."""
    raw = _SEPARATORS.sub("", value or "")
    if raw.startswith("+92"):
        local = raw[3:]
    elif raw.startswith("0092"):
        local = raw[4:]
    elif raw.startswith("92") and len(raw) == 12:
        local = raw[2:]
    elif raw.startswith("0"):
        local = raw[1:]
    else:
        local = raw
    if not _PK_MOBILE.match(local):
        raise ValueError("Enter a Pakistani mobile number such as 03001234567")
    return "+92" + local


def mask_phone(e164: str) -> str:
    """``+923001234567`` → ``+92 300 ****567`` (for messages and logs)."""
    if len(e164) < 7:
        return "****"
    return f"{e164[:3]} {e164[3:6]} ****{e164[-3:]}"
