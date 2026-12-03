"""Batch 4 — authentication, session, rate-limit and HTTP hardening (real PostgreSQL).

Covers audit M-1 (persistent revocation), H-8 (refresh rotation, single-use reset),
H-11 (rate limiting), M-4 (CORS), M-12 (headers, errors, readiness, docs), L-3.
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text

from app.core.config import settings
from app.main import create_application
from app.services import auth_service

from .conftest import PASSWORD, login, mark_email_verified, register

pytestmark = pytest.mark.asyncio


async def _me(api, headers):
    return await api.get("/api/v1/auth/me", headers=headers)


# ---------------------------------------------------------------------------
# M-1 persistent logout
# ---------------------------------------------------------------------------
async def test_m1_logout_revocation_is_stored_in_database(api, db_maker):
    buyer = await register(api, "b@test.pk")
    r = await api.post("/api/v1/auth/logout", headers=buyer.headers)
    assert r.status_code == 200
    async with db_maker() as db:
        rows = (await db.execute(text("SELECT reason, token_type FROM revoked_tokens"))).all()
    assert rows == [("logout", "access")]
    assert (await _me(api, buyer.headers)).status_code == 401


async def test_m1_revocation_survives_a_new_application_instance(api, db_maker):
    """A fresh app (as after a restart / another worker) still rejects the logged-out token."""
    buyer = await register(api, "b@test.pk")
    assert (await api.post("/api/v1/auth/logout", headers=buyer.headers)).status_code == 200

    from httpx import ASGITransport, AsyncClient

    from app.core.database import get_db

    fresh = create_application()

    async def _get_db():
        async with db_maker() as session:
            yield session

    fresh.dependency_overrides[get_db] = _get_db
    async with AsyncClient(transport=ASGITransport(app=fresh), base_url="http://test") as other:
        assert (await other.get("/api/v1/auth/me", headers=buyer.headers)).status_code == 401


async def test_m1_logout_revokes_refresh_cookie(api, db_maker):
    buyer = await register(api, "b@test.pk")
    api.cookies.set("refresh_token", buyer.refresh_token)
    api.cookies.set("csrf_token", buyer.csrf_token)
    r = await api.post("/api/v1/auth/logout", headers=buyer.headers)
    assert r.status_code == 200
    api.cookies.clear()
    r = await api.post("/api/v1/auth/refresh", json={"refresh_token": buyer.refresh_token})
    assert r.status_code == 401


# ---------------------------------------------------------------------------
# H-8 refresh rotation and reuse detection
# ---------------------------------------------------------------------------
async def test_h8_refresh_rotates_and_old_token_is_single_use(api):
    buyer = await register(api, "b@test.pk")
    r = await api.post("/api/v1/auth/refresh", json={"refresh_token": buyer.refresh_token})
    assert r.status_code == 200, r.text
    new_access = r.cookies.get("access_token")
    new_refresh = r.cookies.get("refresh_token")
    api.cookies.clear()
    assert new_refresh and new_refresh != buyer.refresh_token
    assert (await _me(api, {"Authorization": f"Bearer {new_access}"})).status_code == 200


async def test_h8_refresh_reuse_revokes_every_session(api):
    buyer = await register(api, "b@test.pk")
    r = await api.post("/api/v1/auth/refresh", json={"refresh_token": buyer.refresh_token})
    assert r.status_code == 200
    rotated_access = r.cookies.get("access_token")
    rotated_refresh = r.cookies.get("refresh_token")
    api.cookies.clear()

    # The spent token comes back (stolen copy): rejected, and everything is revoked.
    r = await api.post("/api/v1/auth/refresh", json={"refresh_token": buyer.refresh_token})
    assert r.status_code == 401
    api.cookies.clear()
    assert (await _me(api, {"Authorization": f"Bearer {rotated_access}"})).status_code == 401
    assert (await _me(api, buyer.headers)).status_code == 401
    r = await api.post("/api/v1/auth/refresh", json={"refresh_token": rotated_refresh})
    assert r.status_code == 401
    # The real owner can still log in again.
    await login(api, "b@test.pk")


async def test_h8_concurrent_refresh_only_one_wins(api):
    buyer = await register(api, "b@test.pk")
    results = await asyncio.gather(
        *[api.post("/api/v1/auth/refresh", json={"refresh_token": buyer.refresh_token}) for _ in range(4)]
    )
    api.cookies.clear()
    codes = sorted(r.status_code for r in results)
    assert codes.count(200) == 1, codes
    assert codes.count(401) == 3, codes


async def test_h8_access_token_is_not_a_refresh_token(api):
    buyer = await register(api, "b@test.pk")
    access = buyer.headers["Authorization"].split()[1]
    r = await api.post("/api/v1/auth/refresh", json={"refresh_token": access})
    assert r.status_code == 401


async def test_h8_cookie_refresh_requires_csrf_header(api):
    buyer = await register(api, "b@test.pk")
    api.cookies.set("refresh_token", buyer.refresh_token)
    api.cookies.set("csrf_token", buyer.csrf_token)
    r = await api.post("/api/v1/auth/refresh")
    assert r.status_code == 403
    r = await api.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": buyer.csrf_token})
    assert r.status_code == 200, r.text
    api.cookies.clear()


async def test_h8_suspended_user_cannot_refresh(api, db_maker):
    buyer = await register(api, "b@test.pk")
    async with db_maker() as db:
        await db.execute(text("UPDATE users SET account_status='suspended' WHERE id=:u"), {"u": buyer.id})
        await db.commit()
    r = await api.post("/api/v1/auth/refresh", json={"refresh_token": buyer.refresh_token})
    assert r.status_code == 401


async def test_h8_reset_token_is_single_use_and_ends_sessions(api, db_maker):
    buyer = await register(api, "b@test.pk")
    from uuid import UUID

    token = auth_service.generate_password_reset_token(UUID(buyer.id), 0)
    r = await api.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "N3wPassword!x"})
    assert r.status_code == 200, r.text
    # Second use of the same token fails.
    r = await api.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "Other0ne!xyz"})
    assert r.status_code == 400
    # Old access and refresh tokens are dead.
    assert (await _me(api, buyer.headers)).status_code == 401
    r = await api.post("/api/v1/auth/refresh", json={"refresh_token": buyer.refresh_token})
    assert r.status_code == 401
    api.cookies.clear()
    # New password works, old one does not.
    r = await api.post("/api/v1/auth/login", json={"email": "b@test.pk", "password": PASSWORD})
    assert r.status_code == 401
    await login(api, "b@test.pk", "N3wPassword!x")


async def test_h8_reset_request_does_not_claim_an_email_was_sent(api, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_BACKEND", "disabled")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "SMTP_SENDER", "")
    r = await api.post("/api/v1/auth/request-password-reset", json={"email": "nobody@test.pk"})
    assert r.status_code == 200
    assert "not enabled" in r.json()["message"]


# ---------------------------------------------------------------------------
# H-11 rate limiting
# ---------------------------------------------------------------------------
async def test_h11_failed_logins_lock_the_account_window(api, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_FAILURES_PER_ACCOUNT", 3)
    await register(api, "b@test.pk")
    for _ in range(3):
        r = await api.post("/api/v1/auth/login", json={"email": "b@test.pk", "password": "wrong-password"})
        assert r.status_code == 401
    # Even the right password is refused inside the window.
    r = await api.post("/api/v1/auth/login", json={"email": "b@test.pk", "password": PASSWORD})
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) > 0
    # Another account is unaffected.
    await register(api, "c@test.pk")


async def test_h11_login_ip_limit(api, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_PER_IP", 2)
    for _ in range(2):
        r = await api.post("/api/v1/auth/login", json={"email": "x@test.pk", "password": "nope-nope"})
        assert r.status_code == 401
    r = await api.post("/api/v1/auth/login", json={"email": "x@test.pk", "password": "nope-nope"})
    assert r.status_code == 429


async def test_h11_register_and_reset_limits(api, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_REGISTER_PER_IP", 1)
    monkeypatch.setattr(settings, "RATE_LIMIT_RESET_PER_ACCOUNT", 1)
    body = {"email": "r1@test.pk", "password": PASSWORD, "full_name": "R One"}
    assert (await api.post("/api/v1/auth/register", json=body)).status_code == 201
    body["email"] = "r2@test.pk"
    assert (await api.post("/api/v1/auth/register", json=body)).status_code == 429
    assert (await api.post("/api/v1/auth/request-password-reset", json={"email": "r1@test.pk"})).status_code == 200
    assert (await api.post("/api/v1/auth/request-password-reset", json={"email": "r1@test.pk"})).status_code == 429


async def test_h11_concurrent_attempts_share_one_counter(api, monkeypatch, db_maker):
    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_PER_IP", 5)
    results = await asyncio.gather(
        *[api.post("/api/v1/auth/login", json={"email": "x@test.pk", "password": "nope-nope"}) for _ in range(8)]
    )
    codes = sorted(r.status_code for r in results)
    assert codes.count(401) == 5 and codes.count(429) == 3, codes
    async with db_maker() as db:
        total = await db.scalar(text("SELECT sum(count) FROM rate_limit_buckets WHERE key LIKE 'login_ip:%'"))
    assert total == 8


async def test_h11_buckets_store_hashed_emails(api, db_maker):
    await api.post("/api/v1/auth/login", json={"email": "secret@test.pk", "password": "nope-nope"})
    async with db_maker() as db:
        keys = (await db.execute(text("SELECT key FROM rate_limit_buckets"))).scalars().all()
    assert keys and not any("secret@test.pk" in k for k in keys)


# ---------------------------------------------------------------------------
# L-3 bcrypt limit, M-12 headers/errors/readiness, M-4 CORS, docs
# ---------------------------------------------------------------------------
async def test_l3_password_over_72_bytes_is_rejected_not_truncated(api):
    body = {"email": "long@test.pk", "password": "Aa1!" + "x" * 70, "full_name": "Long Pass"}
    r = await api.post("/api/v1/auth/register", json=body)
    assert r.status_code == 422


async def test_m12_security_headers_and_request_id(api):
    r = await api.get("/health", headers={"X-Request-ID": "trace-12345678"})
    assert r.headers["X-Request-ID"] == "trace-12345678"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    r = await api.get("/health", headers={"X-Request-ID": "bad id\nwith newline"})
    assert r.headers["X-Request-ID"] != "bad id\nwith newline"
    r = await api.post("/api/v1/auth/login", json={"email": "a@test.pk", "password": "x"})
    assert r.headers["Cache-Control"] == "no-store"


async def test_m12_readiness_checks_database(api):
    r = await api.get("/health/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ready" and body["database"] == "up"
    # Capability flags are booleans/gateway names only: no secrets or credentials are exposed.
    caps = body.get("capabilities", {})
    assert set(caps) <= {"llm_configured", "image_search_embeddings", "payment_gateways", "email_delivery", "sms_delivery"}
    assert all(isinstance(v, (bool, list)) for v in caps.values())


async def test_m12_unhandled_errors_do_not_leak_details(db_maker):
    from httpx import ASGITransport, AsyncClient

    application = create_application()

    @application.get("/boom")
    async def boom():
        raise RuntimeError("SELECT secret FROM users")

    async with AsyncClient(
        transport=ASGITransport(app=application, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        r = await client.get("/boom")
    assert r.status_code == 500
    assert "secret" not in r.text
    assert r.json()["detail"] == "Internal server error"


async def test_m12_docs_disabled_outside_development(monkeypatch):
    from httpx import ASGITransport, AsyncClient

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ENABLE_API_DOCS", None)
    application = create_application()
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
        assert (await client.get("/api/v1/docs")).status_code == 404
        assert (await client.get("/api/v1/openapi.json")).status_code == 404


async def test_m4_cors_allows_only_configured_origins(monkeypatch):
    from httpx import ASGITransport, AsyncClient

    monkeypatch.setattr(settings, "CORS_ORIGINS", "https://app.pakfind.pk")
    application = create_application()
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
        ok = await client.options(
            "/api/v1/products",
            headers={"Origin": "https://app.pakfind.pk", "Access-Control-Request-Method": "GET"},
        )
        bad = await client.options(
            "/api/v1/products",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
        )
    assert ok.headers.get("access-control-allow-origin") == "https://app.pakfind.pk"
    assert ok.headers.get("access-control-allow-credentials") == "true"
    assert "access-control-allow-origin" not in bad.headers


async def test_production_config_refuses_wildcard_cors_and_disabled_rate_limits():
    from pydantic import ValidationError

    from app.core.config import Settings

    good = dict(
        ENVIRONMENT="production",
        SECRET_KEY="k" * 40,
        CSRF_SECRET_KEY="c" * 40,
        COOKIE_SECURE=True,
        EMAIL_BACKEND="disabled",
        FRONTEND_BASE_URL="https://pakfind.pk",
        SMS_BACKEND="disabled",  # Batch 9
    )
    Settings(**good, _env_file=None)
    with pytest.raises(ValidationError):
        Settings(**good, CORS_ORIGINS="*", _env_file=None)
    with pytest.raises(ValidationError):
        Settings(**good, RATE_LIMIT_ENABLED=False, _env_file=None)


# ---------------------------------------------------------------------------
# Admin account control and audit trail (M-7)
# ---------------------------------------------------------------------------
async def test_m7_admin_suspension_ends_sessions_and_is_audited(api, make_admin):
    admin = await make_admin(await register(api, "admin@test.pk"))
    buyer = await register(api, "b@test.pk")
    r = await api.patch(
        f"/api/v1/admin/users/{buyer.id}/status",
        headers=admin.headers,
        json={"status": "suspended", "reason": "Repeated fraud reports"},
    )
    assert r.status_code == 200, r.text
    assert (await _me(api, buyer.headers)).status_code == 401
    r = await api.post("/api/v1/auth/refresh", json={"refresh_token": buyer.refresh_token})
    assert r.status_code == 401
    api.cookies.clear()
    r = await api.post("/api/v1/auth/login", json={"email": "b@test.pk", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["error"] == "account_suspended" and "access_token" not in r.cookies
    wrong = await api.post("/api/v1/auth/login", json={"email": "b@test.pk", "password": "Wrong-pass-1"})
    assert wrong.status_code == 401  # the state is only revealed after the correct password

    logs = (await api.get("/api/v1/admin/audit-logs?action=user.status_change", headers=admin.headers)).json()
    assert len(logs) == 1
    assert logs[0]["actor_id"] == admin.id and logs[0]["entity_id"] == buyer.id
    assert logs[0]["details"] == {"previous": "active", "new": "suspended", "reason": "Repeated fraud reports"}

    # Reactivation lets the user log in again.
    r = await api.patch(
        f"/api/v1/admin/users/{buyer.id}/status",
        headers=admin.headers,
        json={"status": "active", "reason": "Investigation closed, no fraud"},
    )
    assert r.status_code == 200
    await login(api, "b@test.pk")


async def test_m7_admin_status_guards(api, make_admin):
    admin = await make_admin(await register(api, "admin@test.pk"))
    buyer = await register(api, "b@test.pk")
    body = {"status": "suspended", "reason": "Testing the guards"}
    assert (await api.patch(f"/api/v1/admin/users/{admin.id}/status", headers=admin.headers, json=body)).status_code == 400
    assert (await api.patch(f"/api/v1/admin/users/{admin.id}/status", headers=buyer.headers, json=body)).status_code == 403
    assert (await api.get("/api/v1/admin/audit-logs", headers=buyer.headers)).status_code == 403
    r = await api.patch(f"/api/v1/admin/users/{buyer.id}/status", headers=admin.headers, json={**body, "reason": "short"})
    assert r.status_code == 422
    r = await api.patch(
        f"/api/v1/admin/users/{buyer.id}/status", headers=admin.headers, json={"status": "active", "reason": "Already active test"}
    )
    assert r.status_code == 409
    r = await api.patch(
        "/api/v1/admin/users/00000000-0000-0000-0000-000000000000/status", headers=admin.headers, json=body
    )
    assert r.status_code == 404


async def test_m7_failed_admin_action_leaves_no_audit_row(api, make_admin):
    admin = await make_admin(await register(api, "admin@test.pk"))
    r = await api.post(
        "/api/v1/admin/orders/00000000-0000-0000-0000-000000000000/delivery-override",
        headers=admin.headers,
        json={"reason": "Courier receipt shows delivery"},
    )
    assert r.status_code == 404
    logs = (await api.get("/api/v1/admin/audit-logs", headers=admin.headers)).json()
    assert logs == []


async def test_m7_seller_verification_is_audited(api, world):
    w = await world()
    logs = (await api.get("/api/v1/admin/audit-logs?entity_type=seller_profile", headers=w["admin"].headers)).json()
    assert [entry["action"] for entry in logs] == ["seller.verification_decision"]
    assert logs[0]["entity_id"] == w["store"]["id"]


# ---------------------------------------------------------------------------
# M-6 pagination, M-14 image URLs, M-11 admin bootstrap
# ---------------------------------------------------------------------------
async def test_m6_lists_are_bounded_and_paginated(api, world):
    from .conftest import create_product

    w = await world()
    for i in range(3):
        await create_product(api, w["seller"], w["category_id"], title=f"Pot {i}")
    page1 = (await api.get("/api/v1/products/me?limit=2", headers=w["seller"].headers)).json()
    page2 = (await api.get("/api/v1/products/me?limit=2&offset=2", headers=w["seller"].headers)).json()
    assert len(page1) == 2 and len(page2) == 1
    assert not {p["id"] for p in page1} & {p["id"] for p in page2}
    assert (await api.get("/api/v1/products/me?limit=500", headers=w["seller"].headers)).status_code == 422
    assert (await api.get("/api/v1/orders/buyer?offset=-1", headers=w["buyer"].headers)).status_code == 422
    for url in ("/api/v1/orders/buyer", "/api/v1/bargains/buyer", "/api/v1/enquiries/buyer", "/api/v1/disputes/me"):
        assert (await api.get(f"{url}?limit=1", headers=w["buyer"].headers)).status_code == 200, url
    # The inventory review still sees every product, not one page.
    review = (await api.get("/api/v1/products/me/inventory-review", headers=w["seller"].headers)).json()
    assert isinstance(review, list)


async def test_m14_image_urls_must_be_https(api, world):
    from .conftest import create_product

    w = await world()
    for bad in ("javascript:alert(1)", "http://cdn.example.pk/a.jpg", "/uploads/a.jpg",
                "data:image/png;base64,AAAA", "https://user:pw@cdn.example.pk/a.jpg", "https://cdn.example.pk/a b.jpg"):
        r = await api.post("/api/v1/products", headers=w["seller"].headers, json={
            "category_id": w["category_id"], "title": "Pot", "description": "d", "base_price_paisa": 1000,
            "stock_quantity": 1, "images": [{"image_url": bad}]})
        assert r.status_code == 422, bad
    p = await create_product(api, w["seller"], w["category_id"], images=[{"image_url": "https://cdn.example.pk/a.jpg"}])
    assert p["images"][0]["image_url"] == "https://cdn.example.pk/a.jpg"


async def test_m11_cli_bootstraps_admin_and_is_idempotent(api, db_maker):
    from app.cli import grant_admin

    async with db_maker() as db:
        with pytest.raises(Exception):
            await grant_admin(db, "owner@test.pk", "Owner", "short")
    async with db_maker() as db:
        user, created = await grant_admin(db, "owner@test.pk", "Owner", PASSWORD)
        assert created
    async with db_maker() as db:
        _, created = await grant_admin(db, "owner@test.pk", "Owner", None)  # promote again, no password needed
        assert not created
        roles = (await db.execute(text(
            "SELECT count(*) FROM user_roles ur JOIN roles r ON r.id=ur.role_id WHERE r.name='admin' AND ur.user_id=:u"),
            {"u": user.id})).scalar()
        assert roles == 1
        audited = (await db.execute(text("SELECT count(*) FROM audit_logs WHERE action='user.admin_granted_cli'"))).scalar()
        assert audited == 2
    # A CLI-created admin verifies the e-mail address like everyone else before logging in.
    refused = await api.post("/api/v1/auth/login", json={"email": "owner@test.pk", "password": PASSWORD})
    assert refused.status_code == 403 and refused.json()["error"] == "email_not_verified"
    await mark_email_verified("owner@test.pk")
    admin = await login(api, "owner@test.pk")
    assert (await api.get("/api/v1/admin/audit-logs", headers=admin.headers)).status_code == 200


async def test_m11_cli_admin_verified_flag_is_explicit_opt_in(api, db_maker):
    """`create-admin --verified` lets the operator vouch for the address (e.g. before SMTP works)."""
    from app.cli import grant_admin

    async with db_maker() as db:
        user, created = await grant_admin(db, "ops@test.pk", "Ops", PASSWORD, operator_verified=True)
        assert created and user.is_email_verified
    r = await api.post("/api/v1/auth/login", json={"email": "ops@test.pk", "password": PASSWORD})
    assert r.status_code == 200, r.text
