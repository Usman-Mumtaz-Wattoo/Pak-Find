"""Payment Gateway Adapter Interfaces (Sandbox / Contracted Provider Layer).

PakFind never simulates or fakes live online payments. Cash on Delivery (COD) is
the active payment method; JazzCash, Easypaisa, and PayFast require contracted
merchant credentials and webhook HMAC secrets before activation.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from typing import Optional, Protocol


@dataclass(frozen=True)
class PaymentGatewayStatus:
    gateway: str
    configured: bool
    mode: str  # "sandbox" | "live" | "unconfigured"
    required_env_vars: tuple[str, ...]


class PaymentGatewayAdapter(Protocol):
    gateway_name: str

    def is_configured(self) -> bool: ...
    def status_info(self) -> PaymentGatewayStatus: ...
    def verify_webhook_signature(self, payload_bytes: bytes, signature_header: str) -> bool: ...


class _BaseHmacGatewayAdapter:
    gateway_name: str = ""
    required_env_vars: tuple[str, ...] = ()

    def __init__(self, merchant_id: Optional[str] = None, integrity_salt: Optional[str] = None) -> None:
        self.merchant_id = merchant_id
        self.integrity_salt = integrity_salt

    def is_configured(self) -> bool:
        return bool(self.merchant_id and self.integrity_salt)

    def status_info(self) -> PaymentGatewayStatus:
        return PaymentGatewayStatus(
            gateway=self.gateway_name,
            configured=self.is_configured(),
            mode="sandbox" if self.is_configured() else "unconfigured",
            required_env_vars=self.required_env_vars,
        )

    def verify_webhook_signature(self, payload_bytes: bytes, signature_header: str) -> bool:
        """Constant-time HMAC-SHA256 verification. Never trusts unsigned payloads."""
        if not self.integrity_salt or not signature_header:
            return False
        expected = hmac.new(
            self.integrity_salt.encode("utf-8"),
            payload_bytes,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected.lower(), signature_header.strip().lower())


class JazzCashSandboxAdapter(_BaseHmacGatewayAdapter):
    gateway_name = "jazzcash"
    required_env_vars = ("JAZZCASH_MERCHANT_ID", "JAZZCASH_PASSWORD", "JAZZCASH_INTEGRITY_SALT")


class EasypaisaSandboxAdapter(_BaseHmacGatewayAdapter):
    gateway_name = "easypaisa"
    required_env_vars = ("EASYPAISA_STORE_ID", "EASYPAISA_HASH_KEY")


class PayFastSandboxAdapter(_BaseHmacGatewayAdapter):
    gateway_name = "payfast"
    required_env_vars = ("PAYFAST_MERCHANT_ID", "PAYFAST_SECURED_KEY")


GATEWAY_ADAPTERS: dict[str, type[_BaseHmacGatewayAdapter]] = {
    "jazzcash": JazzCashSandboxAdapter,
    "easypaisa": EasypaisaSandboxAdapter,
    "payfast": PayFastSandboxAdapter,
}


def get_gateway_adapter(gateway: str) -> _BaseHmacGatewayAdapter:
    cls = GATEWAY_ADAPTERS.get((gateway or "").lower().strip())
    if cls is None:
        raise ValueError(f"Unsupported payment gateway '{gateway}'.")
    return cls()


def list_gateway_statuses() -> list[PaymentGatewayStatus]:
    return [
        JazzCashSandboxAdapter().status_info(),
        EasypaisaSandboxAdapter().status_info(),
        PayFastSandboxAdapter().status_info(),
    ]
