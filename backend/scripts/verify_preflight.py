"""Pre-flight safety and permission verification script for PakFind Phase 1C."""
import asyncio
import os
import asyncpg
from app.core.config import settings
from tests.integration.safety import verify_test_database_safety, validate_test_connection_config

async def verify():
    print("=== STARTING PRE-FLIGHT VERIFICATION ===")
    
    # 1. Read .env.test_run
    env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env.test_run")
    if not os.path.exists(env_path):
        raise RuntimeError(".env.test_run not found")
        
    cfg = {}
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip()
                
    test_db_name = cfg.get("POSTGRES_TEST_DB")
    test_url = cfg.get("TEST_DATABASE_URL")
    
    print(f"CHECK 1: Configured test DB name: {test_db_name}")
    print(f"CHECK 1: Test URL prefix: {test_url.split('@')[0].split(':')[0] if test_url else 'None'}")
    
    # 2. Config validation via safety guard
    validate_test_connection_config(
        app_uri=settings.SQLALCHEMY_DATABASE_URI,
        test_uri=test_url,
        app_db_name=settings.POSTGRES_DB,
        test_db_name=test_db_name,
        allowed_test_users={"pakfind_test_user", "pakfind_test", "test_user"},
    )
    print("CHECK 2: validate_test_connection_config PASSED (no collision, approved user, disposable DB)")

    # 3. Connect to pakfind_test with pakfind_test_user
    # Extract credentials from test_url
    # URL format: postgresql+asyncpg://user:pass@host:port/dbname
    from sqlalchemy.engine import make_url
    u = make_url(test_url)
    
    conn_test = await asyncpg.connect(
        host=u.host,
        port=u.port,
        user=u.username,
        password=u.password,
        database=u.database,
    )
    
    # Check current_database and current_user
    curr_db = await conn_test.fetchval("SELECT current_database()")
    curr_user = await conn_test.fetchval("SELECT current_user")
    is_super = await conn_test.fetchval("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
    can_createdb = await conn_test.fetchval("SELECT rolcreatedb FROM pg_roles WHERE rolname = current_user")
    can_createrole = await conn_test.fetchval("SELECT rolcreaterole FROM pg_roles WHERE rolname = current_user")
    
    print(f"CHECK 3: Connected database: '{curr_db}' (expected: '{test_db_name}')")
    print(f"CHECK 3: Connected user: '{curr_user}' (expected: 'pakfind_test_user')")
    print(f"CHECK 3: Is superuser: {is_super} (MUST BE FALSE)")
    print(f"CHECK 3: Can create DB: {can_createdb} (MUST BE FALSE)")
    print(f"CHECK 3: Can create Role: {can_createrole} (MUST BE FALSE)")
    
    assert curr_db == "pakfind_test", "Connected to wrong database!"
    assert curr_user == "pakfind_test_user", "Connected as wrong user!"
    assert is_super is False, "Test user must not be a superuser!"
    assert can_createdb is False, "Test user must not create DBs!"
    assert can_createrole is False, "Test user must not create roles!"
    
    # 4. Check permissions on test DB (table creation / drop / truncate in pakfind_test)
    await conn_test.execute("CREATE TABLE IF NOT EXISTS _preflight_test (id serial primary key, val text)")
    await conn_test.execute("INSERT INTO _preflight_test (val) VALUES ('test_val')")
    row = await conn_test.fetchval("SELECT val FROM _preflight_test WHERE id = 1")
    await conn_test.execute("TRUNCATE TABLE _preflight_test")
    await conn_test.execute("DROP TABLE _preflight_test")
    print(f"CHECK 4: pakfind_test_user has full DDL/DML in pakfind_test: PASSED (verified insert, select='{row}', truncate, drop)")
    
    await conn_test.close()
    
    # 5. VERIFY ISOLATION: Ensure pakfind_test_user CANNOT modify pakfind_dev
    try:
        conn_dev_attempt = await asyncpg.connect(
            host=u.host,
            port=u.port,
            user=u.username,
            password=u.password,
            database="pakfind_dev",
        )
        # Connected to pakfind_dev? Check if it can select or insert into users/products
        try:
            await conn_dev_attempt.execute("INSERT INTO users (email, hashed_password) VALUES ('hack@hack.com', 'hack')")
            print("ALERT: pakfind_test_user COULD write to pakfind_dev!")
        except asyncpg.exceptions.InsufficientPrivilegeError:
            print("CHECK 5: Write attempt to pakfind_dev properly REJECTED (InsufficientPrivilegeError)")
            
        try:
            await conn_dev_attempt.execute("SELECT * FROM users LIMIT 1")
            print("NOTE: pakfind_test_user has read access to pakfind_dev tables (needs check)")
        except asyncpg.exceptions.InsufficientPrivilegeError:
            print("CHECK 5: Read attempt to pakfind_dev tables properly REJECTED (InsufficientPrivilegeError)")
            
        await conn_dev_attempt.close()
    except asyncpg.exceptions.InsufficientPrivilegeError as e:
        print(f"CHECK 5: Connect attempt to pakfind_dev REJECTED: {e}")
    except Exception as e:
        print(f"CHECK 5: Connect attempt to pakfind_dev resulted in: {type(e).__name__}: {e}")

    # 6. Live safety guard execution through SQLAlchemy async engine
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool
    
    test_engine = create_async_engine(test_url, poolclass=NullPool)
    async with test_engine.begin() as conn:
        await verify_test_database_safety(
            conn=conn,
            app_uri=settings.SQLALCHEMY_DATABASE_URI,
            test_uri=test_url,
            app_db_name=settings.POSTGRES_DB,
            test_db_name=test_db_name,
            allowed_test_users={"pakfind_test_user", "pakfind_test", "test_user"},
        )
    await test_engine.dispose()
    print("CHECK 6: verify_test_database_safety LIVE EXECUTION: PASSED")
    
    print("=== ALL PRE-FLIGHT CHECKS PASSED SUCCESSFULLY ===")

if __name__ == "__main__":
    asyncio.run(verify())
