"""Pakistani Courier Partner Adapter Interfaces (TCS, Leopards, PostEx).

Provides a clean integration boundary for booking shipments and polling tracking
status once contracted courier API credentials are configured. Never fabricates
tracking numbers or shipment statuses when credentials are missing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol


@dataclass(frozen=True)
class CourierCapabilityStatus:
    courier: str
    configured: bool
    required_env_vars: tuple[str, ...]
    message: str


class CourierAdapter(Protocol):
    courier_code: str

    def is_configured(self) -> bool: ...
    def status_info(self) -> CourierCapabilityStatus: ...


class _BaseCourierAdapter:
    courier_code: str = ""
    required_env_vars: tuple[str, ...] = ()

    def __init__(self, api_key: Optional[str] = None) -> None:
        self.api_key = api_key

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def status_info(self) -> CourierCapabilityStatus:
        return CourierCapabilityStatus(
            courier=self.courier_code,
            configured=self.is_configured(),
            required_env_vars=self.required_env_vars,
            message=(
                f"{self.courier_code.upper()} courier API ready."
                if self.is_configured()
                else f"{self.courier_code.upper()} courier API not configured (requires merchant credentials)."
            ),
        )


class TcsCourierAdapter(_BaseCourierAdapter):
    courier_code = "tcs"
    required_env_vars = ("TCS_API_USERNAME", "TCS_API_PASSWORD", "TCS_COST_CENTER_CODE")


class LeopardsCourierAdapter(_BaseCourierAdapter):
    courier_code = "leopards"
    required_env_vars = ("LEOPARDS_API_KEY", "LEOPARDS_API_PASSWORD")


class PostExCourierAdapter(_BaseCourierAdapter):
    courier_code = "postex"
    required_env_vars = ("POSTEX_API_TOKEN",)


class MpCourierAdapter(_BaseCourierAdapter):
    courier_code = "mp"
    required_env_vars = ("MP_API_KEY", "MP_ACCOUNT_NO")


COURIER_ADAPTERS: dict[str, type[_BaseCourierAdapter]] = {
    "tcs": TcsCourierAdapter,
    "leopards": LeopardsCourierAdapter,
    "postex": PostExCourierAdapter,
    "mp": MpCourierAdapter,
}


def get_courier_adapter(courier_code: str) -> _BaseCourierAdapter:
    cls = COURIER_ADAPTERS.get((courier_code or "").lower().strip())
    if cls is None:
        raise ValueError(f"Unsupported courier '{courier_code}'. Supported: tcs, leopards, postex, mp.")
    return cls()


def list_courier_statuses(*, include_mp: bool = False) -> list[CourierCapabilityStatus]:
    items = [
        TcsCourierAdapter().status_info(),
        LeopardsCourierAdapter().status_info(),
        PostExCourierAdapter().status_info(),
    ]
    if include_mp:
        items.append(MpCourierAdapter().status_info())
    return items
