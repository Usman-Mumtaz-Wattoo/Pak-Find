"""Real-PostgreSQL integration test harness.

Unlike the unit tests in ``tests/`` (which patch services and use ``AsyncMock``
sessions), every test in this package runs real HTTP requests against the
FastAPI app backed by a real PostgreSQL database (``POSTGRES_TEST_DB``).

Isolation: the schema is created once per run from the ORM metadata; before
each test every table is truncated and default roles/categories/brands are
re-seeded. Tests are skipped when PostgreSQL is unreachable, unless
``STRICT_DB=1`` is set (CI should set it so a missing database fails loudly).
"""

from __future__ import annotations

import os
import socket
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Dict, Optional

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401  (registers every table on Base.metadata)
from app.core.config import settings
from app.core.database import get_db, get_session_factory
from app.db import seed
from app.main import create_application
from app.models.base import Base
from tests.integration.safety import verify_test_database_safety

PASSWORD = "Str0ngPass!"

_schema_ready = False


def _postgres_reachable() -> bool:
    try:
        with socket.create_connection((settings.POSTGRES_SERVER, settings.POSTGRES_PORT), timeout=1.0):
            return True
    except OSError:
        return False


@pytest.fixture
async def db_engine():
    """A NullPool engine bound to the test database (one per test, per event loop)."""
    global _schema_ready
    if not _postgres_reachable():
        if os.environ.get("STRICT_DB") == "1":
            pytest.fail("PostgreSQL test database is unreachable and STRICT_DB=1")
        pytest.skip("PostgreSQL test database is unreachable")

    engine = create_async_engine(settings.SQLALCHEMY_TEST_DATABASE_URI, poolclass=NullPool)
    async with engine.begin() as conn:
        # STRICT SAFETY GUARD: Verify live database identity on this exact connection
        # before any drop_all, create_all, or TRUNCATE operation can occur.
        await verify_test_database_safety(
            conn=conn,
            app_uri=settings.SQLALCHEMY_DATABASE_URI,
            test_uri=settings.SQLALCHEMY_TEST_DATABASE_URI,
            app_db_name=settings.POSTGRES_DB,
            test_db_name=settings.POSTGRES_TEST_DB,
        )
        if not _schema_ready:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
            _schema_ready = True
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))

    maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with maker() as db:
        await seed.seed_roles(db)
        await seed.seed_categories(db)
        await seed.seed_brands(db)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture(autouse=True)
def rate_limit_mode(monkeypatch):
    """Rate limiting stays on against the real database (overrides the legacy fixture)."""
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)


@pytest.fixture(autouse=True)
def email_delivery_stub():
    """Real outbox delivery (overrides the legacy no-op)."""
    yield


@pytest.fixture(autouse=True)
def verification_code_stub():
    """Real verification codes against PostgreSQL (overrides the legacy stub)."""
    yield


@pytest.fixture(autouse=True)
def review_summary_stub():
    """Real rating aggregates against PostgreSQL (overrides the legacy stub)."""
    yield


@pytest.fixture
def db_maker(db_engine):
    return async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)


@pytest.fixture
async def api(db_maker) -> AsyncGenerator[AsyncClient, None]:
    """HTTP client for the real app with ``get_db`` pointed at the test database."""
    application = create_application()

    async def _get_db():
        async with db_maker() as session:
            yield session

    application.dependency_overrides[get_db] = _get_db
    application.dependency_overrides[get_session_factory] = lambda: db_maker
    transport = ASGITransport(app=application, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@dataclass
class Actor:
    id: str
    email: str
    headers: Dict[str, str]
    refresh_token: str
    csrf_token: str


async def login(api: AsyncClient, email: str, password: str = PASSWORD) -> Actor:
    r = await api.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    access = r.cookies.get("access_token")
    actor = Actor(
        id=r.json()["id"],
        email=email,
        headers={"Authorization": f"Bearer {access}"},
        refresh_token=r.cookies.get("refresh_token"),
        csrf_token=r.cookies.get("csrf_token"),
    )
    api.cookies.clear()
    return actor


async def mark_email_verified(email: str) -> None:
    """Test shortcut for "the user entered the e-mail code" (the real flow is tested in batch 9/10)."""
    engine = create_async_engine(settings.SQLALCHEMY_TEST_DATABASE_URI, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE users SET is_email_verified = true WHERE email = :e"), {"e": email.lower()})
    finally:
        await engine.dispose()


async def register(api: AsyncClient, email: str, role: str = "buyer", *, verify: bool = True) -> Optional[Actor]:
    """Register an account. Login requires a verified e-mail (Batch 10), so by default the
    address is marked verified and a logged-in Actor is returned; with ``verify=False`` the
    account stays unverified and None is returned."""
    r = await api.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": f"Test {role}", "role_name": role},
    )
    assert r.status_code == 201, r.text
    if not verify:
        return None
    await mark_email_verified(email)
    return await login(api, email)


@pytest.fixture
def make_admin(db_maker):
    async def _make(actor: Actor) -> Actor:
        async with db_maker() as db:
            await db.execute(
                text("INSERT INTO user_roles (user_id, role_id) SELECT :u, id FROM roles WHERE name='admin'"),
                {"u": actor.id},
            )
            await db.commit()
        return actor

    return _make


@pytest.fixture
def world(api, db_maker, make_admin):
    """Factory building a common marketplace: verified seller with delivery zone, buyers, admin."""

    async def _build(*, verify_seller: bool = True):
        cats = (await api.get("/api/v1/categories")).json()
        brands = (await api.get("/api/v1/brands")).json()
        seller = await register(api, "seller@test.pk", "seller")
        r = await api.post(
            "/api/v1/sellers/onboard",
            headers=seller.headers,
            json={
                "business_name": "Lahore Crafts",
                "city": "Lahore",
                "primary_area": "Gulberg",
                "delivery_zones": [{"city": "Lahore", "area_name": "Gulberg", "delivery_fee_paisa": 20000}],
            },
        )
        assert r.status_code == 201, r.text
        store = r.json()
        admin = await make_admin(await register(api, "admin@test.pk"))
        if verify_seller:
            r = await api.patch(
                f"/api/v1/admin/sellers/{store['id']}/verify", headers=admin.headers, json={"status": "verified"}
            )
            assert r.status_code == 200, r.text
        buyer = await register(api, "buyer@test.pk")
        buyer2 = await register(api, "buyer2@test.pk")
        return {
            "category_id": cats[0]["id"],
            "brands": {b["name"]: b for b in brands},
            "seller": seller,
            "store": store,
            "admin": admin,
            "buyer": buyer,
            "buyer2": buyer2,
        }

    return _build


SHIPPING = {
    "shipping_city": "Lahore",
    "shipping_area": "Gulberg",
    "shipping_address": "House 1, Street 2",
    "contact_phone": "03001234567",
}


async def create_product(
    api, seller: Actor, category_id: str, *, price=100000, variants=None, title="Clay Pot", stock=10, **extra
):
    """Create a product. Without ``variants`` it gets a default variant holding ``stock`` units."""
    body = {"category_id": category_id, "title": title, "description": "Handmade", "base_price_paisa": price, **extra}
    if variants is not None:
        body["variants"] = variants
    elif stock is not None:
        body["stock_quantity"] = stock
    r = await api.post("/api/v1/products", headers=seller.headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def deliver(
    api, seller: Actor, buyer: Actor, order_id: str, *, through: str = "delivered", pickup: bool = False
) -> None:
    """Move a confirmed/paid order through fulfilment. Delivery uses the buyer's one-time code."""
    steps = ("processing", "ready_for_pickup") if pickup else ("processing", "shipped", "out_for_delivery")
    for step in steps:
        r = await api.patch(f"/api/v1/orders/{order_id}/status", headers=seller.headers, json={"status": step})
        assert r.status_code == 200, (step, r.text)
        if step == through:
            return
    r = await api.post(f"/api/v1/orders/{order_id}/delivery-otp", headers=buyer.headers)
    assert r.status_code == 201, r.text
    r = await api.post(f"/api/v1/orders/{order_id}/confirm-delivery", headers=seller.headers, json={"otp": r.json()["otp"]})
    assert r.status_code == 200, r.text
