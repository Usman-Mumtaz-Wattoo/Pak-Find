"""SMS delivery through a configurable provider (Batch 9).

Backends (``SMS_BACKEND``):

* ``twilio`` — real delivery through Twilio's REST API
  (``POST {TWILIO_API_BASE_URL}/2010-04-01/Accounts/{SID}/Messages.json``, HTTP basic
  auth). A message counts as handed over only when Twilio answers 201 with a message
  SID. That means Twilio *accepted* it for delivery, not that the phone received it.
  The API never reports more than that.
* ``console`` — development only: the message is written to the server log.
* ``disabled`` — nothing is sent; callers must tell the user SMS is unavailable.

Every attempt is recorded in ``sms_messages`` with a masked number and without the body.
Other providers can be added by implementing another ``_send_*`` function with the same
contract (return provider id and status, raise ``SmsError`` on failure).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.phone import mask_phone
from app.models.verification import SmsMessage

logger = logging.getLogger(__name__)


class SmsError(Exception):
    """The provider refused or could not be reached."""


class SmsUnavailable(Exception):
    """No SMS backend is configured on this server."""


@dataclass
class SmsResult:
    status: str  # accepted | logged
    provider_message_id: Optional[str] = None
    provider_status: Optional[str] = None


async def _send_twilio(to: str, body: str) -> SmsResult:
    url = f"{settings.TWILIO_API_BASE_URL.rstrip('/')}/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}/Messages.json"
    form = {"To": to, "Body": body}
    if settings.TWILIO_MESSAGING_SERVICE_SID:
        form["MessagingServiceSid"] = settings.TWILIO_MESSAGING_SERVICE_SID
    else:
        form["From"] = settings.TWILIO_FROM_NUMBER or ""
    try:
        async with httpx.AsyncClient(timeout=settings.SMS_TIMEOUT_SECONDS) as client:
            response = await client.post(
                url, data=form, auth=(settings.TWILIO_ACCOUNT_SID or "", settings.TWILIO_AUTH_TOKEN or "")
            )
    except httpx.HTTPError as exc:
        raise SmsError(f"provider unreachable: {type(exc).__name__}") from exc
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if response.status_code != 201 or not payload.get("sid"):
        code = payload.get("code")
        message = str(payload.get("message") or "")[:160]
        raise SmsError(f"provider refused (HTTP {response.status_code}, code {code}): {message}")
    if payload.get("status") in ("failed", "undelivered", "canceled"):
        raise SmsError(f"provider status {payload.get('status')}")
    return SmsResult(status="accepted", provider_message_id=str(payload["sid"])[:64],
                     provider_status=str(payload.get("status") or "")[:30] or None)


async def send(db: AsyncSession, *, to: str, body: str, purpose: str, user_id: Optional[UUID] = None) -> SmsResult:
    """Send one SMS now and log it in the caller's transaction (no commit).

    Raises ``SmsUnavailable`` when no backend is configured and ``SmsError`` when the
    provider refused; a failure row is logged in both cases.
    """
    backend = settings.SMS_BACKEND
    log = SmsMessage(user_id=user_id, to_masked=mask_phone(to), purpose=purpose, backend=backend, status="failed")
    db.add(log)
    if backend == "console":
        if settings.is_development:
            logger.info("[console sms] to=%s\n%s", to, body)
        else:  # never print codes outside development
            logger.info("[console sms] to=%s (body withheld)", mask_phone(to))
        log.status = "logged"
        return SmsResult(status="logged")
    if backend == "twilio" and settings.sms_delivery_enabled:
        try:
            result = await _send_twilio(to, body)
        except SmsError as exc:
            log.error = str(exc)[:300]
            logger.warning("SMS to %s failed: %s", mask_phone(to), exc)
            raise
        log.status, log.provider_message_id, log.provider_status = (
            result.status, result.provider_message_id, result.provider_status,
        )
        return result
    log.status = "skipped"
    log.error = "SMS delivery is not configured"
    raise SmsUnavailable("SMS delivery is not configured on this server")
