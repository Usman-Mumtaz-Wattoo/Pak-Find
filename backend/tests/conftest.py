import os
import socket
import pytest
from collections.abc import AsyncGenerator
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import engine
from app.main import create_application


@pytest.fixture(autouse=True)
def rate_limit_mode(monkeypatch):
    """Legacy unit tests use mocked sessions that cannot run the PostgreSQL rate-limit
    upsert, so rate limiting is off here. The integration package overrides this
    fixture and keeps it on against the real database."""
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)


@pytest.fixture(autouse=True)
def review_summary_stub(monkeypatch):
    """Legacy mocked sessions cannot run the rating aggregate query; return an empty
    summary. Integration tests override this fixture and use the real query."""
    from app.schemas.review import RatingSummary
    from app.services import review_service

    async def _empty(*args, **kwargs):
        return RatingSummary()

    monkeypatch.setattr(review_service, "summary", _empty)


@pytest.fixture(autouse=True)
def email_delivery_stub(monkeypatch):
    """Legacy tests use mocked sessions; background e-mail delivery is not run there.
    The integration package overrides this fixture and delivers for real."""
    from app.services import email_service

    async def _noop(*args, **kwargs):
        return None

    monkeypatch.setattr(email_service, "deliver_in_background", _noop)


@pytest.fixture(autouse=True)
def verification_code_stub(monkeypatch):
    """Legacy mocked-session tests cannot run the code queries (Batch 9); a fixed code is
    issued instead. The integration package overrides this fixture with the real service."""
    from app.services import verification_service

    async def _issue(*args, **kwargs):
        return "123456"

    monkeypatch.setattr(verification_service, "issue", _issue)


@pytest.fixture
def app():
    return create_application()


@pytest.fixture
async def client(app) -> AsyncGenerator[AsyncClient, None]:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test"
    ) as ac:
        yield ac


def is_postgres_port_open(host: str, port: int) -> bool:
    """Check if PostgreSQL network port is actively listening."""
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


# Async engine configured specifically for integration tests (dedicated test DB or default)
test_engine = create_async_engine(
    settings.SQLALCHEMY_TEST_DATABASE_URI,
    echo=False,
    future=True,
)

TestingSessionLocal = async_sessionmaker(
    bind=test_engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    class_=AsyncSession,
)


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield an AsyncSession for integration tests.

    - Gracefully skips if the PostgreSQL daemon port is offline/closed.
    - If PostgreSQL is running but authentication fails with placeholder credentials,
      skips with an explicit notice (or fails if STRICT_DB_AUTH=1).
    - Ensures tests run against a dedicated test database target.
    """
    if not is_postgres_port_open(settings.POSTGRES_SERVER, settings.POSTGRES_PORT):
        pytest.skip(
            f"PostgreSQL service is offline (port {settings.POSTGRES_PORT} unreachable on {settings.POSTGRES_SERVER}). "
            "Start the PostgreSQL service to run integration tests."
        )

    # First attempt: connect to dedicated test database
    try:
        async with test_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        exc_str = str(exc).lower()
        strict = os.environ.get("STRICT_DB_AUTH") == "1"

        if "password authentication failed" in exc_str or "authentication failed" in exc_str:
            msg = (
                f"PostgreSQL password authentication failed for user '{settings.POSTGRES_USER}'. "
                "Please configure your valid password in 'backend/.env' under POSTGRES_PASSWORD "
                "or DATABASE_URL to enable live database integration tests."
            )
            if strict:
                pytest.fail(msg)
            else:
                pytest.skip(msg)
        elif "does not exist" in exc_str and "database" in exc_str:
            # Fallback to main dev database check
            try:
                async with engine.connect() as dev_conn:
                    await dev_conn.execute(text("SELECT 1"))
            except Exception as dev_exc:
                dev_exc_str = str(dev_exc).lower()
                if "password authentication failed" in dev_exc_str or "authentication failed" in dev_exc_str:
                    msg = (
                        f"PostgreSQL password authentication failed for user '{settings.POSTGRES_USER}'. "
                        "Please configure your valid password in 'backend/.env' under POSTGRES_PASSWORD "
                        "or DATABASE_URL."
                    )
                    if strict:
                        pytest.fail(msg)
                    else:
                        pytest.skip(msg)
                msg = (
                    f"Test database '{settings.POSTGRES_TEST_DB}' and dev database '{settings.POSTGRES_DB}' "
                    "are not available. Please create the database: "
                    f"psql -U {settings.POSTGRES_USER} -c 'CREATE DATABASE {settings.POSTGRES_TEST_DB};'"
                )
                if strict:
                    pytest.fail(msg)
                else:
                    pytest.skip(msg)
        else:
            if strict:
                raise exc
            else:
                pytest.skip(f"Database connection error: {exc}")

    async with TestingSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
