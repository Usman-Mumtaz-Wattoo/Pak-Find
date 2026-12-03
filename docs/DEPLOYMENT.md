# Deployment Guide (backend)

No production deployment has been performed. This guide lists what the code requires; hosting, provider accounts and credentials are owner decisions (see `DEVELOPMENT_PROGRESS.md`, Q11/Q12).

## Required production settings

Startup **refuses** to run outside development (`ENVIRONMENT` not in development/dev/local/test/testing/audit) unless all of these hold:

| Setting | Requirement |
| --- | --- |
| `SECRET_KEY`, `CSRF_SECRET_KEY` | Random, ≥ 32 characters, not the development defaults (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) |
| `COOKIE_SECURE` | `true` (HTTPS only) |
| `CORS_ORIGINS` | Exact origins, never `*` |
| `RATE_LIMIT_ENABLED` | `true` |
| `EMAIL_BACKEND` | `smtp` (with `SMTP_HOST`, `SMTP_SENDER`, `SMTP_SECURITY=starttls` or `ssl`) or `disabled` — never `console` |
| `FRONTEND_BASE_URL` | `https://...` |

Also set: `POSTGRES_*` (or `DATABASE_URL`), `TRUST_PROXY_HEADERS=true` only behind a reverse proxy that sets `X-Forwarded-For`, `COOKIE_DOMAIN` if frontend and API use different subdomains. API docs are off outside development unless `ENABLE_API_DOCS=true`.

## Storage

Private files (seller documents, commission evidence) are written to `backend/storage/` on local disk, outside any web root, and served only through authenticated admin endpoints. The host must provide a **persistent, backed-up disk** for that directory. Hosts with ephemeral disks need S3-compatible storage first (not implemented; owner decision Q11).

## Database migrations

1. Back up: `pg_dump -Fc -d <database> -f pakfind_<date>.dump`.
2. `alembic upgrade head` (from `backend/`). Data-changing migrations are described in `BACKEND_REMEDIATION_LOG.md`; each has a throw-away-database check script in `backend/scripts/`.
3. `alembic current` must show the head; `alembic check` must report no drift.
4. Restore if needed: `pg_restore -c -d <database> pakfind_<date>.dump`. Every migration has a tested downgrade, but downgrades cannot restore information the old schema could not hold (noted per migration).

## Processes and scheduled jobs

| Process | Command |
| --- | --- |
| API | `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers N` behind an HTTPS reverse proxy |
| E-mail retries | `python -m app.cli send-emails` every 5 minutes |
| Clean-up | `python -m app.cli prune` daily |

Health checks: `GET /health` (process up), `GET /health/ready` (database reachable; 503 otherwise).

## Logging

One access-log line per request (`pakfind.access`: request id, method, path, status, duration — no query strings, headers or bodies). Unhandled errors are logged with the request id (`pakfind.errors`); clients receive only `Internal server error` and the request id.

## Before going live (not done)

- Choose hosting and an SMTP provider; configure secrets in the host's secret store (never in git).
- Run the full test suite and CI on the release commit; perform a restore drill from a backup.
- Decide on the open questions in `DEVELOPMENT_PROGRESS.md`.
- Replace `python-jose` (advisory without a fixed release) if approved (Q9).
- Penetration test / independent security review.

## Vercel + Supabase Auth

The repository supports this setup without replacing the FastAPI marketplace API:

1. Create a Supabase project. Use its PostgreSQL connection string as `DATABASE_URL`.
   From `backend/`, run `alembic upgrade head` against that database before deployment.
2. In Supabase Auth, enable email confirmations. Set the Site URL to the deployed frontend
   and allow its `/auth/callback` URL. For local testing, also allow
   `http://localhost:3000/auth/callback`.
3. Set `AUTH_PROVIDER=supabase`, `SUPABASE_URL`, and `SUPABASE_ANON_KEY` on the backend
   Vercel project. The backend uses Supabase Auth to validate a sign-in, then links the
   confirmed identity to a PakFind profile. Existing profile roles are retained when the
   verified e-mail matches. Password hashes are not migrated to Supabase; users must set
   their Supabase password through signup or password recovery.
4. Deploy two Vercel projects from the same repository: the backend project with root
   directory `backend` (FastAPI entry point `app/main.py`), and the frontend project with
   root directory `frontend`. On the frontend project, set `PAKFIND_API_ORIGIN` to the
   backend project's HTTPS origin without a path. The frontend rewrites `/api/*` to a
   shared function that proxies API traffic same-origin so the existing secure session
   cookies continue to work.
5. On the frontend Vercel project, set `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`
   to the same Supabase project values. These are public client settings; never put a
   Supabase service-role key in the frontend.
6. Configure the backend's production security settings from the table above, including
   random `SECRET_KEY` and `CSRF_SECRET_KEY`, `COOKIE_SECURE=true`, and exact
   `FRONTEND_BASE_URL`. Set `EMAIL_BACKEND=disabled` if PakFind's own transactional
   e-mails are not configured, and `SMS_BACKEND=disabled` if SMS is not configured.

Supabase's default Auth email sender is for testing: it only sends to project team
addresses and is currently limited to a small number of messages per hour. This selected
configuration therefore supports team-address testing, not public customer delivery.
Public delivery needs custom SMTP configured in Supabase Auth
([Supabase SMTP setup](https://supabase.com/docs/guides/auth/auth-smtp)).

Vercel Functions have ephemeral filesystems and request-size limits. This API currently
stores seller documents and payment evidence on local disk, and the proxy buffers requests;
those upload flows need migration to Supabase Storage before production use.
