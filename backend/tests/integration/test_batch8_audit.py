"""Batch 8 — audit follow-ups (real PostgreSQL)."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from .conftest import PASSWORD, register

pytestmark = pytest.mark.integration


async def test_login_returns_csrf_token_header_matching_cookie(api):
    await register(api, "b@test.pk")
    r = await api.post("/api/v1/auth/login", json={"email": "b@test.pk", "password": PASSWORD})
    assert r.status_code == 200
    header = r.headers["X-CSRF-Token"]
    assert header and header == r.cookies.get("csrf_token")
    # A cookie-authenticated write succeeds with the header value.
    r = await api.patch("/api/v1/auth/me", headers={"X-CSRF-Token": header}, json={"full_name": "Cookie User"})
    api.cookies.clear()
    assert r.status_code == 200, r.text


async def test_foreign_key_lookups_are_indexed(db_maker):
    async with db_maker() as db:
        names = set(
            (await db.execute(text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"))).scalars().all()
        )
    for name in ("ix_order_items_product_id", "ix_order_items_variant_id", "ix_cart_items_variant_id",
                 "ix_cart_items_bargain_session_id", "ix_user_roles_role_id"):
        assert name in names
