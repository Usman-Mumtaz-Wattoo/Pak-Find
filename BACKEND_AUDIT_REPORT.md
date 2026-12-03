# PakFind Backend Audit Report

Date: 2026-11-11 · Branch `dev/backend-remediation` · Database head `e4a5b6c7d8e9` · `main` untouched (`bce1805`).

This report answers section E of the owner's "Master backend finalization & frontend development" prompt. "Implemented" below means **an automated test exercises the behaviour through HTTP against a real PostgreSQL database**, not that a file or endpoint exists. Earlier history: `BACKEND_COMPLETION_REPORT.md` (Batches 1–8) and `BACKEND_REMEDIATION_LOG.md` (every change with its tests).

**Verdict:** the backend is functionally complete for a Cash-on-Delivery marketplace and is ready for frontend work. It is **not production-ready** until the external accounts in section 10 are configured and the items in `KNOWN_ISSUES.md` (K-1…K-8, K-17) are handled.

## 1. Feature checklist (prompt section B)

| Requirement | Status | Evidence (integration tests) |
| --- | --- | --- |
| Registration, login, logout, authentication | Implemented | `test_batch1_critical`, `test_batch4_security` (cookies, CSRF, refresh rotation, reuse detection, revocation) |
| Secure password hashing and validation | Implemented | bcrypt; 8–128 chars, ≤72 bytes; change-password limited and ends sessions (`test_batch7_*`) |
| E-mail verification and password recovery | Implemented (codes) | `test_batch9_verification` (single-use 6-digit codes, expiry, 5 attempts, cooldown, hourly limit, no account discovery); SMTP delivery tested against a real local SMTP server (`test_batch6_platform`) |
| Phone number verification | Implemented (provider credentials pending) | `test_phone_*`, Twilio client tested against a local Twilio-compatible server |
| Role-based access (buyer, seller, admin) | Implemented | Every protected route has a role dependency; 403/404 tests in each batch |
| Products and variants | Implemented | `test_batch2_integrity`, default variant per product, SKU uniqueness |
| Categories and subcategories | Implemented | Cycle-safe tree; sub-category search (`test_batch5_discovery`); admin view incl. inactive |
| Search, filtering, sorting, comparison | Implemented | Full-text search with relevance; filters for category, brand, seller, price, city/area, stock, bargaining; `GET /products/compare` (2–4 products) |
| Seller registration and verification | Implemented | Onboarding, private documents, admin decision, audit log; only verified sellers public |
| Storefronts and listings | Implemented | `GET /sellers/{slug}`, storefront filter in search |
| Cart and checkout | Implemented | Quantity limits, stock checks, one order per seller |
| Inventory and stock | Implemented | Row-locked reservation, concurrency tests (C-6) |
| Order status transitions | Implemented | Strict state machine; history table |
| Cash on Delivery | Implemented | Payment `pending` → `collected` only with the exact amount after delivery |
| Delivery and pickup | Implemented | Delivery zones (uncovered areas refused), pickup option |
| Delivery OTP | Implemented | Hashed, 24 h, 5 attempts, admin reissue/override with reason |
| Buyer–seller messaging and bargaining | Implemented | Enquiries with replies; bargaining with private minimum, locks, expiry |
| Notifications | Implemented (in-app) | Written in the same transaction as each event |
| Reviews and ratings | Implemented | Delivered orders only; reports and hiding |
| Reports and disputes | Implemented | Product reports, review reports, disputes with messages and resolution |
| Refund records and commission | Implemented (records only) | Full/partial refunds `due → paid` with evidence; 5% COD commission ledger, credits |
| Admin management and audit logs | Implemented | Users, sellers, products (take down/restore), categories, brands, listings, orders, disputes, refunds, commission, audit log, platform summary |
| Validation, pagination, errors, security | Implemented | Bounded inputs (422 not 500), `limit/offset` everywhere, uniform `{detail, error, request_id}` |

## 2. Implemented in this audit (Batch 9, commit `38dc719` + follow-up)

E-mail verification codes, password reset codes, phone verification by SMS, Twilio integration, honest delivery reporting, product comparison, admin summary, admin product moderation, admin views of inactive categories, brands and brand listings, and a labelled development sample-data command. Details: `BACKEND_REMEDIATION_LOG.md` → Batch 9.

## 3. Incomplete

| Item | Why |
| --- | --- |
| Real SMS and e-mail delivery | Needs the owner's provider credentials (code is complete and tested against local servers) |
| Online payments, courier integration, payouts that move money | Owner decisions; not started by instruction |
| Image search, AI search | Not specified / no provider (D-12) |
| SMS delivery-status callbacks | Optional improvement |

## 4. Known limitations

See `KNOWN_ISSUES.md`. The most important: no provider credentials (K-1, K-2), local-disk file storage (K-6), python-jose advisory (K-7), no load/penetration test (K-17).

## 5. Security audit findings

| Area | Finding | Status |
| --- | --- | --- |
| Codes | 6-digit codes from `secrets`, stored only as HMAC-SHA256 keyed with `SECRET_KEY`, compared in constant time, row-locked on check, single use, 10-minute expiry, 5 attempts, 60 s resend cooldown, 5 sends per hour, per-IP limits on sending and checking | OK |
| Account discovery | E-mail code and reset requests answer identically for unknown addresses and swallow cooldowns | OK (registration itself still reveals existing e-mails: K-14) |
| Secrets in logs | SMS bodies never stored; console backends print codes only in development; production refuses `console` e-mail/SMS | OK |
| Passwordless login | Not introduced; a code never creates a session | OK (as instructed) |
| Phone verification scope | Requires a signed-in session, so strangers cannot trigger SMS to someone else's number | OK |
| Dependencies | `pip-audit`: python-jose PYSEC-2026-4298, ecdsa PYSEC-2026-1325 (no fixed versions) | Open (K-7) |
| Earlier findings | All 44 register items handled in Batches 1–8 except H-1/H-2 not referenced by ID (see completion report) | Unchanged |

## 6. Test results (actual runs, 2026-11-11, Python 3.13, PostgreSQL 16)

| Check | Result |
| --- | --- |
| `STRICT_DB=1 pytest -q` | **356 passed**, 0 failed (210 integration incl. 19 Batch 9; 146 older unit tests) |
| `ruff check app tests scripts --select F,E9` | Clean |
| Migration data checks (5 scripts) | All OK |
| `alembic upgrade head` → `downgrade d3f4a5b6c7d8` → `upgrade head`; `alembic check` | OK, no drift |
| Frontend end-to-end journey against this API | 41/41 checks passed (see `FRONTEND_PROGRESS.md`) |

## 7. Database migration status

26 migrations, one linear chain, head `e4a5b6c7d8e9`. Batch 9 adds `verification_codes`, `sms_messages` and `users.is_phone_verified` (default false); it changes no existing rows and has a tested downgrade. The owner's local database has **not** been migrated yet (K-16).

## 8. E-mail / SMS integration status

| Channel | Code | Tested | Live |
| --- | --- | --- | --- |
| E-mail (SMTP, any provider) | Outbox, retries with back-off, body wiped after sending | Real local SMTP server (aiosmtpd) | Needs SMTP credentials |
| SMS (Twilio REST API) | Sends synchronously, logs masked number and provider message id, cancels the code if refused | Local server answering like Twilio (request format, auth, 201/400 handling) | Needs Twilio credentials |

API responses state exactly what happened: `queued` (e-mail stored for SMTP), `accepted` (SMS taken by Twilio), `logged` (development), `not_sent`.

## 9. API documentation

`docs/API_REFERENCE.md` (every endpoint with access level) and `docs/openapi.json`; frontend contract in `docs/FRONTEND_INTEGRATION.md`.

## 10. External credentials and setup still required

| Needed | Settings | Notes |
| --- | --- | --- |
| SMTP account and verified sender domain | `EMAIL_BACKEND=smtp`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_SENDER`, `SMTP_SECURITY` | SPF/DKIM records on the sender domain |
| Twilio account | `SMS_BACKEND=twilio`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` or `TWILIO_MESSAGING_SERVICE_SID` | Pakistani destinations may need sender registration with Twilio |
| Production secrets | `SECRET_KEY`, `CSRF_SECRET_KEY` (≥32 random chars), `COOKIE_SECURE=true`, `CORS_ORIGINS`, `FRONTEND_BASE_URL=https://…` | Startup refuses unsafe values |
| Hosting with persistent disk (or S3-compatible storage) | — | Q11 |
| Local: PostgreSQL password in `backend/.env` | `POSTGRES_PASSWORD` | Then back up and migrate (`SETUP_GUIDE.md`) |
