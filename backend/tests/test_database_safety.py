"""Unit tests for the hardened integration test database safety guard.

All tests use mocks and fakes. NO real databases are connected to,
and NO destructive operations are executed.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.exc import OperationalError

from tests.integration.safety import (
    DatabaseSafetyError,
    validate_test_connection_config,
    verify_test_database_safety,
)

VALID_APP_URI = "postgresql+asyncpg://postgres:secret@localhost:5432/pakfind_dev"
# Valid test URI uses the dedicated approved test role 'pakfind_test_user'
VALID_TEST_URI = "postgresql+asyncpg://pakfind_test_user:testpass@localhost:5432/pakfind_test"


class DummyResult:
    """Mock for SQLAlchemy execute result."""

    def __init__(self, row_dict):
        self._row_dict = row_dict

    def mappings(self):
        return self

    def one_or_none(self):
        return self._row_dict


# ---------------------------------------------------------------------------
# Static Configuration Validation Tests
# ---------------------------------------------------------------------------

def test_development_database_rejected_as_test_target():
    """Verify that targeting the development database raises DatabaseSafetyError."""
    with pytest.raises(DatabaseSafetyError, match="protected database|configured application database"):
        validate_test_connection_config(
            app_uri=VALID_APP_URI,
            test_uri="postgresql+asyncpg://pakfind_test_user:testpass@localhost:5432/pakfind_dev",
            app_db_name="pakfind_dev",
            test_db_name="pakfind_test",
        )


@pytest.mark.parametrize("protected_name", [
    "pakfind",
    "pakfind_prod",
    "pakfind_production",
    "pakfind_staging",
    "postgres",
    "template1",
])
def test_protected_databases_rejected(protected_name: str):
    """Verify that all protected/production database names are rejected."""
    with pytest.raises(DatabaseSafetyError, match="protected database"):
        validate_test_connection_config(
            app_uri=VALID_APP_URI,
            test_uri=f"postgresql+asyncpg://pakfind_test_user:testpass@localhost:5432/{protected_name}",
            app_db_name="pakfind_dev",
        )


def test_unapproved_test_database_naming_rejected():
    """Verify that databases not following test naming conventions (_test or pakfind_test) are rejected."""
    with pytest.raises(DatabaseSafetyError, match="test naming conventions"):
        validate_test_connection_config(
            app_uri=VALID_APP_URI,
            test_uri="postgresql+asyncpg://pakfind_test_user:testpass@localhost:5432/my_random_database",
            app_db_name="pakfind_dev",
        )


def test_identical_application_and_test_targets_rejected():
    """Verify that test URI resolving to the same database as application URI is rejected."""
    colliding_uri = "postgresql+asyncpg://pakfind_test_user:testpass@localhost:5432/shared_db_test"
    with pytest.raises(DatabaseSafetyError, match="exact same database target"):
        validate_test_connection_config(
            app_uri=colliding_uri,
            test_uri=colliding_uri,
            app_db_name=None,
        )


def test_superuser_postgres_rejected_in_config():
    """Verify that the PostgreSQL superuser 'postgres' is explicitly rejected for test execution."""
    with pytest.raises(DatabaseSafetyError, match="prohibited/superuser role|superuser or prohibited role"):
        validate_test_connection_config(
            app_uri=VALID_APP_URI,
            test_uri="postgresql+asyncpg://postgres:secret@localhost:5432/pakfind_test",
            app_db_name="pakfind_dev",
        )


def test_unauthorized_database_user_rejected_in_config():
    """Verify that any database user not in the approved test roles is rejected."""
    with pytest.raises(DatabaseSafetyError, match="not an authorized test-only role"):
        validate_test_connection_config(
            app_uri=VALID_APP_URI,
            test_uri="postgresql+asyncpg://random_developer:secret@localhost:5432/pakfind_test",
            app_db_name="pakfind_dev",
        )


def test_missing_or_empty_configuration_rejected():
    """Verify that missing or unparseable URIs fail closed."""
    with pytest.raises(DatabaseSafetyError, match="empty or not configured"):
        validate_test_connection_config(app_uri=VALID_APP_URI, test_uri="")

    with pytest.raises(DatabaseSafetyError, match="does not specify a target database"):
        validate_test_connection_config(app_uri=VALID_APP_URI, test_uri="postgresql+asyncpg://pakfind_test_user:secret@localhost:5432/")


def test_approved_disposable_test_configuration_accepted():
    """Verify that an approved disposable test configuration with dedicated test role passes."""
    validate_test_connection_config(
        app_uri=VALID_APP_URI,
        test_uri=VALID_TEST_URI,
        app_db_name="pakfind_dev",
        test_db_name="pakfind_test",
    )


# ---------------------------------------------------------------------------
# Runtime Identity & Privilege Verification Tests (Using Mocked Connection)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_live_guard_rejects_superuser_privilege():
    """Verify that if live connection possesses SUPERUSER privileges, execution is rejected immediately."""
    mock_conn = MagicMock()
    mock_conn.execute = AsyncMock(return_value=DummyResult({
        "db_name": "pakfind_test",
        "user_name": "pakfind_test_user",
        "port": "5432",
        "is_superuser": True,  # SUPERUSER DETECTED
    }))

    with pytest.raises(DatabaseSafetyError, match="has PostgreSQL SUPERUSER privileges"):
        await verify_test_database_safety(
            conn=mock_conn,
            app_uri=VALID_APP_URI,
            test_uri=VALID_TEST_URI,
            app_db_name="pakfind_dev",
            test_db_name="pakfind_test",
        )


@pytest.mark.asyncio
async def test_live_guard_rejects_postgres_superuser_role():
    """Verify that connecting as 'postgres' user is rejected at runtime even if target db is _test."""
    mock_conn = MagicMock()
    mock_conn.execute = AsyncMock(return_value=DummyResult({
        "db_name": "pakfind_test",
        "user_name": "postgres",
        "port": "5432",
        "is_superuser": False,
    }))

    with pytest.raises(DatabaseSafetyError, match="prohibited/superuser role|superuser or prohibited role"):
        await verify_test_database_safety(
            conn=mock_conn,
            app_uri=VALID_APP_URI,
            test_uri="postgresql+asyncpg://pakfind_test_user:testpass@localhost:5432/pakfind_test",
            app_db_name="pakfind_dev",
        )


@pytest.mark.asyncio
async def test_live_guard_rejects_unauthorized_runtime_user():
    """Verify that an unauthorized database user at runtime is rejected."""
    mock_conn = MagicMock()
    mock_conn.execute = AsyncMock(return_value=DummyResult({
        "db_name": "pakfind_test",
        "user_name": "unauthorized_worker",
        "port": "5432",
        "is_superuser": False,
    }))

    with pytest.raises(DatabaseSafetyError, match="not an authorized test-only role"):
        await verify_test_database_safety(
            conn=mock_conn,
            app_uri=VALID_APP_URI,
            test_uri=VALID_TEST_URI,
            app_db_name="pakfind_dev",
        )


@pytest.mark.asyncio
async def test_live_guard_rejects_development_database():
    """Verify that if live connection returns pakfind_dev, execution halts immediately."""
    mock_conn = MagicMock()
    mock_conn.execute = AsyncMock(return_value=DummyResult({
        "db_name": "pakfind_dev",
        "user_name": "pakfind_test_user",
        "port": "5432",
        "is_superuser": False,
    }))

    with pytest.raises(DatabaseSafetyError, match="protected 'pakfind_dev'|application database"):
        await verify_test_database_safety(
            conn=mock_conn,
            app_uri=VALID_APP_URI,
            test_uri="postgresql+asyncpg://pakfind_test_user:testpass@localhost:5432/pakfind_custom_test",
            app_db_name="pakfind_dev",
            test_db_name="pakfind_custom_test",
        )


@pytest.mark.asyncio
async def test_live_guard_rejects_production_database():
    """Verify that if live connection returns pakfind_prod, execution halts immediately."""
    mock_conn = MagicMock()
    mock_conn.execute = AsyncMock(return_value=DummyResult({
        "db_name": "pakfind_prod",
        "user_name": "pakfind_test_user",
        "port": "5432",
        "is_superuser": False,
    }))

    with pytest.raises(DatabaseSafetyError, match="protected 'pakfind_prod'"):
        await verify_test_database_safety(
            conn=mock_conn,
            app_uri=VALID_APP_URI,
            test_uri="postgresql+asyncpg://pakfind_test_user:testpass@localhost:5432/pakfind_isolated_test",
            app_db_name="pakfind_dev",
        )


@pytest.mark.asyncio
async def test_live_guard_rejects_routing_mismatch():
    """Verify that if live connection connected to a different DB than requested, execution halts."""
    mock_conn = MagicMock()
    mock_conn.execute = AsyncMock(return_value=DummyResult({
        "db_name": "other_test",
        "user_name": "pakfind_test_user",
        "port": "5432",
        "is_superuser": False,
    }))

    with pytest.raises(DatabaseSafetyError, match="Connection routing mismatch"):
        await verify_test_database_safety(
            conn=mock_conn,
            app_uri=VALID_APP_URI,
            test_uri=VALID_TEST_URI,
            app_db_name="pakfind_dev",
        )


@pytest.mark.asyncio
async def test_live_guard_fails_closed_on_connection_error():
    """Verify that if the identity query fails or connection is unreachable, it fails closed."""
    mock_conn = MagicMock()
    mock_conn.execute = AsyncMock(side_effect=OperationalError("Connection lost", None, None))

    with pytest.raises(DatabaseSafetyError, match="Failed to query runtime database identity"):
        await verify_test_database_safety(
            conn=mock_conn,
            app_uri=VALID_APP_URI,
            test_uri=VALID_TEST_URI,
            app_db_name="pakfind_dev",
        )


@pytest.mark.asyncio
async def test_live_guard_accepts_verified_test_database_and_role():
    """Verify that when live identity matches approved disposable test target and dedicated test role, it succeeds."""
    mock_conn = MagicMock()
    mock_conn.execute = AsyncMock(return_value=DummyResult({
        "db_name": "pakfind_test",
        "user_name": "pakfind_test_user",
        "port": "5432",
        "is_superuser": False,  # NON-SUPERUSER
    }))

    verified = await verify_test_database_safety(
        conn=mock_conn,
        app_uri=VALID_APP_URI,
        test_uri=VALID_TEST_URI,
        app_db_name="pakfind_dev",
        test_db_name="pakfind_test",
    )

    assert verified["db_name"] == "pakfind_test"
    assert verified["user_name"] == "pakfind_test_user"
    assert verified["port"] == "5432"
