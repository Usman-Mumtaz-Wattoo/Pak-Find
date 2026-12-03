"""Provision dedicated test database and test role for PakFind Phase 1C integration tests."""
import asyncio
import os
import secrets
import string
import asyncpg
from app.core.config import settings

async def setup():
    admin_conn = await asyncpg.connect(
        host=settings.POSTGRES_SERVER,
        port=settings.POSTGRES_PORT,
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
        database="postgres",
    )

    alphabet = string.ascii_letters + string.digits
    test_password = "".join(secrets.choice(alphabet) for _ in range(32))

    role_exists = await admin_conn.fetchval(
        "SELECT 1 FROM pg_roles WHERE rolname = 'pakfind_test_user'"
    )
    if not role_exists:
        await admin_conn.execute(
            f"CREATE ROLE pakfind_test_user WITH LOGIN PASSWORD '{test_password}' "
            "NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT"
        )
        print("ROLE_STATUS: created pakfind_test_user (NOSUPERUSER, NOCREATEDB, NOCREATEROLE)")
    else:
        await admin_conn.execute(
            f"ALTER ROLE pakfind_test_user WITH PASSWORD '{test_password}' "
            "NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT"
        )
        print("ROLE_STATUS: updated pakfind_test_user password (NOSUPERUSER, NOCREATEDB, NOCREATEROLE)")

    # Set owner of pakfind_test to pakfind_test_user
    await admin_conn.execute("ALTER DATABASE pakfind_test OWNER TO pakfind_test_user")
    await admin_conn.execute("GRANT ALL PRIVILEGES ON DATABASE pakfind_test TO pakfind_test_user")
    print("DB_STATUS: pakfind_test owner is pakfind_test_user")

    await admin_conn.close()

    # Connect to pakfind_test as admin to grant schema permissions and transfer table ownership
    test_admin_conn = await asyncpg.connect(
        host=settings.POSTGRES_SERVER,
        port=settings.POSTGRES_PORT,
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
        database="pakfind_test",
    )
    await test_admin_conn.execute("GRANT ALL ON SCHEMA public TO pakfind_test_user")
    await test_admin_conn.execute("ALTER SCHEMA public OWNER TO pakfind_test_user")

    tables = await test_admin_conn.fetch(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
    )
    for t in tables:
        tname = t["table_name"]
        await test_admin_conn.execute(f'ALTER TABLE public."{tname}" OWNER TO pakfind_test_user')

    sequences = await test_admin_conn.fetch(
        "SELECT sequence_name FROM information_schema.sequences WHERE sequence_schema = 'public'"
    )
    for s in sequences:
        sname = s["sequence_name"]
        await test_admin_conn.execute(f'ALTER SEQUENCE public."{sname}" OWNER TO pakfind_test_user')

    await test_admin_conn.execute("GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO pakfind_test_user")
    await test_admin_conn.execute("GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO pakfind_test_user")
    await test_admin_conn.close()

    # Write git-ignored .env.test_run
    host = settings.POSTGRES_SERVER
    port = settings.POSTGRES_PORT
    test_url = f"postgresql+asyncpg://pakfind_test_user:{test_password}@{host}:{port}/pakfind_test"
    test_sync_url = f"postgresql://pakfind_test_user:{test_password}@{host}:{port}/pakfind_test"

    env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env.test_run")
    with open(env_path, "w") as f:
        f.write("POSTGRES_TEST_DB=pakfind_test\n")
        f.write(f"TEST_DATABASE_URL={test_url}\n")
        f.write(f"TEST_SYNC_DATABASE_URL={test_sync_url}\n")

    print(f"CONFIG_STATUS: written to {env_path} (git-ignored)")

if __name__ == "__main__":
    asyncio.run(setup())
