"""Database safety guard for integration testing.

Prevents destructive database operations (drop_all, create_all, TRUNCATE) from
executing against development, staging, production, or unapproved databases,
and strictly enforces that only dedicated, non-superuser test roles can connect.
"""

from __future__ import annotations

import logging
from typing import Optional, Set

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncConnection

logger = logging.getLogger("pakfind.test_safety")

# Protected database names that must NEVER undergo drop_all or truncate
PROTECTED_DATABASE_NAMES: frozenset[str] = frozenset({
    "pakfind",
    "pakfind_dev",
    "pakfind_development",
    "pakfind_prod",
    "pakfind_production",
    "pakfind_stage",
    "pakfind_staging",
    "postgres",
    "template1",
})

# Prohibited database user roles (superusers, production roles, administrative accounts)
PROHIBITED_DATABASE_USERS: frozenset[str] = frozenset({
    "postgres",
    "root",
    "admin",
    "administrator",
    "superuser",
    "pakfind_prod",
    "pakfind_production",
    "prod",
    "production",
    "staging",
    "prod_user",
})

# Dedicated test-only database roles approved for destructive integration testing
DEFAULT_APPROVED_TEST_ROLES: frozenset[str] = frozenset({
    "pakfind_test_user",
    "pakfind_test",
    "test_user",
})


class DatabaseSafetyError(RuntimeError):
    """Raised when database safety checks fail before destructive testing."""


def validate_test_connection_config(
    app_uri: str,
    test_uri: str,
    app_db_name: Optional[str] = None,
    test_db_name: Optional[str] = None,
    allowed_test_users: Optional[Set[str]] = None,
) -> None:
    """Validate static database configuration strings before attempting connection.

    Fails closed if configuration is missing, ambiguous, points test traffic
    to an application or protected database, or uses superuser / unauthorized credentials.
    """
    effective_allowed_users = (
        {u.lower() for u in allowed_test_users}
        if allowed_test_users is not None
        else DEFAULT_APPROVED_TEST_ROLES
    )

    if not test_uri or not test_uri.strip():
        raise DatabaseSafetyError(
            "CRITICAL SAFETY VIOLATION: Test database URI is empty or not configured. "
            "Destructive testing is forbidden."
        )

    try:
        test_url = make_url(test_uri.strip())
    except Exception as exc:
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Test database URI could not be parsed: {exc}"
        ) from exc

    test_target_db = (test_url.database or "").strip().lower()
    if not test_target_db:
        raise DatabaseSafetyError(
            "CRITICAL SAFETY VIOLATION: Test database URI does not specify a target database name."
        )

    # 1. Reject protected / production database names in test target
    if test_target_db in PROTECTED_DATABASE_NAMES:
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Test database target '{test_target_db}' is a protected "
            "database. Destructive operations are strictly prohibited."
        )

    # 2. Check for identity collision between application URI and test URI
    if app_uri and app_uri.strip():
        try:
            app_url = make_url(app_uri.strip())
            app_target_db = (app_url.database or "").strip().lower()
            if app_target_db and test_target_db == app_target_db:
                # Compare hosts and ports if both are specified
                same_host = (app_url.host or "localhost").lower() == (test_url.host or "localhost").lower()
                same_port = (app_url.port or 5432) == (test_url.port or 5432)
                if same_host and same_port:
                    raise DatabaseSafetyError(
                        f"CRITICAL SAFETY VIOLATION: Test database URI resolves to the exact same "
                        f"database target as application URI: '{test_target_db}' on {test_url.host}:{test_url.port}."
                    )
        except DatabaseSafetyError:
            raise
        except Exception as exc:
            raise DatabaseSafetyError(
                f"CRITICAL SAFETY VIOLATION: Application database URI could not be validated: {exc}"
            ) from exc

    # 3. Reject if test target matches known application database name
    if app_db_name and test_target_db == app_db_name.strip().lower():
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Test database target '{test_target_db}' matches "
            f"the configured application database (POSTGRES_DB='{app_db_name}'). Aborting."
        )

    # 4. Enforce test naming convention (must end with _test or equal pakfind_test)
    if not (test_target_db.endswith("_test") or test_target_db == "pakfind_test"):
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Test database target '{test_target_db}' does not follow "
            "test naming conventions (must end with '_test' or equal 'pakfind_test')."
        )

    # 5. Check test username against superuser and prohibited roles
    test_user = (test_url.username or "").strip().lower()
    if not test_user:
        raise DatabaseSafetyError(
            "CRITICAL SAFETY VIOLATION: Test database URI does not specify a username. "
            "Dedicated test role required."
        )

    if test_user in PROHIBITED_DATABASE_USERS or any(p in test_user for p in ("prod", "production", "staging", "super")):
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Test database user '{test_user}' is a superuser or prohibited role. "
            "Destructive operations with superuser accounts are strictly forbidden."
        )

    # 6. Require an approved dedicated test role
    if test_user not in effective_allowed_users:
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Test database user '{test_user}' is not an authorized test-only role. "
            f"Approved roles: {sorted(effective_allowed_users)}."
        )


async def verify_test_database_safety(
    conn: AsyncConnection,
    app_uri: str,
    test_uri: str,
    app_db_name: Optional[str] = None,
    test_db_name: Optional[str] = None,
    allowed_test_users: Optional[Set[str]] = None,
) -> dict[str, str]:
    """Execute live safety verification queries using the SAME connection that would run drop_all/TRUNCATE.

    Queries runtime identity and privileges:
        SELECT
            current_database() AS db_name,
            current_user AS user_name,
            current_setting('port', true) AS port,
            (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) AS is_superuser;

    Returns:
        dict with verified runtime connection identity: db_name, user_name, port.

    Raises:
        DatabaseSafetyError if any safety requirement is violated.
    """
    effective_allowed_users = (
        {u.lower() for u in allowed_test_users}
        if allowed_test_users is not None
        else DEFAULT_APPROVED_TEST_ROLES
    )

    # Step 1: Pre-validate connection configuration
    validate_test_connection_config(
        app_uri=app_uri,
        test_uri=test_uri,
        app_db_name=app_db_name,
        test_db_name=test_db_name,
        allowed_test_users=allowed_test_users,
    )

    # Step 2: Query runtime identity and superuser privilege directly on this active connection
    try:
        result = await conn.execute(
            text(
                "SELECT "
                "current_database() AS db_name, "
                "current_user AS user_name, "
                "current_setting('port', true) AS port, "
                "(SELECT rolsuper FROM pg_roles WHERE rolname = current_user) AS is_superuser;"
            )
        )
        row = result.mappings().one_or_none()
    except Exception as exc:
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Failed to query runtime database identity and privileges: {exc}. "
            "Destructive operations aborted (fail-closed)."
        ) from exc

    if not row:
        raise DatabaseSafetyError(
            "CRITICAL SAFETY VIOLATION: Database identity query returned no rows. Fail-closed."
        )

    live_db = (row.get("db_name") or "").strip()
    live_user = (row.get("user_name") or "").strip()
    live_port = str(row.get("port") or "").strip()
    is_superuser = bool(row.get("is_superuser"))

    live_db_lower = live_db.lower()
    live_user_lower = live_user.lower()

    if not live_db:
        raise DatabaseSafetyError("CRITICAL SAFETY VIOLATION: current_database() returned an empty string.")

    # Step 3: Runtime superuser privilege rejection
    if is_superuser:
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Connected database user '{live_user}' has PostgreSQL SUPERUSER privileges. "
            "Destructive integration testing under a superuser account is strictly forbidden to protect the server."
        )

    # Step 4: Runtime username blacklist check (reject 'postgres', 'root', etc.)
    if live_user_lower in PROHIBITED_DATABASE_USERS or any(p in live_user_lower for p in ("prod", "production", "staging")):
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Live connected database user '{live_user}' is a prohibited/superuser role."
        )

    # Step 5: Runtime approved test role requirement
    if live_user_lower not in effective_allowed_users:
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Live connected database user '{live_user}' is not an authorized test-only role. "
            f"Approved test roles: {sorted(effective_allowed_users)}."
        )

    # Step 6: Runtime database blacklist check
    if live_db_lower in PROTECTED_DATABASE_NAMES:
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Live connected database is protected '{live_db}'. "
            "Destructive testing rejected immediately."
        )

    # Step 7: Compare live connected database against configured application database
    if app_db_name and live_db_lower == app_db_name.strip().lower():
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Live connected database '{live_db}' is the application database "
            f"(POSTGRES_DB='{app_db_name}'). Aborting to prevent data loss."
        )

    # Step 8: Verify live connected database matches expected test target from URI
    expected_url = make_url(test_uri.strip())
    expected_db = (expected_url.database or "").strip().lower()
    if live_db_lower != expected_db:
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Live connected database '{live_db}' does not match "
            f"expected test URI database '{expected_db}'. Connection routing mismatch."
        )

    # Step 9: Verify live naming convention
    if not (live_db_lower.endswith("_test") or live_db_lower == "pakfind_test"):
        raise DatabaseSafetyError(
            f"CRITICAL SAFETY VIOLATION: Live connected database '{live_db}' violates test naming convention "
            "(must end with '_test' or equal 'pakfind_test')."
        )

    logger.info(
        "Database safety verified: live_db='%s', live_user='%s' (non-superuser), port='%s'",
        live_db,
        live_user,
        live_port,
    )

    return {
        "db_name": live_db,
        "user_name": live_user,
        "port": live_port,
    }
