# PakFind

Pakistan-focused product discovery and local shopping platform. This repository contains the **backend** (`backend/`, FastAPI + PostgreSQL) and the **web frontend** (`frontend/`, React + TypeScript). Quick start for both: `SETUP_GUIDE.md`.

| Document | Purpose |
| --- | --- |
| `README.md` (this file) | Setup, running, testing, operations |
| `SETUP_GUIDE.md` | Step-by-step local setup of API and website (Windows and Linux) |
| `PROJECT_PROGRESS.md`, `FRONTEND_PROGRESS.md`, `KNOWN_ISSUES.md` | Overall status, frontend milestones, open issues |
| `BACKEND_AUDIT_REPORT.md` | Latest backend audit (checklist, security, tests, credentials needed) |
| `frontend/README.md` | Frontend structure, checks, design |
| `ARCHITECTURE.md` | Layers, domains, business rules enforced in code, configuration |
| `docs/API_REFERENCE.md`, `docs/openapi.json` | Every endpoint with access level (generated from the code) |
| `docs/FRONTEND_INTEGRATION.md` | Auth flow, cookies/CSRF, errors, pagination, money, statuses |
| `docs/FRONTEND_DESIGN_IDEAS.md` | Collected UI ideas for the future frontend (reference only) |
| `docs/DEPLOYMENT.md` | Production configuration, migrations, backups, scheduled jobs |
| `BACKEND_COMPLETION_REPORT.md` | What is done, test evidence, security review, limitations |
| `BACKEND_REMEDIATION_LOG.md`, `TESTING_REPORT.md`, `DEVELOPMENT_PROGRESS.md` | Batch-by-batch history, evidence and open decisions |

## Requirements

- Python 3.13
- PostgreSQL 16 (14+ should work; 16 is what tests and CI use)

## Local setup

Windows PowerShell (from the repository root):

```powershell
cd backend
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env      # then edit .env: database password, database names
```

Linux/macOS:

```bash
cd backend
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env             # then edit .env
```

Create the two databases named in `.env` (`POSTGRES_DB` for the app, `POSTGRES_TEST_DB` for tests), for example with `createdb -U postgres pakfind_dev` and `createdb -U postgres pakfind_test`.

**Existing database?** Take a backup before upgrading (`pg_dump -U postgres -d <your database name> -f backup.sql`). Several migrations correct existing data (see `BACKEND_REMEDIATION_LOG.md`).

```bash
alembic upgrade head                       # create / upgrade the schema
python -m app.cli seed-catalog             # roles, default categories and brands (safe to repeat)
python -m app.cli create-admin --email you@example.pk --full-name "Your Name"   # prompts for a password
uvicorn app.main:app --reload              # http://localhost:8000, docs at /api/v1/docs (development only)
```

In development, e-mails (verification, password reset) are printed to the server log (`EMAIL_BACKEND=console`).

## Tests

```bash
cd backend
STRICT_DB=1 pytest -q            # PowerShell: $env:STRICT_DB=1; pytest -q
ruff check app tests --select F,E9
alembic check                    # models and migrations must match
```

- `tests/integration/` run real HTTP requests against a real PostgreSQL database (`POSTGRES_TEST_DB`); the schema is built from the models and every table is truncated between tests. `STRICT_DB=1` makes them fail (instead of skip) when PostgreSQL is unreachable.
- `tests/test_*.py` are older unit tests with mocked sessions.
- `scripts/check_migration_*.sh` check data migrations with legacy rows in throw-away databases (bash + psql; run by CI).

CI (`.github/workflows/backend-ci.yml`) runs lint, migrations up/down/up, `alembic check`, the migration data checks, the full test suite and a dependency advisory scan on every push. `.github/workflows/frontend-ci.yml` runs frontend lint, type check, unit tests, build and the browser end-to-end journey against a real API.

## Operations (CLI)

| Command | When |
| --- | --- |
| `python -m app.cli seed-catalog` | Once per environment (idempotent) |
| `python -m app.cli seed-demo` | Development only: labelled sample storefront with 12 products |
| `python -m app.cli create-admin --email ...` | Bootstrap or promote an admin (password from `PAKFIND_ADMIN_PASSWORD` or prompt) |
| `python -m app.cli send-emails` | Every few minutes (retries e-mails that could not be sent immediately) |
| `python -m app.cli prune` | Daily (removes expired token and rate-limit rows) |

## Branches

- `main` — original milestone 1–16 import; not modified by the remediation work.
- `dev/backend-remediation` — all remediation batches; source of truth for development.
