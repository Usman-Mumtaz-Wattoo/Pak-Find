"""Prepare pakfind_test with seed-demo data and create an admin user for E2E tests."""
import asyncio
import os

# Ensure environment targets pakfind_test
env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env.test_run")
cfg = {}
with open(env_path) as f:
    for line in f:
        line = line.strip()
        if line and "=" in line:
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip()

if not cfg.get("TEST_DATABASE_URL") or "pakfind_test" not in cfg["TEST_DATABASE_URL"] or "pakfind_dev" in cfg["TEST_DATABASE_URL"]:
    raise RuntimeError("Refused: TEST_DATABASE_URL must target pakfind_test, never pakfind_dev.")

os.environ["DATABASE_URL"] = cfg["TEST_DATABASE_URL"]
os.environ["POSTGRES_DB"] = "pakfind_test"
os.environ["EMAIL_BACKEND"] = "console"
os.environ["SMS_BACKEND"] = "console"

from app.core.database import get_session_factory
from app.db import seed
from app.models.base import Base
from sqlalchemy import text

async def main():
    print("Pre-flight: verifying connection to pakfind_test...")
    maker = get_session_factory()
    async with maker() as db:
        curr_db = (await db.execute(text("SELECT current_database()"))).scalar()
        curr_user = (await db.execute(text("SELECT current_user"))).scalar()
        is_super = (await db.execute(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user"))).scalar()
        if curr_db != "pakfind_test" or curr_user != "pakfind_test_user" or is_super:
            raise RuntimeError(f"Refused: connected to db={curr_db}, user={curr_user}, superuser={is_super}")
        print(f"Connected to database='{curr_db}' as user='{curr_user}' successfully.")

        # Reset pakfind_test tables cleanly before E2E seeding
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        await db.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        await db.commit()
        
        # Seed catalog
        print("Seeding catalog (roles, categories, brands)...")
        await seed.seed_roles(db)
        await seed.seed_categories(db)
        await seed.seed_brands(db)
        
        # Seed demo storefront and products
        print("Seeding demo products...")
        from app.db.demo_seed import seed_demo
        await seed_demo(db)
        
        # Create E2E Admin user
        admin_email = "admin@pakfind.pk"
        admin_pass = "AdminPass123!"
        from app.cli import grant_admin
        user, created = await grant_admin(db, admin_email, "E2E Admin", admin_pass)
        user.is_email_verified = True
        user.is_phone_verified = True
        await db.commit()
        print(f"Admin {'created' if created else 'updated'}: {user.email}")

if __name__ == "__main__":
    asyncio.run(main())
