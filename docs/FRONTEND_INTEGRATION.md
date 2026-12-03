# Frontend Integration Guide

Everything here describes behaviour that exists in the code on `dev/backend-remediation` and is covered by integration tests. Endpoint list: `docs/API_REFERENCE.md`; exact request/response schemas: `docs/openapi.json` (generate a typed client from it).

## Basics

| Topic | Rule |
| --- | --- |
| Base URL | `/api/v1` (e.g. `http://localhost:8000/api/v1`) |
| IDs | UUID strings |
| Money | Integer **paisa** everywhere (`*_paisa`). 100 paisa = 1 PKR. Never send floats. Max PKR 1,000,000,000 per field |
| Times | ISO 8601 with timezone (UTC) |
| Lists | `?limit=` (1–200, default 50) and `?offset=`. Product search uses `?page=` (≤500) and `?page_size=` (≤100) and returns `total`, `total_pages` |
| Errors | Always `{"detail": ..., "error": "<code>", "request_id": "..."}`. `detail` is a message string, or for `422 validation_error` a list of `{loc, msg, type}` (submitted values are never echoed). Codes: `bad_request` 400, `unauthenticated` 401, `forbidden` 403, `not_found` 404, `conflict` 409, `validation_error` 422, `rate_limited` 429 (with `Retry-After` seconds), `not_implemented` 501, `internal_error` 500. Show `request_id` in support messages |

## Authentication (browser)

1. `POST /auth/register` → account (role `buyer` or `seller`); a verification e-mail is sent (`/verify-email?token=` link to the frontend).
2. `POST /auth/login` → sets three cookies and returns the user:
   - `access_token` (HTTP-only, 15 min), `refresh_token` (HTTP-only, 7 days), `csrf_token` (readable, 7 days).
   - The same CSRF value is also returned in the `X-CSRF-Token` **response header**.
3. Send requests with credentials (`fetch(..., {credentials: "include"})`). For every `POST/PUT/PATCH/DELETE` add header `X-CSRF-Token: <csrf value>`; without it cookie-authenticated writes get `403 forbidden`.
4. On `401` call `POST /auth/refresh` (with the `X-CSRF-Token` header) once, then retry. Each refresh token works **once**; if two tabs refresh with the same token at the same moment, the second is treated as theft and the user is logged out everywhere — serialise refreshes in the client (single in-flight refresh promise).
5. `POST /auth/logout` revokes both tokens server-side.

Non-browser clients may instead send `Authorization: Bearer <access token>` and refresh with `{"refresh_token": "..."}` in the JSON body (no CSRF needed for bearer requests).

Verification codes (Batch 9): registration e-mails a 6-digit code. `POST /auth/email/send-code {email}` (public, same answer for unknown addresses), `POST /auth/email/verify-code {email, code}`; `POST /auth/phone/send-code` and `POST /auth/phone/verify-code {code}` (signed in; Pakistani mobile numbers are stored as `+923XXXXXXXXX`); password reset `POST /auth/password/forgot {email}` → `POST /auth/password/verify-code {email, code}` → `POST /auth/password/reset {email, code, new_password}`. Code responses include `delivery` (`queued`, `accepted`, `logged`, `not_sent`), `resend_after_seconds` and `expires_in_seconds`; 429 responses carry `Retry-After`. Codes expire after 10 minutes and block after 5 wrong attempts. The older link-based endpoints still work.

Other account endpoints: `GET/PATCH /auth/me`, `POST /auth/change-password` (ends other sessions, sets new cookies), `POST /auth/resend-verification`, `POST /auth/request-password-reset` → e-mail link `/reset-password?token=`, then `POST /auth/reset-password` with `{token, new_password}`. Passwords: 8–128 characters and at most 72 bytes UTF-8.

Cross-origin setup: set `CORS_ORIGINS` to the exact frontend origin(s). Cookies are `SameSite=Lax`; host the frontend and API on the same site (e.g. `app.pakfind.pk` + `api.pakfind.pk`, or one origin with a reverse proxy). If they are on different subdomains, read the CSRF value from the `X-CSRF-Token` login/refresh response header (the cookie belongs to the API host unless `COOKIE_DOMAIN` is set to the parent domain).

## Roles and screens

| Role | Main endpoints |
| --- | --- |
| Public | `/products/compare?ids=…&ids=…` (2–4), `/search/products` (full-text `query`, `category_slug` incl. sub-categories, `brand_slug`, `seller_slug`, price range, city/area, `in_stock_only`, `bargaining_only`, `sort_by=newest|price_asc|price_desc|relevance`), `/products/public/{slug}`, `/sellers/{slug}`, `/categories`, `/brands`, `/brand-listings` (official brand pages: open `/brand-listings/{id}/visit`, which redirects to the brand), `/reviews/product/{id}` (+ `/summary`) |
| Buyer | cart (`/cart`, `PATCH /cart/{id}` quantity), `/orders/checkout`, `/payments/initiate` (`cod` only), `/orders/buyer`, `/orders/{id}`, `/orders/{id}/cancel`, `/orders/{id}/delivery-otp`, `/bargains`, `/enquiries`, `/disputes`, `/reviews`, `/notifications` |
| Seller | `/sellers/onboard`, `/sellers/me`, `/sellers/me/documents`, `/products` (+ `/products/me`, `/products/me/inventory-review`), `/orders/seller`, `/orders/{id}/status`, `/orders/{id}/confirm-delivery`, `/orders/{id}/cod-collection`, `/bargains/seller`, `/enquiries/seller`, `/settlements/commission/*` |
| Admin | `/admin/*` (verification queue, users, orders, sellers, disputes, refunds, commission payments, reports, reviews, audit log, delivery overrides) |

## Status values

| Object | Values |
| --- | --- |
| Order `status` | `pending_payment` → `confirmed` (COD) → `processing` → `shipped` → `out_for_delivery` → `delivered`; pickup: `processing` → `ready_for_pickup` → `delivered`; `cancelled` before dispatch |
| Order `payment_status` | `pending`, `collected`, `voided`, `refund_due`, `partial_refund_due`, `refunded`, `partially_refunded`, `unverified` |
| Bargain session | `pending`, `countered`, `accepted`, `rejected`, `expired`, `used` (24 h window) |
| Dispute | `open`, `under_review`, `resolved_buyer_refund`, `resolved_partial_refund`, `resolved_seller_payout` |
| Refund | `due`, `paid` |
| Seller verification | `draft`, `pending`, `verified`, `rejected`, `suspended` (only `verified` storefronts are public) |
| Review | `published`, `hidden` |

## Flows to implement exactly

- **Delivery code (buyer):** available only when the order is `out_for_delivery` or `ready_for_pickup`. `POST /orders/{id}/delivery-otp` returns the 6-digit code (shown to the buyer only; calling again replaces it). The seller types it into `POST /orders/{id}/confirm-delivery`. Five wrong entries block it; the buyer then has to contact support (409 tells you).
- **COD:** after delivery the seller records cash with `POST /orders/{id}/cod-collection` (amount must equal the total).
- **Bargaining:** a refused low offer returns 400 without revealing the seller's minimum. Accepted price applies to one unit, once.
- **Privacy:** sellers may receive `buyer_contact_hidden: true` with a masked phone and no address; show "contact hidden" rather than an error. Phone numbers, e-mails and links typed into enquiries, bargaining notes and reviews come back as `[contact removed]`.
- **Brand tags:** a product's `brand_tag.disclaimer` must be displayed with the seller's name; never present a local shop as an official brand store.
- **Uploads:** multipart `file` field; JPEG, PNG or PDF by content; ≤ 5 MB. Commission evidence can only be downloaded by admins.

## Not available (do not build UI that pretends otherwise)

Online card/JazzCash/EasyPaisa payments (no provider integrated; webhook returns 501), courier tracking, SMS, push notifications (in-app notifications only), AI/semantic search, payouts that move money (records only).
