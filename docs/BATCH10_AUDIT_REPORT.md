# Batch 10 — Backend audit, authentication completion and homepage refinement (2026-11-12)

Owner prompt: "Final backend audit, authentication completion & homepage refinement". All work is on `dev/backend-remediation`; `main` is untouched. Everything below was run in the cloud workspace against a real PostgreSQL 16 database. Nothing here was run on the owner's computer.

## 1. How the audit was done

- The whole backend test suite was run **before** any change, against a real database (`STRICT_DB=1`, so no test could skip): **356 passed**. Earlier runs in this workspace had silently skipped the 203 database tests while PostgreSQL was stopped; `STRICT_DB=1` turns that into a failure and is now used in every run.
- The authentication code (`auth_service`, `endpoints/auth.py`, `verification_service`, `email_service`, `config.py`) was read line by line and each claim in the prompt was checked by calling the real endpoints.
- Migrations: `alembic upgrade head` → `downgrade -1` → `upgrade head` on an empty database, then `alembic check` ("No new upgrade operations detected": models and migrations agree).
- Dependencies: `pip-audit` on `requirements.txt` and `requirements-dev.txt`, `npm audit` on the frontend.
- Business modules (catalogue, search, compare, sellers, variants, stock, cart, checkout, COD, order transitions, delivery/pickup, delivery code, enquiries, bargaining, notifications, reviews, reports, disputes, refunds, commission, admin) are covered by the existing integration batches 1–9, which call the HTTP API against PostgreSQL. They all pass after the changes below.

## 2. Findings and what was done

| # | Finding | Severity | Status |
| --- | --- | --- | --- |
| A-1 | **Unverified accounts could log in** and use every signed-in feature. The prompt requires that an unverified account is not activated | High | Fixed: login checks the password, then refuses unverified e-mails with `403 email_not_verified` (no cookies, no session). The website sends the person to the code screen |
| A-2 | **`POST /auth/email/verify-code` returned the full account record** (name, phone, roles) for any already-verified address with any 6-digit code | High | Fixed: `409 already_verified`, no account data |
| A-3 | The 6-digit code was in the **e-mail subject**, which stays in `email_outbox` after delivery, and the body was stored **in plain text** until delivered (it can wait for retries) | High | Fixed: subjects are "Verify Your PakFind Account" / "Reset Your PakFind Password"; bodies are encrypted at rest (Fernet, key derived from `SECRET_KEY`) and wiped after delivery. Migration `f0a1b2c3d4e5` replaces old code-bearing subjects |
| A-4 | `python-jose` and `ecdsa` advisories (K-7) | Medium | Fixed: switched to PyJWT 2.15.0 (four files). `pip-audit`: no known vulnerabilities |
| A-5 | Suspended accounts got "Invalid email or password", so a suspended user could not tell why | Low | Fixed: after the correct password, `403 account_suspended` with a support message. A wrong password still gets the generic 401 |
| A-6 | Login for an unknown e-mail answered faster than for a known one (no bcrypt check), which reveals accounts by timing | Low | Fixed: a bcrypt check against a throw-away hash runs for unknown addresses |
| A-7 | Registering an existing address gave a generic 400 | Low | Fixed: `409 email_unverified` (with a link to the code screen) or `409 email_taken` (log in / reset). No second account, the existing password is never changed |
| A-8 | E-mails were plain text only, From was a bare address | Low | Fixed: branded HTML (table layout for mail apps) with a plain-text part, `From: PakFind <sender>` |
| A-9 | No way to check SMTP settings without registering an account | Low | Added `python -m app.cli send-test-email --to …` (prints the provider's answer, never the password) |
| A-10 | Legacy link-based e-mail endpoints and the signed-in resend endpoint are no longer used by the website | Info | Kept for compatibility, documented (K-28) |
| A-11 | "AI Shopping Assistant" named in the prompt does not exist in the code | Info | Nothing built or removed; documented (K-27) |

Already correct (verified, not changed): passwords hashed with bcrypt; codes are random (`secrets`), stored as HMAC hashes, expire after 10 minutes, allow 5 attempts, a new code cancels the old one; 60-second resend cooldown and 5 codes per hour; per-IP limits on registration, login and code checks; per-account limit on failed logins; refresh tokens rotate and reuse of a spent token ends every session; logout revokes the access and refresh token; CSRF header on cookie writes; role checks in the backend (`require_roles`, seller ownership checks), the public registration only accepts `buyer` or `seller`.

## 3. Authentication workflow (as implemented)

1. **Register** (`POST /auth/register`): name, e-mail, Pakistani mobile, password (8+ chars, letters and a number), role `buyer` or `seller`. Account created with `is_email_verified=false`; a code e-mail is queued in the same transaction.
2. **Code e-mail**: subject "Verify Your PakFind Account", HTML + text, code valid 10 minutes, single use.
3. **Verify** (`/verify-email` page → `POST /auth/email/verify-code`): six boxes, paste support, resend with countdown, clear messages for wrong code (attempts left), expired code, too many attempts (429).
4. **Resend** (`POST /auth/email/send-code`, public, same answer for every address): cooldown, hourly limit, old code invalidated.
5. **Login** (`POST /auth/login`): wrong password or unknown e-mail → 401 (same text); unverified → 403 `email_not_verified` → code screen; suspended → 403 `account_suspended`; too many failures → 429. Success sets HTTP-only cookies; the website then redirects by the backend roles (admin → `/admin`, seller → `/seller`, shopper → home or phone check).
6. **Logout** revokes both tokens. **Forgot password**: code by e-mail → check → new password → all sessions end; the code works once; the old password stops working.
7. **Administrators** are created only with `python -m app.cli create-admin` on the server and must verify their e-mail like everyone else.

## 4. Tests

| Suite | Result |
| --- | --- |
| Backend, all (`STRICT_DB=1 pytest -q`, real PostgreSQL) | **361 passed** (356 before + 5 new), after PyJWT and all Batch 10 changes |
| New `tests/integration/test_batch10_auth_flow.py` (real local SMTP server, codes read from the delivered e-mail) | 5 passed: buyer journey (register → refused login → wrong/right code → login → buyer pages → seller/admin refused → logout → token refused → forgot password → reset → code reuse refused → old password refused → new password works → outbox has no codes), seller journey and role boundaries, admin access, duplicate registration and admin role refused, login failures and rate limit, encrypted outbox bodies |
| Frontend e2e (`frontend/e2e/run.mjs`, real browser + API + PostgreSQL) | 117 passed, 0 failed (includes: login before verification goes to the code screen without a session, duplicate registration, CLI admin verifies e-mail before `/admin`, compact homepage checks) |
| Migrations | upgrade / downgrade / upgrade / `alembic check` clean |
| `pip-audit` (runtime and dev requirements) | No known vulnerabilities |
| `npm audit --omit=dev` | 0 vulnerabilities (7 moderate dev-tool advisories remain, K-20) |

## 5. E-mail delivery status

The SMTP code path is tested against a real SMTP server running locally in the test (aiosmtpd), including HTML + text parts. **No e-mail has been sent through a real provider**, because no SMTP credentials were provided, so real-world delivery is **not yet confirmed** (K-26). To confirm: set the `SMTP_*` values (`SETUP_GUIDE.md` section 8), run `python -m app.cli send-test-email --to <your address>`, and check the inbox.

## 6. Homepage refinement

Eleven sections became six, without changing the palette, navigation, dark mode, routes, info pages, dashboards or any API use:

1. Hero (unchanged design; less bottom space). When no product can be shown (none listed, or the API is unreachable), the old "Local sellers are setting up their storefronts" card is replaced by a balanced glass card: bento of category tiles, "Verified local sellers" badge, **"Discover local businesses. Explore more choices."** and "Find products from Pakistani shops alongside established brands, all in one place."
2. "One search. Every verified shop." — Search / Compare (with a live two-product mini comparison) / Choose where to buy. Replaces "What PakFind does", the comparison explainer and the before/after section.
3. Categories as compact pills (two rows of five).
4. "Discover products" — featured products and the discovery shortcuts merged into one tabbed grid (New arrivals, Under Rs 2,000, In stock now, Lowest prices).
5. "Local shops and Pakistani brands, checked" — one bento: what "verified seller" means, shops by city, verified brands and official listings. Replaces three sections.
6. A slim call-to-action band.

Page height at 1440 px: about 7,740 px before, 3,560 px after. Mobile (390 px): about 16,500 px before, 6,700 px after (products now two per row). Design references used: the patterns noted from the Dribbble "ecommerce landing page" set in `docs/FRONTEND_DESIGN_IDEAS.md` (short hero headline with one main action, product imagery in fixed frames, bento blocks, restrained motion), adapted to PakFind's own palette; no layout was copied.
