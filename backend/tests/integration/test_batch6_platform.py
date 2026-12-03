"""Batch 6 — e-mail delivery (real local SMTP server), error format, legacy refunds."""

from __future__ import annotations

import re
import socket

import pytest
from aiosmtpd.controller import Controller
from sqlalchemy import text

from app.core.config import settings
from app.services import email_service

from .conftest import PASSWORD, login, register

pytestmark = pytest.mark.integration


class _Inbox:
    def __init__(self):
        self.messages = []

    async def handle_DATA(self, server, session, envelope):
        self.messages.append((envelope.rcpt_tos, envelope.content.decode("utf-8", "replace")))
        return "250 OK"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def smtp(monkeypatch):
    """A real SMTP server on localhost; the backend talks to it over TCP."""
    inbox = _Inbox()
    port = _free_port()
    controller = Controller(inbox, hostname="127.0.0.1", port=port)
    controller.start()
    monkeypatch.setattr(settings, "EMAIL_BACKEND", "smtp")
    monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "SMTP_PORT", port)
    monkeypatch.setattr(settings, "SMTP_SECURITY", "none")  # local test server has no TLS certificate
    monkeypatch.setattr(settings, "SMTP_USER", "")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    monkeypatch.setattr(settings, "SMTP_SENDER", "no-reply@pakfind.test")
    monkeypatch.setattr(settings, "FRONTEND_BASE_URL", "https://app.pakfind.test")
    yield inbox
    controller.stop()


def _token(message: str, path: str) -> str:
    import email

    parsed = email.message_from_string(message)
    part = next(p for p in parsed.walk() if p.get_content_type() == "text/plain")
    body = part.get_payload(decode=True).decode()
    m = re.search(rf"https://app\.pakfind\.test/{path}\?token=([A-Za-z0-9._\-]+)", body)
    assert m, message
    return m.group(1)


def _code(message: str) -> str:
    import email

    parsed = email.message_from_string(message)
    part = next(p for p in parsed.walk() if p.get_content_type() == "text/plain")
    body = part.get_payload(decode=True).decode()
    m = re.search(r"^\s+(\d{6})\s*$", body, re.M)
    assert m, message
    return m.group(1)


async def _rows(db_maker, sql, **params):
    async with db_maker() as db:
        return (await db.execute(text(sql), params)).all()


async def test_registration_sends_working_verification_code(api, smtp, db_maker):
    # Batch 9: the verification e-mail carries a 6-digit code instead of a link.
    await register(api, "new@test.pk", verify=False)
    assert len(smtp.messages) == 1
    rcpt, content = smtp.messages[0]
    assert rcpt == ["new@test.pk"] and "Subject: Verify Your PakFind Account" in content
    assert "text/html" in content and "text/plain" in content  # HTML with a plain-text fallback
    code = _code(content)
    import email as _email

    assert code not in str(_email.message_from_string(content)["Subject"])  # never in the subject
    # Not activated before verification: login is refused with a specific code, no session.
    r = await api.post("/api/v1/auth/login", json={"email": "new@test.pk", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["error"] == "email_not_verified" and "access_token" not in r.cookies
    r = await api.post("/api/v1/auth/email/verify-code", json={"email": "new@test.pk", "code": _code(content)})
    assert r.status_code == 200 and r.json()["is_email_verified"], r.text
    rows = await _rows(db_maker, "SELECT status, body_text, attempts FROM email_outbox")
    assert rows == [("sent", None, 1)]  # body wiped after delivery


async def test_password_reset_email_flow_end_to_end(api, smtp, db_maker):
    buyer = await register(api, "b@test.pk")
    smtp.messages.clear()
    r = await api.post("/api/v1/auth/request-password-reset", json={"email": "b@test.pk"})
    assert r.status_code == 200 and "will arrive shortly" in r.json()["message"]
    unknown = await api.post("/api/v1/auth/request-password-reset", json={"email": "nobody@test.pk"})
    assert unknown.json() == r.json()  # same answer for unknown accounts
    assert len(smtp.messages) == 1
    token = _token(smtp.messages[0][1], "reset-password")
    r = await api.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "N3wPassword!x"})
    assert r.status_code == 200, r.text
    assert (await api.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "Again0ne!xyz"})).status_code == 400
    assert (await api.get("/api/v1/auth/me", headers=buyer.headers)).status_code == 401
    await login(api, "b@test.pk", "N3wPassword!x")


async def test_reset_not_sent_to_suspended_accounts(api, smtp, db_maker):
    await register(api, "b@test.pk")
    async with db_maker() as db:
        await db.execute(text("UPDATE users SET account_status='suspended'"))
        await db.commit()
    smtp.messages.clear()
    await api.post("/api/v1/auth/request-password-reset", json={"email": "b@test.pk"})
    assert smtp.messages == []


async def test_failed_delivery_is_retried_later(api, db_maker, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_BACKEND", "smtp")
    monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "SMTP_PORT", _free_port())  # nothing listens here
    monkeypatch.setattr(settings, "SMTP_SECURITY", "none")
    monkeypatch.setattr(settings, "SMTP_USER", "")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    monkeypatch.setattr(settings, "SMTP_SENDER", "no-reply@pakfind.test")
    monkeypatch.setattr(settings, "SMTP_TIMEOUT_SECONDS", 2)
    await register(api, "b@test.pk")  # registration still succeeds
    rows = await _rows(db_maker, "SELECT status, attempts, last_error IS NOT NULL, body_text IS NOT NULL FROM email_outbox")
    assert rows == [("pending", 1, True, True)]

    # The provider comes back; the scheduled retry (python -m app.cli send-emails) delivers it.
    inbox = _Inbox()
    port = _free_port()
    controller = Controller(inbox, hostname="127.0.0.1", port=port)
    controller.start()
    try:
        monkeypatch.setattr(settings, "SMTP_PORT", port)
        monkeypatch.setattr(settings, "SMTP_TIMEOUT_SECONDS", 5)
        async with db_maker() as db:
            await db.execute(text("UPDATE email_outbox SET next_attempt_at = now()"))
            await db.commit()
        counts = await email_service.deliver_pending(db_maker)
    finally:
        controller.stop()
    assert counts == {"sent": 1} and len(inbox.messages) == 1
    assert await _rows(db_maker, "SELECT status, attempts FROM email_outbox") == [("sent", 2)]


async def test_delivery_gives_up_after_max_attempts(api, db_maker, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_BACKEND", "smtp")
    monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "SMTP_PORT", _free_port())
    monkeypatch.setattr(settings, "SMTP_SECURITY", "none")
    monkeypatch.setattr(settings, "SMTP_USER", "")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    monkeypatch.setattr(settings, "SMTP_SENDER", "no-reply@pakfind.test")
    monkeypatch.setattr(settings, "EMAIL_MAX_ATTEMPTS", 2)
    await register(api, "b@test.pk")
    async with db_maker() as db:
        await db.execute(text("UPDATE email_outbox SET next_attempt_at = now()"))
        await db.commit()
    assert await email_service.deliver_pending(db_maker) == {"failed": 1}
    assert await _rows(db_maker, "SELECT status, body_text FROM email_outbox") == [("failed", None)]


async def test_without_email_delivery_no_reset_token_is_created(api, db_maker, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_BACKEND", "disabled")
    await register(api, "b@test.pk")
    r = await api.post("/api/v1/auth/request-password-reset", json={"email": "b@test.pk"})
    assert "not enabled" in r.json()["message"]
    purposes = [r[0] for r in await _rows(db_maker, "SELECT purpose FROM email_outbox")]
    assert "password_reset" not in purposes


async def test_resend_verification(api, smtp, monkeypatch):
    await register(api, "b@test.pk", verify=False)
    smtp.messages.clear()
    url = "/api/v1/auth/email/send-code"
    # A code was just sent at registration: an immediate resend sends nothing (Batch 9 cooldown).
    assert (await api.post(url, json={"email": "b@test.pk"})).status_code == 200
    assert smtp.messages == []
    monkeypatch.setattr(settings, "VERIFICATION_RESEND_COOLDOWN_SECONDS", 0)
    r = await api.post(url, json={"email": "b@test.pk"})
    assert r.status_code == 200 and len(smtp.messages) == 1
    code = _code(smtp.messages[0][1])
    r = await api.post("/api/v1/auth/email/verify-code", json={"email": "b@test.pk", "code": code})
    assert r.status_code == 200
    # Verified now: login works and the signed-in resend endpoint says there is nothing to do.
    user = await login(api, "b@test.pk")
    assert (await api.post("/api/v1/auth/resend-verification", headers=user.headers)).status_code == 409
    assert (await api.post("/api/v1/auth/resend-verification")).status_code == 401


async def test_production_config_requires_real_email_settings():
    from pydantic import ValidationError

    from app.core.config import Settings

    base = dict(ENVIRONMENT="production", SECRET_KEY="k" * 40, CSRF_SECRET_KEY="c" * 40, COOKIE_SECURE=True,
                FRONTEND_BASE_URL="https://pakfind.pk", SMS_BACKEND="disabled", _env_file=None)
    Settings(**base, EMAIL_BACKEND="disabled")
    Settings(**base, EMAIL_BACKEND="smtp", SMTP_HOST="smtp.example.com", SMTP_SENDER="no-reply@pakfind.pk")
    for bad in (dict(EMAIL_BACKEND="console"), dict(EMAIL_BACKEND="smtp"),
                dict(EMAIL_BACKEND="smtp", SMTP_HOST="h", SMTP_SENDER="s@x", SMTP_SECURITY="none")):
        with pytest.raises(ValidationError):
            Settings(**base, **bad)
    with pytest.raises(ValidationError):
        Settings(**{**base, "FRONTEND_BASE_URL": "http://pakfind.pk"}, EMAIL_BACKEND="disabled")


# ---------------------------------------------------------------- error format
async def test_errors_have_a_consistent_shape(api):
    r = await api.get("/api/v1/auth/me")
    body = r.json()
    assert r.status_code == 401 and body["error"] == "unauthenticated" and body["detail"] and body["request_id"]
    r = await api.get("/api/v1/no-such-route")
    assert r.status_code == 404 and r.json()["error"] == "not_found"
    r = await api.post("/api/v1/auth/register", json={"email": "bad", "password": "Secret-Pass-123", "full_name": "X"})
    body = r.json()
    assert r.status_code == 422 and body["error"] == "validation_error" and isinstance(body["detail"], list)
    assert "Secret-Pass-123" not in r.text  # submitted values are not echoed back
    assert body["request_id"] == r.headers["X-Request-ID"]


async def test_csrf_error_has_the_same_shape(api):
    buyer = await register(api, "b@test.pk")
    api.cookies.set("access_token", buyer.headers["Authorization"].split()[1])
    r = await api.post("/api/v1/auth/logout")
    api.cookies.clear()
    assert r.status_code == 403 and r.json()["error"] == "forbidden" and r.json()["request_id"]


# ---------------------------------------------------------------- legacy refunds
async def test_legacy_refund_due_order_gets_a_refund_record(api, world, db_maker):
    from .conftest import SHIPPING, create_product

    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    o = (await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING)).json()[0]
    url = f"/api/v1/admin/orders/{o['id']}/legacy-refund"
    body = {"reason": "Pre-Batch-4 dispute refund, see ticket 12"}
    assert (await api.post(url, headers=w["admin"].headers, json=body)).status_code == 409  # not refund_due
    async with db_maker() as db:  # simulate an order resolved by the old code
        await db.execute(text("UPDATE orders SET status='cancelled', payment_status='refund_due' WHERE id=:o"), {"o": o["id"]})
        await db.commit()
    assert (await api.post(url, headers=w["seller"].headers, json=body)).status_code == 403
    r = await api.post(url, headers=w["admin"].headers, json=body)
    assert r.status_code == 201 and r.json()["amount_paisa"] == o["total_amount_paisa"] and r.json()["status"] == "due"
    assert (await api.post(url, headers=w["admin"].headers, json=body)).status_code == 409
    assert (await _rows(db_maker, "SELECT count(*) FROM audit_logs WHERE action='refund.legacy_recorded'"))[0][0] == 1
    _ = PASSWORD
