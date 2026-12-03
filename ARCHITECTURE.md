# PakFind Architecture

## Repository layout

| Path | Contents |
| --- | --- |
| `backend/` | FastAPI application, Alembic migrations, tests |
| `PakFind/` | Empty placeholder (frontend not started) |
| `*.md` at root | Architecture, progress, remediation log, testing report |

## Backend layers

```
HTTP request
  → app/api/v1/endpoints/*   (routing, auth dependencies, request/response schemas)
  → app/services/*           (business rules, transactions)
  → app/models/*             (SQLAlchemy 2.0 async ORM)
  → PostgreSQL
app/schemas/*  Pydantic v2 DTOs      app/core/*  config, DB engine, security, CSRF middleware
```

| Domain | Endpoints | Service | Tables |
| --- | --- | --- | --- |
| Auth | `/auth/*` (incl. `/refresh`) | `auth_service`, `session_service`, `rate_limit_service` | `users` (`session_version`), `roles`, `user_roles`, `revoked_tokens`, `refresh_tokens`, `rate_limit_buckets` |
| Audit | `/admin/audit-logs`, `/admin/users/{id}/status` | `audit_service` | `audit_logs` |
| Product reports | `/products/{id}/reports`, `/admin/product-reports/*` | `report_service` | `product_reports` |
| Reviews and ratings | `/reviews/*`, `/admin/review-reports/*`, `/admin/reviews/{id}/status` | `review_service` | `product_reviews`, `review_reports` |
| Privacy helpers | (used by enquiries, bargains, orders, reviews) | `privacy_service` | — |
| E-mail | (registration, `/auth/resend-verification`, `/auth/request-password-reset`) | `email_service` | `email_outbox` |
| Refunds and credits | `/orders/{id}/refunds`, `/admin/refunds/*`, `/settlements/commission/credits`, evidence attachments | `refund_service`, `commission_service` | `refunds`, `commission_adjustments`, `commission_credit_applications`, `commission_payment_attachments` |
| Sellers | `/sellers/*`, `/sellers/me/documents` | `seller_service`, `document_service`, `storage_service` | `seller_profiles`, `seller_delivery_zones`, `seller_documents` |
| Catalog | `/categories` (incl. DELETE), `/brands`, `/products` | `catalog_service`, `product_service` | `categories`, `brands`, `products`, `product_variants`, `product_images` |
| Search | `/search/*` | `search_service` | `product_embeddings` |
| Enquiries | `/enquiries/*` | `enquiry_service` | `product_enquiries`, `enquiry_messages` |
| Bargaining | `/bargains/*` | `bargain_service` | `bargain_sessions`, `bargain_offers` |
| Cart & orders | `/cart`, `/orders/*` (incl. `/cancel`, `/cod-collection`, `/delivery-otp`, `/confirm-delivery`) | `cart_service`, `order_service`, `delivery_service` | `cart_items`, `orders`, `order_items`, `order_status_history`, `cod_collections`, `delivery_otps`, `delivery_confirmations` |
| Brand listings (external) | `/brand-listings`, `/brand-listings/{id}/visit`, `/admin/brand-listings` | `brand_listing_service` | `brand_listings`, `brand_listing_clicks` |
| Payments | `/payments/*` | `payment_service` | `payment_transactions` |
| Settlements & commission | `/settlements/*` (incl. `/commission/ledger`, `/commission/statement`, `/commission/payments`), `/admin/settlements/*`, `/admin/commission/*`, `/admin/sellers/{id}/commission/*` | `settlement_service`, `commission_service` | `platform_commissions`, `seller_settlements`, `commission_payments` |
| Disputes | `/disputes/*`, `/admin/disputes/*` | `dispute_service` | `order_disputes`, `dispute_messages` |
| Notifications | `/notifications/*` | `notification_service` | `notifications` |

## Key rules enforced in code

- **Money** is stored as integer paisa (`BigInteger`); commission is `(gross * 5) // 100`.
- **Authentication**: HTTP-only cookie or `Authorization: Bearer`; only tokens with `type = access` authenticate. Cookie-authenticated writes require the `X-CSRF-Token` double-submit header. Tokens carry `sv` (user session version); logout revocations and refresh tokens live in PostgreSQL; refresh tokens rotate once and reuse ends all sessions.
- **Rate limits**: PostgreSQL fixed windows (login, register, reset, refresh, reports); 429 with `Retry-After`.
- **Audit**: privileged and financial actions write `audit_logs` in the same transaction.
- **Fulfilment method**: `delivery` requires a matching delivery zone for every seller (otherwise checkout is rejected); `pickup` requires the storefront's `pickup_enabled` and pickup address.
- **Delivery proof**: `out_for_delivery`/`ready_for_pickup → delivered` happens only when the seller submits the buyer's one-time code (HMAC stored, 24 h, 5 attempts then blocked until an admin-authorised reissue) or an admin overrides with a written reason; both write `delivery_confirmations`.
- **Order lifecycle** (fulfilment only): `pending_payment → confirmed (COD) | paid (online, not integrated) → processing → shipped → out_for_delivery → delivered` (pickup: `processing → ready_for_pickup → delivered`); cancellation before dispatch (buyer only before `processing`). `confirmed`/`paid` are set only by the payment service. Every change is recorded in `order_status_history` with the actor.
- **Payment status** is separate from order status: `orders.payment_status` = `pending | collected | voided | refund_due | partial_refund_due | refunded | partially_refunded | unverified`. `refunded`/`partially_refunded` only after an admin records refund payment evidence. A COD order stays `pending` until a seller or admin records cash collection after a confirmed delivery (`POST /orders/{id}/cod-collection` → `cod_collections` row linked to the delivery confirmation). Nothing is ever marked `refunded` or transferred without evidence; refunds owed are `refund_due`.
- **Commission**: COD commissions are `receivable` (the seller holds the cash) and never part of a payout. Sellers settle them manually; a recorded `commission_payments` row changes nothing until an admin verifies it (`paid_to_platform`) or rejects it. Platform-held funds (future online provider) are `pending` and become payable only for delivered orders with `payment_status = collected` after `DISPUTE_WINDOW_DAYS`; payout batches are `pending_transfer`.
- **Inventory**: every product has at least one variant. Products without seller-defined variants get one default variant (`is_default`) holding price and stock (default 0). Stock is reserved with a conditional atomic `UPDATE` and restored on cancellation.
- **Catalogue integrity**: products with order history are hidden, not deleted; variants are reconciled by SKU and ordered variants are deactivated. Category trees are built in memory (any depth); cycles are rejected.
- **Brand vs local**: external brand listings live in `brand_listings` (admin-managed, verified brands, https URL on the official domain, source + last-verified) and redirect to the brand; local-shop `products` use PakFind checkout. Cart lines reference `products` only.
- **Brand tags (D-Brand)**: only verified sellers, only active + verified brands; responses show the seller and an independent-reseller disclaimer; reports reviewed by admins.
- **Refund credits (D-Refund)**: refunds never edit commission or payment rows; credits are separate `commission_adjustments`, spent through reserved → applied/released applications.
- **Seller visibility**: only `verified` sellers appear publicly and can be carted, bargained with, enquired about or checked out.
- **Bargaining**: offers alternate between parties; only the counter-party may accept; an accepted price covers one unit, expires with the session, and is consumed (`used`) at checkout. Optional private minimum per variant refuses lower buyer offers; responses lock the session row; one open session per buyer and variant (unique partial index); stale sessions are expired on access.
- **Search**: `products.search_vector` (generated tsvector, `simple` config, GIN index) with prefix AND queries built from word tokens only; relevance by `ts_rank_cd`; category filter includes sub-categories.
- **Privacy**: contact details masked in buyer–seller free text; sellers see buyer phone/address only while the order needs them.
- **Reviews**: delivered order lines only, one each; hidden (never deleted) by admins; public views are anonymous.
- **Payments**: only gateways with a real integration are accepted (currently Cash on Delivery). The webhook endpoint refuses all callbacks until a signed provider integration exists.
- **Notifications**: in-app records written in the same transaction as the event (orders, payments, enquiries, bargains, payouts, verification, disputes). No external delivery channel.

## Configuration

See `backend/.env.example`. Outside development/test, startup refuses default `SECRET_KEY`/`CSRF_SECRET_KEY` and `COOKIE_SECURE=false`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `ENABLED_PAYMENT_GATEWAYS` | `cod` | Comma-separated; only integrated gateways take effect |
| `DISPUTE_WINDOW_DAYS` | `7` | Days after delivery before funds become payable |
| `DELIVERY_OTP_TTL_MINUTES` | `1440` | Validity of a buyer delivery code |
| `DELIVERY_OTP_MAX_ATTEMPTS` | `5` | Wrong entries before a code is blocked |
| `RATE_LIMIT_ENABLED` / `RATE_LIMIT_*` | on | Required on outside development |
| `TRUST_PROXY_HEADERS` | `false` | Use `X-Forwarded-For` only behind a trusted proxy |
| `CORS_ORIGINS` | empty | Exact origins; `*` refused outside development |
| `ENABLE_API_DOCS` | unset | Docs on in development only unless set |
| `SQL_ECHO` | `false` | Log SQL (never in production) |
| `LOG_LEVEL` | `INFO` | Level for the `pakfind` and `app` loggers (access log, errors, console e-mails) |
| `MAX_EVIDENCE_FILE_BYTES` | 5 MB | Commission evidence upload limit |
| `EMAIL_BACKEND` | `console` | `smtp`, `disabled` (production) or `console` (development only) |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_SENDER` / `SMTP_SECURITY` | — / 587 / — / — / — / `starttls` | Any SMTP provider |
| `FRONTEND_BASE_URL` | `http://localhost:3000` | Links in e-mails; https required in production |
| `VERIFICATION_CODE_TTL_MINUTES` / `_MAX_ATTEMPTS` / `VERIFICATION_RESEND_COOLDOWN_SECONDS` / `VERIFICATION_SENDS_PER_HOUR` | 10 / 5 / 60 / 5 | One-time codes for e-mail, phone and password reset |
| `SMS_BACKEND` | `console` | `twilio`, `disabled` (production) or `console` (development only) |
| `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN` / `TWILIO_FROM_NUMBER` / `TWILIO_MESSAGING_SERVICE_SID` | — | Twilio credentials (never committed) |
| `ENQUIRY_MASK_CONTACT_DETAILS` | `true` | Mask phone/e-mail/links in buyer–seller text |
| `BUYER_CONTACT_VISIBLE_DAYS_AFTER_DELIVERY` | `7` | Seller access to buyer contact after delivery |

Operator commands: `python -m app.cli seed-roles`, `python -m app.cli seed-catalog` (roles, default categories and brands), `python -m app.cli create-admin --email ...`, `python -m app.cli send-emails` (schedule every few minutes), `python -m app.cli prune` (schedule daily).

Errors: every error response is `{"detail", "error", "request_id"}`.
CI: `.github/workflows/backend-ci.yml`.

API documentation: `docs/API_REFERENCE.md` and `docs/openapi.json` (regenerate with `python scripts/export_api_docs.py` from `backend/`). Frontend contract: `docs/FRONTEND_INTEGRATION.md`. Operations: `docs/DEPLOYMENT.md`.

## Known architectural gaps

- Courier remittance of COD cash is not modelled; no courier integration exists.
- E-mail delivery works through any SMTP provider, but none is configured yet (Q12). No SMS channel.
- Redis is deliberately not used (PostgreSQL covers revocation and rate limits).
- Private files are on local disk (`backend/storage`), no antivirus scan; backups are an operations task.
- No built-in scheduler: `app.cli send-emails` and `app.cli prune` must be scheduled by the host (cron / task scheduler).
