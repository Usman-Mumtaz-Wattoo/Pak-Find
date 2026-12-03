"""Batch 10: the complete account journey against the real API and PostgreSQL.

Follows the owner's acceptance list: register → stays unverified (no login) → code by
e-mail → verify → login → protected pages → logout → no access → forgot password →
code → new password → old password refused. Repeated for a seller, plus role checks
for buyer / seller / admin. Codes are read from the e-mail exactly as a user would
(captured SMTP conversation), never from the database or a fixed value.
"""

from __future__ import annotations

import email as email_lib
import re

import pytest

from app.core.config import settings

from .conftest import PASSWORD
from .test_batch6_platform import smtp  # noqa: F401  (fixture: real local SMTP server)

pytestmark = pytest.mark.integration


@pytest.fixture
def mailbox(smtp):  # noqa: F811  (pytest fixture injection)
    """Messages received by a real local SMTP server (see test_batch6_platform.smtp)."""
    return smtp.messages


def _latest(mailbox, to: str) -> email_lib.message.Message:
    for rcpt, raw in reversed(mailbox):
        if rcpt == [to]:
            return email_lib.message_from_string(raw)
    raise AssertionError(f"no e-mail to {to}")


def _code(message) -> str:
    text = next(p for p in message.walk() if p.get_content_type() == "text/plain").get_payload(decode=True).decode()
    match = re.search(r"^\s+(\d{6})\s*$", text, re.M)
    assert match, text
    return match.group(1)


def _wrong(code: str) -> str:
    return "000000" if code != "000000" else "111111"


async def _login(api, email, password=PASSWORD):
    api.cookies.clear()
    r = await api.post("/api/v1/auth/login", json={"email": email, "password": password})
    headers = {"Authorization": f"Bearer {r.cookies.get('access_token')}"} if r.status_code == 200 else {}
    refresh = r.cookies.get("refresh_token")
    api.cookies.clear()
    return r, headers, refresh


async def _signup_and_verify(api, mailbox, email, role):
    r = await api.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "Journey Person", "phone_number": "03001234567", "role_name": role},
    )
    assert r.status_code == 201, r.text
    assert r.json()["is_email_verified"] is False and r.json()["roles"] == [role]

    message = _latest(mailbox, email)
    assert message["Subject"] == "Verify Your PakFind Account"
    code = _code(message)

    # Unverified: no session.
    r, headers, _ = await _login(api, email)
    assert r.status_code == 403 and r.json()["error"] == "email_not_verified" and not headers

    url = "/api/v1/auth/email/verify-code"
    bad = await api.post(url, json={"email": email, "code": _wrong(code)})
    assert bad.status_code == 400 and "attempt(s) left" in bad.json()["detail"]
    good = await api.post(url, json={"email": email, "code": code})
    assert good.status_code == 200 and good.json()["is_email_verified"] is True
    reused = await api.post(url, json={"email": email, "code": code})
    assert reused.status_code == 409  # already verified; the code cannot be replayed

    r, headers, refresh = await _login(api, email)
    assert r.status_code == 200 and r.json()["roles"] == [role]
    return headers, refresh


async def test_buyer_full_account_journey(api, mailbox, db_maker):
    email = "journey.buyer@test.pk"
    headers, _refresh = await _signup_and_verify(api, mailbox, email, "buyer")

    # Signed in: own profile and buyer pages work.
    assert (await api.get("/api/v1/auth/me", headers=headers)).status_code == 200
    assert (await api.get("/api/v1/orders/buyer", headers=headers)).status_code == 200
    assert (await api.get("/api/v1/notifications", headers=headers)).status_code == 200
    # ...but not seller or admin functionality (enforced by the backend).
    assert (await api.get("/api/v1/products/me", headers=headers)).status_code == 403
    assert (await api.get("/api/v1/admin/users", headers=headers)).status_code == 403
    assert (await api.get("/api/v1/admin/summary", headers=headers)).status_code == 403

    # Logout revokes the session: the same access token is refused afterwards.
    assert (await api.post("/api/v1/auth/logout", headers=headers)).status_code == 200
    assert (await api.get("/api/v1/auth/me", headers=headers)).status_code == 401
    assert (await api.get("/api/v1/orders/buyer", headers=headers)).status_code == 401

    # Forgot password: code by e-mail, check it, set a new password.
    r = await api.post("/api/v1/auth/password/forgot", json={"email": email})
    assert r.status_code == 200
    message = _latest(mailbox, email)
    assert message["Subject"] == "Reset Your PakFind Password"
    code = _code(message)
    assert (await api.post("/api/v1/auth/password/verify-code", json={"email": email, "code": code})).status_code == 200
    new_password = "Journey-New-456"
    r = await api.post("/api/v1/auth/password/reset", json={"email": email, "code": code, "new_password": new_password})
    assert r.status_code == 200, r.text
    # The code worked once.
    again = await api.post("/api/v1/auth/password/reset", json={"email": email, "code": code, "new_password": "Another-789x"})
    assert again.status_code in (400, 429)

    r, _, _ = await _login(api, email, PASSWORD)
    assert r.status_code == 401  # old password no longer works
    r, headers, _ = await _login(api, email, new_password)
    assert r.status_code == 200
    assert (await api.get("/api/v1/auth/me", headers=headers)).status_code == 200

    # Nothing secret is left in the outbox: bodies wiped after delivery, subjects carry no code.
    async with db_maker() as db:
        from sqlalchemy import text

        rows = (await db.execute(text("SELECT subject, body_text, body_html, status FROM email_outbox"))).all()
    assert rows and all(body is None and html is None and status == "sent" for _, body, html, status in rows)
    assert all(not re.search(r"\d{6}", subject) for subject, *_ in rows)


async def test_seller_journey_and_role_boundaries(api, mailbox, make_admin):
    headers, _ = await _signup_and_verify(api, mailbox, "journey.seller@test.pk", "seller")
    r = await api.post(
        "/api/v1/sellers/onboard",
        headers=headers,
        json={"business_name": "Journey Store", "city": "Lahore", "primary_area": "Gulberg"},
    )
    assert r.status_code == 201 and r.json()["verification_status"] == "pending"
    assert (await api.get("/api/v1/products/me", headers=headers)).status_code == 200
    assert (await api.get("/api/v1/orders/seller", headers=headers)).status_code == 200
    # A seller is not an administrator.
    assert (await api.get("/api/v1/admin/users", headers=headers)).status_code == 403
    assert (await api.get("/api/v1/admin/sellers/pending", headers=headers)).status_code == 403

    # An administrator can use the admin API.
    admin_headers, _ = await _signup_and_verify(api, mailbox, "journey.admin@test.pk", "buyer")
    from .conftest import Actor

    me = (await api.get("/api/v1/auth/me", headers=admin_headers)).json()
    await make_admin(Actor(id=me["id"], email=me["email"], headers=admin_headers, refresh_token="", csrf_token=""))
    assert (await api.get("/api/v1/admin/users", headers=admin_headers)).status_code == 200


async def test_registration_cannot_grant_admin_or_duplicate_accounts(api, mailbox):
    body = {"email": "dup@test.pk", "password": PASSWORD, "full_name": "Dup Person"}
    r = await api.post("/api/v1/auth/register", json={**body, "role_name": "admin"})
    assert r.status_code == 422  # only buyer or seller can be chosen

    assert (await api.post("/api/v1/auth/register", json=body)).status_code == 201
    # Same address again while unverified: no second account, password untouched, clear next step.
    r = await api.post("/api/v1/auth/register", json={**body, "password": "Different-123"})
    assert r.status_code == 409 and r.json()["error"] == "email_unverified"
    code = _code(_latest(mailbox, "dup@test.pk"))
    assert (await api.post("/api/v1/auth/email/verify-code", json={"email": "dup@test.pk", "code": code})).status_code == 200
    r, _, _ = await _login(api, "dup@test.pk", "Different-123")
    assert r.status_code == 401  # the second registration did not change the password
    r, _, _ = await _login(api, "dup@test.pk")
    assert r.status_code == 200

    # Verified address: still no duplicate, and the answer points to login / reset.
    r = await api.post("/api/v1/auth/register", json=body)
    assert r.status_code == 409 and r.json()["error"] == "email_taken"


async def test_login_failures_and_rate_limit(api, mailbox, monkeypatch):
    await _signup_and_verify(api, mailbox, "limit@test.pk", "buyer")
    r, _, _ = await _login(api, "nobody@test.pk")
    assert r.status_code == 401 and r.json()["detail"] == "Invalid email or password"
    r, _, _ = await _login(api, "limit@test.pk", "Wrong-pass-1")
    assert r.status_code == 401 and r.json()["detail"] == "Invalid email or password"  # same answer as unknown

    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_FAILURES_PER_ACCOUNT", 3)
    statuses = [(await _login(api, "limit2@test.pk", "Wrong-pass-1"))[0].status_code for _ in range(4)]
    assert statuses[-1] == 429


async def test_email_bodies_are_encrypted_until_delivered(api, monkeypatch, db_maker):
    # SMTP selected but not reachable/configured: the e-mail waits in the outbox for a retry.
    monkeypatch.setattr(settings, "EMAIL_BACKEND", "smtp")
    monkeypatch.setattr(settings, "SMTP_HOST", None)
    r = await api.post("/api/v1/auth/register", json={"email": "sealed@test.pk", "password": PASSWORD, "full_name": "Sealed One"})
    assert r.status_code == 201
    from sqlalchemy import text

    from app.services import email_service

    async with db_maker() as db:
        subject, body, html, status = (
            await db.execute(text("SELECT subject, body_text, body_html, status FROM email_outbox"))
        ).one()
    assert status == "pending"
    assert subject == "Verify Your PakFind Account"
    assert body.startswith("enc1:") and html.startswith("enc1:")
    assert not re.search(r"(?<!\d)\d{6}(?!\d)", body)  # no readable code at rest
    assert re.search(r"^\s+\d{6}\s*$", email_service.unseal(body), re.M)  # but deliverable
    assert "<html" in email_service.unseal(html)


async def test_smtp_diagnosis_reports_each_step_without_secrets(smtp, monkeypatch):  # noqa: F811
    """`send-test-email` explains where SMTP fails (owner's Windows test hit a dropped connection)."""
    from app.services import email_service

    monkeypatch.setattr(settings, "SMTP_USER", "owner@test.pk")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "super-secret-app-password")
    steps = email_service.smtp_diagnose()
    names = [s[0] for s in steps]
    assert names[:4] == [
        "Find the server address (DNS)",
        f"Open a network connection to port {settings.SMTP_PORT}",
        "Receive the server greeting",
        "Say hello (EHLO)",
    ]
    assert all(ok for _, ok, _ in steps[:4])
    assert "super-secret-app-password" not in repr(steps)

    monkeypatch.setattr(settings, "SMTP_PORT", 1)  # nothing listens there
    steps = email_service.smtp_diagnose()
    assert steps[-1][0] == "Open a network connection to port 1" and steps[-1][1] is False
