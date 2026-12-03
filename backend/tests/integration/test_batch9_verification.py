"""Batch 9 — verification codes (e-mail, phone, password reset), SMS provider, comparison, admin console.

Real PostgreSQL. E-mail and SMS use the development ``console`` backends, whose log
output is read to obtain codes; the Twilio client is exercised against a local HTTP
server that answers like Twilio's Messages API (the real provider needs credentials).
"""

from __future__ import annotations

import json
import logging
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

import pytest
from sqlalchemy import text

from app.core.config import settings

from .conftest import PASSWORD, create_product, login, register

pytestmark = pytest.mark.integration


class _Logs(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.INFO)
        self.lines: list[str] = []

    def emit(self, record):
        self.lines.append(record.getMessage())

    def codes(self) -> list[str]:
        return re.findall(r"(?<!\d)(\d{6})(?!\d)", "\n".join(self.lines))


@pytest.fixture
def outbox(monkeypatch):
    """Console e-mail + console SMS, with their log lines captured."""
    monkeypatch.setattr(settings, "EMAIL_BACKEND", "console")
    monkeypatch.setattr(settings, "SMS_BACKEND", "console")
    handler = _Logs()
    log = logging.getLogger("app")
    log.addHandler(handler)
    previous = log.level
    log.setLevel(logging.INFO)
    yield handler
    log.removeHandler(handler)
    log.setLevel(previous)


async def _rows(db_maker, sql, **params):
    async with db_maker() as db:
        return (await db.execute(text(sql), params)).all()


async def _exec(db_maker, sql, **params):
    async with db_maker() as db:
        await db.execute(text(sql), params)
        await db.commit()


# ---------------------------------------------------------------------------
# E-mail verification codes
# ---------------------------------------------------------------------------
async def test_email_code_verifies_account_and_is_single_use(api, outbox, db_maker):
    await register(api, "a@test.pk", verify=False)
    code = outbox.codes()[-1]
    url = "/api/v1/auth/email/verify-code"
    wrong = "000000" if code != "000000" else "111111"
    r = await api.post(url, json={"email": "a@test.pk", "code": wrong})
    assert r.status_code == 400 and "4 attempt(s) left" in r.json()["detail"]
    r = await api.post(url, json={"email": "a@test.pk", "code": code})
    assert r.status_code == 200 and r.json()["is_email_verified"] is True
    # Already verified: a clear 409, and no account data for a request that proved nothing.
    again = await api.post(url, json={"email": "a@test.pk", "code": code})
    assert again.status_code == 409 and again.json()["error"] == "already_verified" and "id" not in again.json()
    stored = await _rows(db_maker, "SELECT code_hash, consumed_at IS NOT NULL FROM verification_codes")
    assert stored and all(code not in h for h, _ in stored) and stored[0][1]  # only a hash is stored
    assert (await api.post(url, json={"email": "a@test.pk", "code": "12345"})).status_code == 422


async def test_email_send_code_does_not_reveal_accounts_and_has_cooldown(api, outbox, db_maker):
    await register(api, "a@test.pk", verify=False)
    url = "/api/v1/auth/email/send-code"
    known = await api.post(url, json={"email": "a@test.pk"})
    unknown = await api.post(url, json={"email": "nobody@test.pk"})
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert known.json()["delivery"] == "logged"  # development console, honestly reported
    # The registration code is younger than the cooldown, so no second code was issued.
    assert (await _rows(db_maker, "SELECT count(*) FROM verification_codes"))[0][0] == 1


async def test_email_code_expiry_and_attempt_limit(api, outbox, db_maker, monkeypatch):
    await register(api, "a@test.pk", verify=False)
    code = outbox.codes()[-1]
    url = "/api/v1/auth/email/verify-code"
    await _exec(db_maker, "UPDATE verification_codes SET expires_at = now() - interval '1 minute'")
    r = await api.post(url, json={"email": "a@test.pk", "code": code})
    assert r.status_code == 400 and "expired" in r.json()["detail"]

    monkeypatch.setattr(settings, "VERIFICATION_RESEND_COOLDOWN_SECONDS", 0)
    await api.post("/api/v1/auth/email/send-code", json={"email": "a@test.pk"})
    code = outbox.codes()[-1]
    wrong = "000000" if code != "000000" else "111111"
    statuses = [(await api.post(url, json={"email": "a@test.pk", "code": wrong})).status_code for _ in range(5)]
    assert statuses == [400, 400, 400, 400, 429]
    # Blocked: even the right code is refused now.
    assert (await api.post(url, json={"email": "a@test.pk", "code": code})).status_code == 429


async def test_new_code_invalidates_previous_one(api, outbox, monkeypatch):
    await register(api, "a@test.pk", verify=False)
    first = outbox.codes()[-1]
    monkeypatch.setattr(settings, "VERIFICATION_RESEND_COOLDOWN_SECONDS", 0)
    await api.post("/api/v1/auth/email/send-code", json={"email": "a@test.pk"})
    second = outbox.codes()[-1]
    url = "/api/v1/auth/email/verify-code"
    if first != second:
        assert (await api.post(url, json={"email": "a@test.pk", "code": first})).status_code == 400
    assert (await api.post(url, json={"email": "a@test.pk", "code": second})).status_code == 200


async def test_hourly_send_limit(api, outbox, monkeypatch, db_maker):
    monkeypatch.setattr(settings, "VERIFICATION_RESEND_COOLDOWN_SECONDS", 0)
    monkeypatch.setattr(settings, "VERIFICATION_SENDS_PER_HOUR", 2)
    await register(api, "a@test.pk", verify=False)  # 1st code
    url = "/api/v1/auth/email/send-code"
    assert (await api.post(url, json={"email": "a@test.pk"})).status_code == 200  # 2nd code
    # The public endpoint answers the same way (it must not reveal accounts) but issues no 3rd code.
    assert (await api.post(url, json={"email": "a@test.pk"})).status_code == 200
    assert (await _rows(db_maker, "SELECT count(*) FROM verification_codes"))[0][0] == 2


# ---------------------------------------------------------------------------
# Phone numbers and SMS codes
# ---------------------------------------------------------------------------
async def test_phone_numbers_are_validated_and_normalised(api):
    r = await api.post("/api/v1/auth/register", json={
        "email": "p@test.pk", "password": PASSWORD, "full_name": "Phone User", "phone_number": "12345"})
    assert r.status_code == 422
    r = await api.post("/api/v1/auth/register", json={
        "email": "p@test.pk", "password": PASSWORD, "full_name": "Phone User", "phone_number": "0300-123 4567"})
    assert r.status_code == 201 and r.json()["phone_number"] == "+923001234567"
    assert r.json()["is_phone_verified"] is False


async def test_phone_verification_with_console_sms(api, outbox, db_maker):
    user = await register(api, "a@test.pk")
    send = "/api/v1/auth/phone/send-code"
    assert (await api.post(send, headers=user.headers)).status_code == 400  # no number yet
    await api.patch("/api/v1/auth/me", headers=user.headers, json={"phone_number": "03001234567"})
    r = await api.post(send, headers=user.headers)
    assert r.status_code == 200, r.text
    assert r.json()["delivery"] == "logged" and r.json()["destination"] == "+92 300 ****567"
    code = outbox.codes()[-1]
    assert (await api.post(send, headers=user.headers)).status_code == 429  # cooldown
    r = await api.post("/api/v1/auth/phone/verify-code", headers=user.headers, json={"code": code})
    assert r.status_code == 200 and r.json()["is_phone_verified"] is True
    assert (await api.post(send, headers=user.headers)).status_code == 409
    rows = await _rows(db_maker, "SELECT to_masked, status, backend FROM sms_messages")
    assert rows == [("+92 300 ****567", "logged", "console")]
    # Changing the number removes the verification.
    r = await api.patch("/api/v1/auth/me", headers=user.headers, json={"phone_number": "03111234567"})
    assert r.json()["is_phone_verified"] is False
    assert (await api.post("/api/v1/auth/phone/verify-code")).status_code == 401


async def test_phone_code_is_bound_to_the_number_it_was_sent_to(api, outbox, monkeypatch):
    user = await register(api, "a@test.pk")
    await api.patch("/api/v1/auth/me", headers=user.headers, json={"phone_number": "03001234567"})
    await api.post("/api/v1/auth/phone/send-code", headers=user.headers)
    code = outbox.codes()[-1]
    await api.patch("/api/v1/auth/me", headers=user.headers, json={"phone_number": "03111234567"})
    r = await api.post("/api/v1/auth/phone/verify-code", headers=user.headers, json={"code": code})
    assert r.status_code == 400


async def test_sms_disabled_reports_unavailable(api, monkeypatch, db_maker):
    monkeypatch.setattr(settings, "SMS_BACKEND", "disabled")
    user = await register(api, "a@test.pk")
    await api.patch("/api/v1/auth/me", headers=user.headers, json={"phone_number": "03001234567"})
    r = await api.post("/api/v1/auth/phone/send-code", headers=user.headers)
    assert r.status_code == 503 and "not available" in r.json()["detail"]
    rows = await _rows(db_maker, "SELECT consumed_at IS NOT NULL FROM verification_codes WHERE purpose='phone_verify'")
    assert rows == [(True,)]  # the undeliverable code was cancelled


class _FakeTwilio(BaseHTTPRequestHandler):
    requests: list = []
    reply = (201, {"sid": "SM0123456789abcdef", "status": "queued"})

    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        type(self).requests.append({"path": self.path, "auth": self.headers.get("Authorization"), "form": parse_qs(body)})
        code, payload = type(self).reply
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def twilio(monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), _FakeTwilio)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    _FakeTwilio.requests = []
    _FakeTwilio.reply = (201, {"sid": "SM0123456789abcdef", "status": "queued"})
    monkeypatch.setattr(settings, "SMS_BACKEND", "twilio")
    monkeypatch.setattr(settings, "TWILIO_ACCOUNT_SID", "AC_test_sid")
    monkeypatch.setattr(settings, "TWILIO_AUTH_TOKEN", "test_token")
    monkeypatch.setattr(settings, "TWILIO_FROM_NUMBER", "+15005550006")
    monkeypatch.setattr(settings, "TWILIO_API_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    yield _FakeTwilio
    server.shutdown()


async def test_twilio_request_and_accepted_status(api, twilio, db_maker):
    user = await register(api, "a@test.pk")
    await api.patch("/api/v1/auth/me", headers=user.headers, json={"phone_number": "03001234567"})
    r = await api.post("/api/v1/auth/phone/send-code", headers=user.headers)
    assert r.status_code == 200, r.text
    assert r.json()["delivery"] == "accepted" and "accepted" in r.json()["message"]
    sent = twilio.requests[-1]
    assert sent["path"] == "/2010-04-01/Accounts/AC_test_sid/Messages.json"
    assert sent["auth"].startswith("Basic ")
    assert sent["form"]["To"] == ["+923001234567"] and sent["form"]["From"] == ["+15005550006"]
    code = re.search(r"\d{6}", sent["form"]["Body"][0]).group(0)
    rows = await _rows(db_maker, "SELECT status, provider_message_id, provider_status FROM sms_messages")
    assert rows == [("accepted", "SM0123456789abcdef", "queued")]
    r = await api.post("/api/v1/auth/phone/verify-code", headers=user.headers, json={"code": code})
    assert r.json()["is_phone_verified"] is True


async def test_twilio_refusal_is_reported_and_code_cancelled(api, twilio, db_maker):
    twilio.reply = (400, {"code": 21211, "message": "Invalid 'To' Phone Number"})
    user = await register(api, "a@test.pk")
    await api.patch("/api/v1/auth/me", headers=user.headers, json={"phone_number": "03001234567"})
    r = await api.post("/api/v1/auth/phone/send-code", headers=user.headers)
    assert r.status_code == 502
    code = re.search(r"\d{6}", twilio.requests[-1]["form"]["Body"][0]).group(0)
    r = await api.post("/api/v1/auth/phone/verify-code", headers=user.headers, json={"code": code})
    assert r.status_code == 400  # never usable: the provider did not take it
    rows = await _rows(db_maker, "SELECT status, error FROM sms_messages")
    assert rows[0][0] == "failed" and "21211" in rows[0][1]


async def test_production_refuses_console_sms_and_incomplete_twilio():
    from pydantic import ValidationError

    from app.core.config import Settings

    base = dict(ENVIRONMENT="production", SECRET_KEY="k" * 40, CSRF_SECRET_KEY="c" * 40, COOKIE_SECURE=True,
                FRONTEND_BASE_URL="https://pakfind.pk", EMAIL_BACKEND="disabled", _env_file=None)
    Settings(**base, SMS_BACKEND="disabled")
    Settings(**base, SMS_BACKEND="twilio", TWILIO_ACCOUNT_SID="AC1", TWILIO_AUTH_TOKEN="t", TWILIO_FROM_NUMBER="+1500")
    for bad in (dict(SMS_BACKEND="console"), dict(SMS_BACKEND="twilio", TWILIO_ACCOUNT_SID="AC1"),
                dict(SMS_BACKEND="twilio", TWILIO_ACCOUNT_SID="AC1", TWILIO_AUTH_TOKEN="t",
                     TWILIO_FROM_NUMBER="+1500", TWILIO_API_BASE_URL="http://api.twilio.com")):
        with pytest.raises(ValidationError):
            Settings(**base, **bad)


# ---------------------------------------------------------------------------
# Password reset with a code
# ---------------------------------------------------------------------------
async def test_password_reset_with_code(api, outbox):
    user = await register(api, "a@test.pk")
    forgot = "/api/v1/auth/password/forgot"
    r = await api.post(forgot, json={"email": "a@test.pk"})
    unknown = await api.post(forgot, json={"email": "nobody@test.pk"})
    assert r.status_code == 200 and r.json() == unknown.json()
    code = outbox.codes()[-1]
    wrong = "000000" if code != "000000" else "111111"
    check = "/api/v1/auth/password/verify-code"
    assert (await api.post(check, json={"email": "a@test.pk", "code": wrong})).status_code == 400
    assert (await api.post(check, json={"email": "a@test.pk", "code": code})).status_code == 200
    reset = "/api/v1/auth/password/reset"
    r = await api.post(reset, json={"email": "a@test.pk", "code": code, "new_password": "N3wPassword!x"})
    assert r.status_code == 200, r.text
    again = await api.post(reset, json={"email": "a@test.pk", "code": code, "new_password": "Other0ne!xyz"})
    assert again.status_code == 400  # single use
    assert (await api.get("/api/v1/auth/me", headers=user.headers)).status_code == 401  # sessions ended
    r = await api.post("/api/v1/auth/login", json={"email": "a@test.pk", "password": PASSWORD})
    assert r.status_code == 401
    await login(api, "a@test.pk", "N3wPassword!x")


async def test_password_reset_code_not_sent_without_email_delivery(api, monkeypatch, db_maker):
    await register(api, "a@test.pk")
    monkeypatch.setattr(settings, "EMAIL_BACKEND", "disabled")
    r = await api.post("/api/v1/auth/password/forgot", json={"email": "a@test.pk"})
    assert r.json()["delivery"] == "not_sent" and "not enabled" in r.json()["message"]
    rows = await _rows(db_maker, "SELECT count(*) FROM verification_codes WHERE purpose='password_reset'")
    assert rows == [(0,)]


# ---------------------------------------------------------------------------
# Comparison and admin console
# ---------------------------------------------------------------------------
async def test_compare_products(api, world):
    w = await world()
    a = await create_product(api, w["seller"], w["category_id"], title="Clay Pot", price=150000)
    b = await create_product(api, w["seller"], w["category_id"], title="Steel Pot", price=90000, stock=0)
    url = "/api/v1/products/compare"
    r = await api.get(url, params=[("ids", a["id"]), ("ids", b["id"])])
    assert r.status_code == 200, r.text
    rows = r.json()
    assert [x["id"] for x in rows] == [a["id"], b["id"]]
    assert rows[0]["min_price_paisa"] == 150000 and rows[0]["in_stock"] is True
    assert rows[1]["in_stock"] is False and rows[0]["category_name"]
    assert "min_bargain_price_paisa" not in json.dumps(rows)
    assert (await api.get(url, params=[("ids", a["id"])])).status_code == 422
    assert (await api.get(url, params=[("ids", a["id"]), ("ids", a["id"])])).status_code == 400
    missing = "00000000-0000-0000-0000-000000000000"
    assert (await api.get(url, params=[("ids", a["id"]), ("ids", missing)])).status_code == 404


async def test_admin_summary_counts_real_rows(api, world):
    w = await world()
    await create_product(api, w["seller"], w["category_id"])
    r = await api.get("/api/v1/admin/summary", headers=w["admin"].headers)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["users_total"] == 4
    assert s["users_by_role"]["seller"] == 1 and s["users_by_role"]["admin"] == 1
    assert s["sellers_by_status"] == {"verified": 1}
    assert s["products_active"] == 1 and s["orders_total"] == 0
    assert len(s["orders_last_14_days"]) == 14 and all(d["orders"] == 0 for d in s["orders_last_14_days"])
    assert (await api.get("/api/v1/admin/summary", headers=w["buyer"].headers)).status_code == 403
    assert (await api.get("/api/v1/admin/summary")).status_code == 401


async def test_admin_product_moderation_is_audited(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"], title="Fake Watch")
    A = w["admin"].headers
    rows = (await api.get("/api/v1/admin/products", headers=A, params={"q": "watch"})).json()
    assert [x["id"] for x in rows] == [p["id"]] and rows[0]["seller_name"] == "Lahore Crafts"
    url = f"/api/v1/admin/products/{p['id']}/status"
    assert (await api.patch(url, headers=A, json={"is_active": False, "reason": "short"})).status_code == 422
    r = await api.patch(url, headers=A, json={"is_active": False, "reason": "Counterfeit reported and confirmed"})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert (await api.get(f"/api/v1/products/public/{p['slug']}")).status_code == 404
    assert (await api.patch(url, headers=A, json={"is_active": False, "reason": "Counterfeit again here"})).status_code == 409
    logs = (await api.get("/api/v1/admin/audit-logs", headers=A, params={"action": "product.moderation"})).json()
    assert logs and logs[0]["entity_id"] == p["id"]
    assert (await api.patch(url, headers=w["seller"].headers, json={"is_active": True, "reason": "Please restore it"})).status_code == 403
    assert (await api.get("/api/v1/admin/brand-listings", headers=A)).json() == []
    brand = (await api.get("/api/v1/admin/brands", headers=A)).json()[0]
    await api.patch(f"/api/v1/brands/{brand['id']}", headers=A, json={"is_active": False})
    assert brand["id"] not in {b["id"] for b in (await api.get("/api/v1/brands")).json()}
    assert brand["id"] in {b["id"] for b in (await api.get("/api/v1/admin/brands", headers=A)).json()}
    assert (await api.get("/api/v1/admin/brands", headers=w["buyer"].headers)).status_code == 403


async def test_admin_categories_include_inactive(api, world):
    w = await world()
    A = w["admin"].headers
    cats = (await api.get("/api/v1/admin/categories", headers=A)).json()
    target = cats[0]
    r = await api.patch(f"/api/v1/categories/{target['id']}", headers=A, json={"is_active": False})
    assert r.status_code == 200, r.text
    public = {c["id"] for c in (await api.get("/api/v1/categories")).json()}
    assert target["id"] not in public
    rows = {c["id"]: c for c in (await api.get("/api/v1/admin/categories", headers=A)).json()}
    assert rows[target["id"]]["is_active"] is False
    assert (await api.get("/api/v1/admin/categories", headers=w["buyer"].headers)).status_code == 403


async def test_demo_seed_is_labelled_idempotent_and_development_only(api, db_maker, monkeypatch):
    from app.db.demo_seed import DEMO_PRODUCT_COUNT, DEMO_STORE, NOTE, seed_demo

    async with db_maker() as db:
        store, created = await seed_demo(db)
    async with db_maker() as db:
        _, again = await seed_demo(db)
    assert store.business_name == DEMO_STORE and created == DEMO_PRODUCT_COUNT and again == 0
    r = await api.get("/api/v1/search/products", params={"seller_slug": "pakfind-demo-store", "page_size": 50})
    assert r.json()["total"] == 12
    assert all(i["seller_name"] == DEMO_STORE and i["is_sample"] for i in r.json()["items"])
    # Every demo store is labelled as demo and every demo product as sample data.
    stores = (await api.get("/api/v1/sellers", params={"limit": 50})).json()
    assert len(stores) == 5 and all(s["business_name"].endswith(("(demo)", "(sample data)")) for s in stores)
    everything = (await api.get("/api/v1/search/products", params={"page_size": 50})).json()
    assert everything["total"] == DEMO_PRODUCT_COUNT and all(i["is_sample"] for i in everything["items"])
    # Photos are free-licence Unsplash links; the cricket ball has none (no suitable free photo).
    with_photo = [i for i in everything["items"] if i["primary_image_url"]]
    assert all(i["primary_image_url"].startswith("https://images.unsplash.com/") for i in with_photo)
    assert len(with_photo) == DEMO_PRODUCT_COUNT - 1
    # The same kind of product from several shops (search-based comparison).
    kurtas = (await api.get("/api/v1/search/products", params={"query": "white kurta"})).json()["items"]
    assert len({k["seller_slug"] for k in kurtas}) >= 2
    detail = (await api.get(f"/api/v1/products/public/{r.json()['items'][0]['slug']}")).json()
    assert detail["description"].startswith(NOTE)
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    async with db_maker() as db:
        with pytest.raises(RuntimeError):
            await seed_demo(db)
