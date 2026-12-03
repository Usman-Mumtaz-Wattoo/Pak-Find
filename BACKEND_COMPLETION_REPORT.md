# PakFind Backend Completion Report

> Superseded for current status by `BACKEND_AUDIT_REPORT.md` (Batch 9, 2026-11-11: e-mail/phone/reset codes, SMS provider, comparison, admin console). This file records the state after Batch 8.

Date: 2026-11-10 · Branch: `dev/backend-remediation` · `main` untouched (`bce1805`) · Frontend not started.

**Status in one line:** the backend is **feature-complete for a Cash-on-Delivery marketplace with real-database test evidence**, and it is **not production-ready**. Hosting, an e-mail provider, a backup routine and an independent security review are still needed, and several business questions are waiting for the owner (section 3).

---

## 1. Completed features

| Area | What works (all covered by integration tests against PostgreSQL) |
| --- | --- |
| Accounts | Register (buyer/seller), e-mail verification, login with HTTP-only cookies + CSRF or bearer tokens, refresh-token rotation with reuse detection, logout (server-side revocation), profile edit, change password (ends other sessions), password reset by e-mail, admin suspension |
| Sellers | Onboarding, storefront profile, verification documents (private), admin verification queue; only verified storefronts are public; WhatsApp link on public profile; delivery zones and optional pickup |
| Catalogue | Categories (tree, cycle-safe), brands, products with variants and default variant, stock, images (https only), inventory review prompts, product reports and moderation, official brand listings (D-5/D-7) with click tracking and brand-tag disclaimers (D-Brand) |
| Discovery | PostgreSQL full-text search (generated tsvector + GIN, prefix matching, relevance ranking), filters: category incl. sub-categories, brand, storefront, price, city/area, in stock, bargaining; pagination |
| Bargaining | Offer / counter / accept / reject, optional private minimum per variant, 24 h expiry, one open session per buyer and variant, row locking, accepted price for one unit once |
| Cart and checkout | Cart with quantity edit and stock checks, multi-seller checkout split into one order per seller, delivery-area check (uncovered areas refused), pickup option, atomic stock reservation |
| Payments | Cash on Delivery only: order confirmed with payment `pending`, cash collection recorded by seller after delivery. Online gateways are refused; the webhook returns 501 |
| Orders and delivery | Strict state machine (`processing → shipped → out_for_delivery → delivered`, pickup `→ ready_for_pickup → delivered`), cancellation before dispatch with stock return, delivery confirmed only by the buyer's 6-digit code (hashed, 24 h, 5 attempts) or an audited admin override |
| After-sale | Disputes with messages and admin resolution, full/partial refunds (`due → paid` with evidence), legacy refund records, reviews (delivered lines only, seller reply, report/hide), in-app notifications |
| Commission | 5 % COD commission ledger, statements, seller/admin payment records with private evidence, admin verification, append-only commission credits from refunds |
| Privacy | Contact details masked in enquiries, bargaining notes and reviews; seller sees buyer phone/address only while the order needs them |
| Platform | Rate limits (PostgreSQL), audit log, request IDs, security headers, uniform error format, e-mail outbox with SMTP delivery and retries, health/readiness checks, operator CLI (`seed-catalog`, `create-admin`, `send-emails`, `prune`), CI workflow |

## 2. Fixed issues

The audit register had 44 issues (7 Critical, 13 High, 16 Medium, 8 Low). Details, files and tests per issue are in `BACKEND_REMEDIATION_LOG.md`.

| Batch | Commit(s) | Issues fixed |
| --- | --- | --- |
| 0 | `18e9fba` | M17/M18 code imported from the local copy |
| 1 | `da7c04a` | C-1 payment verification, C-2/C-3 bargaining, C-4 order state machine, C-5 payout eligibility, C-6 inventory races, C-7 token types, H-10, H-12, H-13 (real-DB tests), L-8 |
| 2 | `5e9daa1`, `4f4c394` | COD payment separation (D-2), H-4, H-5, H-6, H-7, M-3, M-15 |
| 3 | `18f8f6f` | H-9, M-13 delivery coverage (D-8), buyer-confirmed delivery, COD commission ledger (D-1), brand listings (D-5/D-7) |
| 4 | `f359e03`, `f3c72ac` | M-1, H-8 sessions; H-11, M-4, M-12, L-1, L-3, L-7 rate limits/hardening; M-7, L-4, L-5 audit; H-3 refunds; M-2 uploads; M-8 drift; M-6, M-9, M-11, M-14, L-2, L-6 |
| 5 | `8dd0536` | M-5 search, M-16 bargaining minimum, M-10 contact privacy, reviews |
| 6 | `b50387c` | E-mail delivery (D-9 code side), experimental SMTP/Redis/S3 audit, uniform errors, legacy refunds |
| 7 | `f453658` | Missing detail/account/admin endpoints, input bounds (HTTP 500 → 422) |
| 8 | `fc7d576` | FK indexes, logging, CSRF header, dead code, seed CLI, documentation |

**Traceability note:** the remediation log does not reference H-1 and H-2 by ID, and the original register text is not available in this workspace. Please check those two against the master plan; if they are not covered by the fixes above, they are still open.

## 3. Remaining limitations (honest list)

| Limitation | Effect | Needs |
| --- | --- | --- |
| No online payments (JazzCash, EasyPaisa, cards) | COD only | Provider contract + sandbox credentials (owner approval) |
| No courier integration, no SMS, no push | Delivery status is set by seller; notifications are in-app + e-mail | Owner decision (not started by instruction) |
| No e-mail provider configured (Q12) | Users receive no e-mails until SMTP settings are set; development prints them to the log | Provider account + sender domain |
| Private files on local disk (Q11) | Needs a persistent, backed-up disk; no antivirus scan | Hosting decision; S3-compatible storage if disk is ephemeral |
| `python-jose` / `ecdsa` advisories, no fixed release | Low practical risk for HS256 use, but flagged by `pip-audit` | Q9: approve switch to PyJWT |
| Registration reveals whether an e-mail exists | Account enumeration | Product decision (e-mail-first sign-up) |
| Payout/refund records do not move money | Records and evidence only | Real banking integration (owner approval) |
| AI/semantic search not implemented (D-12) | Keyword full-text search only | Provider/scope decision |
| No built-in scheduler | `send-emails` / `prune` must be scheduled by the host | Hosting |
| No load test, penetration test or restore drill | Performance and resilience unknown | Before go-live |
| Open business questions Q5–Q8, Q10, D-3, D-11 | Current defaults documented in `DEVELOPMENT_PROGRESS.md` | Owner answers |

## 4. Database architecture

PostgreSQL 16, SQLAlchemy 2 async (asyncpg), Alembic. 44 tables, 25 migrations in one linear chain, head **`d3f4a5b6c7d8`**; `alembic check` reports no drift.

| Domain | Tables |
| --- | --- |
| Identity and sessions | `users` (`session_version`), `roles`, `user_roles`, `refresh_tokens`, `revoked_tokens`, `rate_limit_buckets`, `audit_logs` |
| Sellers | `seller_profiles`, `seller_documents`, `seller_delivery_zones` |
| Catalogue | `categories`, `brands`, `brand_listings`, `brand_listing_clicks`, `products` (`search_vector` generated + GIN), `product_variants` (`min_bargain_price_paisa`), `product_images`, `product_embeddings`, `product_reports` |
| Buyer interaction | `bargain_sessions` (unique open session per buyer+variant), `bargain_offers`, `product_enquiries`, `enquiry_messages`, `product_reviews`, `review_reports`, `notifications` |
| Orders | `cart_items`, `orders`, `order_items`, `order_status_history`, `delivery_otps`, `delivery_confirmations`, `cod_collections`, `payment_transactions` |
| Money records | `platform_commissions`, `commission_payments`, `commission_payment_attachments`, `commission_adjustments`, `commission_credit_applications`, `refunds`, `seller_settlements` |
| After-sale and platform | `order_disputes`, `dispute_messages`, `email_outbox` |

Conventions: UUID primary keys; money as BIGINT paisa with check constraints; timestamps with time zone (UTC); foreign keys indexed where used for lookups; status values validated in services and constrained where safe. Data-changing migrations each have an asserting check script in `backend/scripts/check_migration_*.sh`.

## 5. API endpoint documentation

129 operations under `/api/v1`. Full list with access level: **`docs/API_REFERENCE.md`**. Machine-readable contract: **`docs/openapi.json`** (regenerate with `python scripts/export_api_docs.py` from `backend/`).

| Group | Operations | Group | Operations |
| --- | --- | --- | --- |
| admin | 33 | orders | 10 |
| auth | 11 | settlements | 9 |
| reviews | 9 | products | 7 |
| disputes | 6 | sellers | 6 |
| bargains | 5 | enquiries | 5 |
| cart | 4 | categories | 4 |
| notifications | 4 | brands | 3 |
| brand-listings | 3 | search | 3 |
| payments | 2 | health | 4 |

## 6. Test results

Run on 2026-11-10 in the cloud workspace (Python 3.13, PostgreSQL 16):

| Check | Result |
| --- | --- |
| `STRICT_DB=1 pytest -q` | **337 passed**, 0 warnings (191 integration tests on a real database; 146 older mocked unit tests) |
| `ruff check app tests scripts --select F,E9` | Clean |
| Migration data checks (5 scripts) | All OK |
| Clean DB upgrade → downgrade → upgrade; `alembic check` | OK, no drift |
| Live `uvicorn` smoke test | Health, readiness, docs, register, login (cookies + CSRF header), search, console e-mail: OK |
| GitHub Actions | Success on every pushed batch up to `d3da498`; Batch 8 result recorded in `TESTING_REPORT.md` |

Every batch's new tests were also run against the code before the fix and failed, so the tests prove the change. History: `TESTING_REPORT.md`.

## 7. Security review

| Control | State |
| --- | --- |
| Authentication | bcrypt (72-byte limit enforced), short-lived access JWT (15 min) with token type and session version, rotating refresh tokens with reuse detection, server-side revocation |
| Browser security | HTTP-only cookies, `SameSite=Lax`, `Secure` required in production, double-submit CSRF on cookie writes, exact-origin CORS, security headers |
| Authorisation | Role dependencies on every protected route (listed per endpoint); object-level checks return 404 to non-participants |
| Abuse | PostgreSQL rate limits on login, failed logins per account, register, reset, refresh, change password, bargains, enquiries, reviews, reports |
| Input | Pydantic bounds on money/stock/quantity, escaped LIKE input, safe tsquery construction, https-only image URLs, uploads checked by content type and size, sanitised download names |
| Data protection | Private files outside the web root and admin-only; contact masking; validation errors never echo submitted values; 500s show only a request id |
| Financial integrity | No simulated payments; webhook refuses everything; every money state change is audited in the same transaction; stock and bargain changes are row-locked |
| Configuration | Startup refuses default secrets, insecure cookies, wildcard CORS, disabled rate limits, console e-mail and non-https frontend URL outside development |
| Supply chain | Exact pins, `pip-audit` in CI; open advisories: python-jose, ecdsa (no fix available) |
| Not done | External penetration test, secret rotation procedure, WAF/DDoS protection, antivirus on uploads |

## 8. Installation and run instructions

Full steps: `README.md` (local) and `docs/DEPLOYMENT.md` (production). Short version, from `backend/`:

```bash
python -m venv .venv && activate it
pip install -r requirements.txt -r requirements-dev.txt
copy .env.example to .env and set the database settings
alembic upgrade head
python -m app.cli seed-catalog
python -m app.cli create-admin --email you@example.pk --full-name "Your Name"
uvicorn app.main:app --reload
STRICT_DB=1 pytest -q
```

Back up any existing database before `alembic upgrade head`; several migrations correct existing data.

## 9. Frontend integration instructions

`docs/FRONTEND_INTEGRATION.md` is the contract: base URL, paisa money, UUIDs, pagination, the error format and codes, the cookie + CSRF login flow (including the `X-CSRF-Token` response header and single-flight refresh), role-to-endpoint map, every status value, and the flows that must be built exactly (delivery code, COD, bargaining, privacy, brand disclaimer, uploads). It also lists the features the UI must **not** pretend exist (online payments, courier tracking, SMS, AI search, money transfers). Generate a typed client from `docs/openapi.json`.

## 10. Branch and commit hashes

| Item | Value |
| --- | --- |
| Repository | `garamchai1/pakfind` |
| Development branch | `dev/backend-remediation` |
| `main` (untouched) | `bce1805` |
| Batch commits | 0 `18e9fba` · 1 `da7c04a` · 2 `5e9daa1`, `4f4c394` · 3 `18f8f6f` · 4 `f359e03`, `f3c72ac` · 5 `8dd0536` · 6 `b50387c` · 7 `f453658` |
| Batch 8 commit | `fc7d576` (code + docs); this hash was added by the follow-up docs commit |
| Database head | `d3f4a5b6c7d8` |
| Owner's local backup branch | `backup/local-2026-11-10` @ `2b7889d` (local only) |
