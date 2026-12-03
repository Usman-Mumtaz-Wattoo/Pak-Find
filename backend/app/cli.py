"""Operator command line (audit M-11): bootstrap roles and the first admin account.

Usage (from backend/, with the database configured in the environment/.env):

    python -m app.cli seed-roles
    python -m app.cli seed-catalog           # default roles, categories and brands (idempotent)
    python -m app.cli create-admin --email owner@example.pk --full-name "Owner Name"
    python -m app.cli send-emails            # deliver/retry queued e-mails (run from cron)
    python -m app.cli prune                  # delete expired tokens and old rate-limit rows
    python -m app.cli send-test-email --to you@example.com   # check SMTP settings with a real e-mail

The password is read from the PAKFIND_ADMIN_PASSWORD environment variable or
prompted for (never passed on the command line, where it would land in shell
history). An existing account is only granted the admin role; its password is
not changed. Every grant is written to the audit log.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys
from typing import Optional

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db.seed import seed_roles
from app.models.user import Role, User, UserRole
from app.schemas.auth import UserRegisterRequest
from app.services import audit_service


async def grant_admin(
    db: AsyncSession, email: str, full_name: str, password: Optional[str], *, operator_verified: bool = False
) -> tuple[User, bool]:
    """Create the account if needed and grant the admin role. Returns (user, created)."""
    await seed_roles(db)
    admin_role = await db.scalar(select(Role).where(Role.name == "admin"))
    user = await db.scalar(select(User).where(User.email == email.strip().lower()))
    created = False
    if user is None:
        if not password:
            raise ValueError("A password is required to create a new account.")
        # Same validation as public registration (length, complexity, bcrypt limit).
        UserRegisterRequest(email=email, password=password, full_name=full_name)
        user = User(email=email, full_name=full_name, hashed_password=hash_password(password))
        db.add(user)
        await db.flush()
        created = True
    if operator_verified and not user.is_email_verified:
        # Explicit opt-in (--verified): the operator vouches for the address, e.g. before SMTP works.
        user.is_email_verified = True
    has_role = await db.scalar(
        select(UserRole).where(UserRole.user_id == user.id, UserRole.role_id == admin_role.id)
    )
    if has_role is None:
        db.add(UserRole(user_id=user.id, role_id=admin_role.id))
    audit_service.record(
        db, actor=None, role="system", action="user.admin_granted_cli", entity_type="user", entity_id=user.id,
        details={"created": created, "already_admin": has_role is not None, "operator_verified": operator_verified},
    )
    await db.commit()
    return user, created


async def _main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("seed-roles", help="Create the default roles if missing")
    sub.add_parser("seed-demo", help="Development only: a clearly labelled sample storefront with products")
    sub.add_parser("seed-catalog", help="Create default roles, categories and brands if missing")
    se = sub.add_parser("send-emails", help="Deliver queued e-mails that are due (retries included)")
    se.add_argument("--limit", type=int, default=100)
    sub.add_parser(
        "reindex-image-vectors",
        help="Rebuild image-search colour vectors from sellers' uploaded product photos (safe to repeat)",
    )
    sub.add_parser("prune", help="Delete expired revocations/refresh tokens and old rate-limit counters")
    te = sub.add_parser("send-test-email", help="Send one test e-mail through the configured EMAIL_BACKEND")
    te.add_argument("--to", required=True)
    ca = sub.add_parser("create-admin", help="Create (or promote) an admin account")
    ca.add_argument("--email", required=True)
    ca.add_argument("--full-name", default="PakFind Admin")
    ca.add_argument(
        "--verified",
        action="store_true",
        help="Mark the e-mail address as confirmed by the operator running this command "
        "(default: the admin verifies with an e-mail code like everyone else)",
    )
    args = parser.parse_args(argv)

    from app.core.database import AsyncSessionLocal

    if args.command == "send-emails":
        from app.services import email_service

        counts = await email_service.deliver_pending(AsyncSessionLocal, limit=args.limit)
        print(f"E-mail delivery: {counts or 'nothing due'}")
        return 0

    if args.command == "send-test-email":
        from app.core.config import settings
        from app.models.email import EmailOutbox
        from app.services import email_service

        text = (
            "This is a test message from your PakFind server.\n\n"
            "If you can read it, outgoing e-mail works: verification and password reset codes will be delivered.\n"
        )
        entry = EmailOutbox(to_address=args.to, subject="PakFind test e-mail", body_text=text, purpose="test")
        print(f"EMAIL_BACKEND={settings.EMAIL_BACKEND} SMTP_HOST={settings.SMTP_HOST or '-'} "
              f"SMTP_PORT={settings.SMTP_PORT} SMTP_SECURITY={settings.SMTP_SECURITY} SMTP_SENDER={settings.SMTP_SENDER or '-'}")
        try:
            status = email_service._deliver_one(entry)
        except Exception as exc:  # show the provider's answer; never the password
            print(f"FAILED: {type(exc).__name__}: {exc}")
            if settings.EMAIL_BACKEND == "smtp" and settings.SMTP_HOST:
                print("\nStep-by-step check (nothing is sent):")
                for step, ok, detail in email_service.smtp_diagnose():
                    print(f"  [{'OK' if ok else 'FAILED'}] {step}: {detail}")
            return 1
        if status == "sent":
            print(f"Accepted by the SMTP server for {args.to}. Check the inbox (and spam folder) to confirm delivery.")
        else:
            print(f"Not sent (status '{status}'). Set EMAIL_BACKEND=smtp and the SMTP_* values in backend/.env.")
        return 0 if status == "sent" else 1

    if args.command == "reindex-image-vectors":
        from app.models.product import Product
        from app.services import image_search_service

        async with AsyncSessionLocal() as db:
            ids = (await db.execute(select(Product.id))).scalars().all()
            indexed = 0
            for product_id in ids:
                indexed += int(await image_search_service.reindex_product_from_own_media(db, product_id))
        print(f"Indexed {indexed} of {len(ids)} products (only PakFind-hosted seller photos are read).")
        return 0

    if args.command == "prune":
        from app.services import rate_limit_service, session_service

        async with AsyncSessionLocal() as db:
            removed = await session_service.prune_expired(db) + await rate_limit_service.prune(db)
            await db.commit()
        print(f"Removed {removed} expired rows.")
        return 0

    async with AsyncSessionLocal() as db:
        if args.command == "seed-catalog":
            from app.db.seed import seed_brands, seed_categories

            await seed_roles(db)
            categories = await seed_categories(db)
            brands = await seed_brands(db)
            await db.commit()
            print(f"Roles, {len(categories)} categories and {len(brands)} brands are present.")
            return 0
        if args.command == "seed-demo":
            from app.db.demo_seed import seed_demo
            from app.db.seed import seed_brands, seed_categories

            await seed_roles(db)
            await seed_categories(db)
            await seed_brands(db)
            await db.commit()
            try:
                store, created = await seed_demo(db)
            except RuntimeError as exc:
                print(f"Refused: {exc}", file=sys.stderr)
                return 1
            print(f"Sample storefront '{store.business_name}' ready; {created} sample products added.")
            return 0
        if args.command == "seed-roles":
            await seed_roles(db)
            await db.commit()
            print("Roles are present.")
            return 0
        password = os.environ.get("PAKFIND_ADMIN_PASSWORD")
        exists = await db.scalar(select(User.id).where(User.email == args.email.strip().lower()))
        if exists is None and not password:
            password = getpass.getpass("New admin password: ")
            if password != getpass.getpass("Repeat password: "):
                print("Passwords do not match.", file=sys.stderr)
                return 1
        try:
            user, created = await grant_admin(db, args.email, args.full_name, password, operator_verified=args.verified)
        except (ValueError, ValidationError) as exc:
            print(f"Refused: {exc}", file=sys.stderr)
            return 1
        print(f"{'Created' if created else 'Updated'} admin account {user.email}.")
        return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main(sys.argv[1:])))
