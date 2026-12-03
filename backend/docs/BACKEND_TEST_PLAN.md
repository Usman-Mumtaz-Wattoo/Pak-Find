# PakFind Backend Test Plan

## 1. Unit Tests (No DB Mutations)
Run all unit tests (excluding PostgreSQL integration suite):
```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests/ --ignore=tests/integration -q
```
Covers:
- Auth, RBAC, security utilities, database safety guards
- Search query parser, availability classification, Assistant A, unified search & delivery
- Bargaining, cart, orders, payments, settlements, disputes, notifications, reviews, sellers
- New features (`tests/test_new_backend_features.py`): URL search SSRF protection & metadata extraction, image search MIME/magic-byte validation & honest BLOCKED status, payment/courier adapter interfaces

## 2. Isolated PostgreSQL Integration Tests (`pakfind_test` ONLY)
Integration tests in `tests/integration/` enforce `pakfind_test` identity and a non-superuser role (`pakfind_test_user`) via `tests/integration/safety.py`, refusing to run against `pakfind_dev` or `postgres`:
```powershell
cd backend
$env:TEST_DATABASE_URL="postgresql+asyncpg://pakfind_test_user:<password>@localhost:5432/pakfind_test"
$env:STRICT_DB="1"
.venv\Scripts\python.exe -m pytest tests/integration -q
```

## 3. Alembic Migration Verification (`pakfind_test` ONLY)
Verify `current_database() == 'pakfind_test'` before running:
```powershell
alembic upgrade head
```
Migration chain: `... -> a2b3c4d5e6f7 -> b3c4d5e6f7a8 -> c4d5e6f7a8b9`.
Note: Migration `b3c4d5e6f7a8` (and `c4d5e6f7a8b9`) have not been applied to `pakfind_dev` per owner hold; `Product` and `ProductEnquiry` mark postponed columns `deferred=True` so `pakfind_dev` queries continue working without schema errors.
