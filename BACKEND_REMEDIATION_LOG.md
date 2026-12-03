# Backend Remediation Log

One entry per completed task. Issue IDs refer to the consolidated register in
"PAKFIND — FINAL BACKEND AUDIT, MILESTONE RECONCILIATION & REMEDIATION MASTER PLAN".

Branch: `dev/backend-remediation` (from `main` @ `bce1805`). Nothing is merged into `main`.

---

## Task 0 — Import milestones 17–18 into the branch

| Field | Value |
| --- | --- |
| Issue | D-15 (M17/M18 code existed only in the uncommitted local working copy) |
| Problem | GitHub `main` had no disputes or notifications code; the exported zip did |
| Files | `app/models/{dispute,notification}.py`, `app/schemas/{dispute,notification}.py`, `app/services/{dispute,notification}_service.py`, `app/api/v1/endpoints/{disputes,notifications}.py`, migration `a15d29f02e4b`, 4 test files, 5 package/router files |
| Implementation | Copied unchanged from `PAKFIND_18_MILESTONE_QA_REVIEW.zip` |
| Tests | `alembic upgrade head` on empty PostgreSQL 16; `pytest` → 146 passed |
| Commit | `18e9fba` |
| Limitations | If the local working copy changed after the zip was exported, those changes are not included |

---

## Task 1.0 — Real-database integration test harness (H-13)

| Field | Value |
| --- | --- |
| Problem | Existing tests patch services and use `AsyncMock` sessions; service-layer coverage 17–25% |
| Files | `backend/tests/integration/conftest.py`, `backend/tests/integration/__init__.py` |
| Implementation | Real HTTP requests to the app; `get_db` overridden to `POSTGRES_TEST_DB`; schema built from ORM metadata once per run; all tables truncated and roles/categories/brands re-seeded before each test; `STRICT_DB=1` turns "database unreachable" into a failure |
| Tests | Harness exercised by all Batch 1 tests below |
| Commit | `da7c04a` (all Batch 1 tasks 1.0–1.8) |
| Limitations | Schema is created from ORM metadata, not from Alembic; migrations are verified separately (`alembic upgrade head`, round-trip) |

## Task 1.1 — Payment verification (C-1)

| Field | Value |
| --- | --- |
| Problem | `POST /payments/verify` had no authentication and ignored `signature`; anyone could mark any order `paid` |
| Files | `app/services/payment_service.py`, `app/api/v1/endpoints/payments.py`, `app/core/config.py` |
| Implementation | Gateways must be both configured (`ENABLED_PAYMENT_GATEWAYS`, default `cod`) and integrated (`INTEGRATED_GATEWAYS = {cod}`). Card/JazzCash/EasyPaisa are refused with 400 until a real provider integration exists. The webhook endpoint returns 501 for every call instead of trusting unsigned payloads. Order row is locked during initiation; another buyer's order returns 404 |
| Tests | `test_c1_unsigned_webhook_cannot_mark_order_paid`, `test_c1_unconfigured_online_gateway_is_rejected`, `test_c1_cannot_pay_someone_elses_order` |
| Limitations | COD still moves the order to `paid` immediately, as roadmap M15 states; pending decision D-2. Online payments need a provider contract and credentials (external dependency) |

## Task 1.2 — Bargain acceptance (C-2)

| Field | Value |
| --- | --- |
| Problem | Whoever made the latest offer could accept it (buyer accepted own 1-paisa offer; seller accepted own counter) |
| Files | `app/services/bargain_service.py` |
| Implementation | Accept and counter are allowed only for the party who did **not** send the latest offer; either party may reject. Added `used` as a final status |
| Tests | `test_c2_buyer_cannot_accept_own_offer`, `test_c2_seller_cannot_accept_own_counter`, `test_c2_counterparties_can_accept`, `test_c2_buyer_cannot_counter_own_offer_twice_in_a_row` |
| Limitations | Seller minimum-price threshold (M-16) is still missing |

## Task 1.3 — Bargain redemption (C-3)

| Field | Value |
| --- | --- |
| Problem | Accepted bargains were never consumed, never expired at checkout, and applied to unlimited quantity |
| Files | `app/services/bargain_service.py` (`is_redeemable`), `app/services/cart_service.py`, `app/services/order_service.py` |
| Implementation | A bargain prices a cart line only for its own buyer, before `expires_at`, while `accepted`. It covers one unit; adding more is refused with 400. Checkout atomically flips it to `used` (`UPDATE … WHERE status='accepted' AND expires_at > now()`) |
| Tests | `test_c3_bargain_consumed_after_checkout`, `test_c3_expired_bargain_not_applied`, `test_c3_bargain_price_limited_to_one_unit` |
| Limitations | One-unit rule is a conservative default; a negotiated quantity would need a schema change |

## Task 1.4 — Order state machine and cancellation (C-4, H-10)

| Field | Value |
| --- | --- |
| Problem | Seller could set any status (e.g. cancelled → delivered); buyers could not cancel; cancelling never restored stock |
| Files | `app/services/order_service.py`, `app/api/v1/endpoints/orders.py`, `app/schemas/order.py`, `app/models/order.py`, `app/models/__init__.py`, migration `b7c1e2f3a4d5` |
| Implementation | Transition table `pending_payment → paid → processing → shipped → delivered`, cancellation allowed before shipping. `paid` only via payment service. New `POST /orders/{id}/cancel` for buyers (only `pending_payment`/`paid`). Cancel restores variant stock and voids a pending commission. Every change appended to `order_status_history`; `delivered_at`/`cancelled_at` recorded. Order rows locked during changes |
| Tests | `test_c4_invalid_transitions_rejected`, `test_c4_happy_path_and_history`, `test_c4_buyer_cannot_set_fulfilment_status_but_can_cancel_early`, `test_c4_buyer_cannot_cancel_after_shipping`, `test_h10_cancel_restores_variant_stock` |
| Migration | Additive: table `order_status_history`, nullable `orders.delivered_at`, `orders.cancelled_at`. Upgrade, downgrade and re-upgrade verified on a clean database |
| Limitations | "delivered" is still declared by the seller; buyer confirmation or courier proof is a later decision (D-8). Products without variants still have no stock (H-5, Batch 2) |

## Task 1.5 — Payout eligibility and settlement honesty (C-5, L-8)

| Field | Value |
| --- | --- |
| Problem | Commissions became payable 7 days after payment even if never delivered or cancelled; settlements were recorded as `completed` though no money moved; commission used float maths |
| Files | `app/services/settlement_service.py`, `app/core/config.py` |
| Implementation | Payable only when order is `delivered` and `DISPUTE_WINDOW_DAYS` (default 7) have passed since `delivered_at`, and the commission is still `pending` (a dispute freezes it). Payout batch is created with status `pending_transfer` and `processed_at = null`. Commission rows locked during batching. Commission = `(gross * 5) // 100` |
| Tests | `test_c5_undelivered_order_never_paid_out`, `test_c5_cancelled_order_never_paid_out`, `test_c5_delivered_order_waits_for_dispute_window` |
| Limitations | Window counted from delivery is my interpretation of roadmap E; confirm with decision D-3. No endpoint yet to record the bank transfer reference |

## Task 1.6 — Inventory concurrency (C-6)

| Field | Value |
| --- | --- |
| Problem | Two simultaneous checkouts both bought the last unit |
| Files | `app/services/order_service.py` |
| Implementation | Conditional atomic `UPDATE product_variants SET stock = stock - q WHERE stock >= q RETURNING id`; any failure raises before commit so nothing is persisted |
| Tests | `test_c6_last_unit_cannot_be_sold_twice` (concurrent requests), `test_c6_failed_checkout_leaves_cart_and_stock_untouched` |

## Task 1.7 — Token-type separation (C-7)

| Field | Value |
| --- | --- |
| Problem | Refresh, password-reset and email-verification tokens were accepted as access tokens; the refresh token kept working after logout |
| Files | `app/api/deps.py`, `app/api/v1/endpoints/auth.py` |
| Implementation | Only `type == "access"` authenticates. Logout revokes both access and refresh token JTIs. Password reset revokes all existing sessions for the user |
| Tests | `test_c7_refresh_token_cannot_authenticate`, `test_c7_password_reset_token_cannot_authenticate`, `test_c7_email_verification_token_cannot_authenticate`, `test_c7_tokens_unusable_after_logout`, `test_c7_access_token_still_works` |
| Limitations | Revocation store is still in process memory (M-1, Batch 4) |

## Task 1.8 — Configuration guard (H-12)

| Field | Value |
| --- | --- |
| Problem | Default development secrets would be used in production silently |
| Files | `app/core/config.py` |
| Implementation | Outside development/test environments, startup fails if `SECRET_KEY` or `CSRF_SECRET_KEY` is a default or shorter than 32 characters, or `COOKIE_SECURE` is false |
| Tests | `test_h12_production_refuses_default_secrets`, `test_h12_production_accepts_real_secrets`, `test_h12_development_keeps_defaults` |

---

## Review of Batch 1 (performed 2026-11-10 before Batch 2)

Commits inspected: `da7c04a`, `c8210e3`. Findings:

| # | Finding | Status |
| --- | --- | --- |
| R1 | COD orders were still marked `paid` on selection (roadmap M15 behaviour) | Fixed in `5e9daa1` per owner decision |
| R2 | Dispute `refund_buyer` set the transaction and commission to `refunded` with no evidence of any refund, and changed order status without history | Fixed in `5e9daa1` (`refund_due`/`voided`, status history) |
| R3 | Payout eligibility did not require evidence that money was received; orders paid by the old unsigned webhook could be paid out once delivered | Fixed in `5e9daa1` (requires `payment_status = collected`) |
| R4 | `test_c1_unsigned_webhook…` accepted any of 400/401/403/501/503; two ownership tests accepted 403 or 404 | Tightened to the exact codes (501 / 404) |
| R5 | `test_c5_undelivered…` and `test_c5_cancelled…` now pass trivially for COD orders because no commission is created; the rule itself is covered by `test_platform_held_but_undelivered_funds_never_paid_out` and `test_c5_platform_held_funds_wait_for_dispute_window` | Documented |
| R6 | Concurrency tests (`test_c6…`, `test_h5_last_unit…`) interleave requests in one process; they failed before the fix and pass after, but cannot prove every schedule | Documented; the fix relies on a database-level conditional UPDATE |
| R7 | Integration schema is built from ORM metadata, not Alembic; migrations are verified by separate scripted runs | Open — add an Alembic-based CI step |
| R8 | Session revocation is still in process memory (M-1) | Open (Batch 4) |

---

## Task 2.0 — COD payment status separated from order status (owner decision D-2)

| Field | Value |
| --- | --- |
| Decision | COD orders stay unpaid until cash collection is explicitly recorded; order status and payment status are separate; never claim money moved without evidence |
| Files | `app/models/order.py` (`payment_method`, `payment_status`, `payment_collected_at`, `CodCollection`), `app/services/payment_service.py`, `app/services/order_service.py`, `app/services/settlement_service.py`, `app/services/dispute_service.py`, `app/schemas/order.py`, `app/api/v1/endpoints/orders.py`, migration `c3d4e5f6a7b8` |
| Implementation | Choosing COD → order `confirmed`, `payment_status=pending`, transaction `pending`, no commission. `POST /orders/{id}/cod-collection` (order's seller or admin; once; full total; after shipping; not in the future) writes `cod_collections`, sets `collected`, creates a `receivable` commission (seller holds the cash, so it is never paid out). Cancel → `voided` (or `refund_due` if collected). Dispute refund → `refund_due`/`voided`, never `refunded`. Payouts require `payment_status = collected` |
| Tests | `test_cod_payment_status.py` (10 tests) + updated C-5 tests |
| Migration | Additive columns/table + reversible data correction (old COD "paid" → `confirmed`/`pending`, their commissions → `voided`; old webhook-paid → `unverified`). Verified with legacy rows: upgrade, downgrade, re-upgrade |
| Commit | `5e9daa1` |
| Limitations | Collection is self-reported by the seller (or admin); courier evidence needs a real courier integration. Remittance (courier → seller, seller → PakFind commission) is not modelled |

## Task 2.1 — Category 500 errors and cycles (H-4)

| Field | Value |
| --- | --- |
| Files | `app/services/catalog_service.py`, `app/api/v1/endpoints/categories.py` |
| Implementation | Tree built in memory from one query (no async lazy loading); create/update return the node with its subtree; moving a category under itself or a descendant → 400 before saving; inactive branches hidden from the public tree; new `DELETE /categories/{id}` for unused categories (409 if it has children or products) |
| Tests | `test_h4_admin_category_crud_and_deep_tree`, `test_h4_category_cycles_rejected_and_not_saved`, `test_h4_inactive_branch_hidden_from_public_tree`, `test_h4_category_permissions_and_delete_rules` |
| Commit | `4f4c394` |

## Task 2.2 — Product deletion and variant integrity (H-6)

| Field | Value |
| --- | --- |
| Files | `app/services/product_service.py` |
| Implementation | Delete of a product with order history → hidden (inactive, unpublished, variants inactive, removed from carts); otherwise deleted. Variant updates reconciled by SKU: update in place, create new, delete unused, deactivate ordered |
| Tests | `test_h6_unordered_product_is_deleted`, `test_h6_ordered_product_is_hidden_not_deleted`, `test_h6_variant_update_by_sku_preserves_ordered_variants`, `test_h6_variant_sku_of_another_product_conflicts` |
| Commit | `4f4c394` |

## Task 2.3 — Default variants and inventory for simple products (H-5)

| Field | Value |
| --- | --- |
| Files | `app/models/product.py` (`is_default`), `app/schemas/product.py` (`stock_quantity`), `app/services/product_service.py` (`resolve_variant`), `cart_service.py`, `order_service.py`, `bargain_service.py`, migration `d5e6f7a8b9c0` |
| Implementation | A product created without variants gets one default variant (price = base price, stock = `stock_quantity`, default 0). Base-price changes update it. Cart lines and bargains always point at a concrete variant; products with real variants require a choice. `variants: []` reverts to a default variant |
| Tests | `test_h5_*` (6 tests) incl. concurrent last-unit test |
| Migration | Adds `is_default`; creates default variants (stock 0) for existing simple products and re-links carts/bargains. Verified with legacy rows: upgrade, downgrade (removes unused defaults, keeps ordered ones), re-upgrade |
| Commit | `4f4c394` |
| Limitations | Existing simple products start at stock 0 after migration; sellers must set real stock |

## Task 2.4 — Verified sellers only (H-7)

| Field | Value |
| --- | --- |
| Files | `product_service.py` (`seller_is_public`, `ensure_purchasable`, public product query), `search_service.py`, `endpoints/sellers.py`, `cart_service.py`, `order_service.py`, `bargain_service.py`, `enquiry_service.py`, legacy `tests/test_seller_api.py` (2 tests now use a verified seller) |
| Implementation | Search results and facets, public product pages, public storefronts, cart, checkout, bargaining and enquiries require `verification_status = verified`. Sellers still manage their own catalogue while pending |
| Tests | `test_h7_unverified_seller_products_are_not_public`, `test_h7_suspended_or_rejected_seller_blocked_at_checkout[suspended/rejected]` |
| Commit | `4f4c394` |

## Task 2.5 — Notifications (M-15, M-3)

| Field | Value |
| --- | --- |
| Files | `notification_service.py`, `order_service.py`, `payment_service.py`, `enquiry_service.py`, `bargain_service.py`, `settlement_service.py`, `document_service.py` |
| Implementation | `create_notification` adds to the caller's transaction (no commit). New in-app notifications: new order, COD confirmation, status changes, buyer cancellation, cash recorded, enquiry and replies, bargain offers/responses, payout approved (states that no money was sent), storefront verified/rejected/suspended |
| Tests | `test_m15_order_and_payment_notifications`, `test_m15_enquiry_bargain_and_verification_notifications`, `test_m15_notifications_are_private`, `test_m3_create_notification_does_not_commit` |
| Commit | `4f4c394` |
| Limitations | In-app only; no email/SMS/WhatsApp/push delivery |

---

## Batch 3 — owner decisions of 2026-11-10 (commit `18f8f6f`)

### Adjustments to Batch 1/2 caused by the decisions

| Earlier behaviour | Change |
| --- | --- |
| Uncovered delivery area → order with fee 0 (H-9) | Rejected (400); nothing is created |
| Zone match used `ILIKE` with user input (M-13) | Exact match after trim + lower-case; wildcards no longer match |
| Per-zone `is_pickup_available` (default true) | Deprecated and ignored; pickup is a storefront setting, off by default |
| Seller could set `delivered` (C-4 machine) | Refused; only buyer code or audited admin override |
| COD cash recordable when `shipped` | Only after a confirmed delivery; `cod_collections.delivery_confirmation_id` links it |
| Dispute refund cancelled any commission | A commission already `paid_to_platform` is left as paid (credit-back not modelled) |

### Task 3.1 — Delivery coverage and pickup (D-8)

| Field | Value |
| --- | --- |
| Files | `models/seller.py`, `models/order.py`, `schemas/seller.py`, `schemas/order.py`, `services/seller_service.py`, `services/order_service.py`, migration `e1a2b3c4d5e6` |
| Implementation | `CheckoutRequest.fulfilment_method` = `delivery` (default; city/area/address required and must match a zone of every seller in the cart) or `pickup` (every seller must have `pickup_enabled` with a pickup address of ≥10 characters; fee 0 because nothing is delivered; shipping fields stored as null). Onboarding/updates reject pickup without an address and duplicate city/area zones |
| Tests | `test_d8_*` (7) |
| API change | New optional `fulfilment_method`; `shipping_*` optional for pickup; seller profile adds `pickup_enabled`, `pickup_address`, `pickup_instructions`; order response adds `fulfilment_method` |

### Task 3.2 — Buyer-confirmed delivery (delivery proof decision)

| Field | Value |
| --- | --- |
| Files | `models/delivery.py`, `services/delivery_service.py`, `services/order_service.py`, `endpoints/orders.py`, `endpoints/admin.py`, `core/config.py`, migration `f2b3c4d5e6f7` |
| Implementation | `POST /orders/{id}/delivery-otp` (buyer only, order `shipped`): 6-digit code returned once; HMAC-SHA256 stored; earlier codes revoked; expiry `DELIVERY_OTP_TTL_MINUTES` (default 1440). `POST /orders/{id}/confirm-delivery` (order's seller only): constant-time compare; wrong code counts; blocked after `DELIVERY_OTP_MAX_ATTEMPTS` (5); success marks code used, writes `delivery_confirmations` (method `buyer_otp`) and status history. `POST /admin/orders/{id}/delivery-override` (admin, reason ≥10 chars): method `admin_override`, reason stored; also attaches evidence to legacy delivered orders without changing status; second override 409 |
| Tests | `test_otp_*` (8), `test_admin_override_is_audited`, `test_legacy_delivered_order_needs_confirmation_before_cash`, `test_pickup_order_uses_the_same_code` |
| Limitations | No SMS: the buyer reads the code in the app. Pickup uses status `shipped` to mean "ready for pickup" |

### Task 3.3 — COD commission receivables (D-1)

| Field | Value |
| --- | --- |
| Files | `models/settlement.py` (`CommissionPayment`, `PlatformCommission.commission_payment_id`), `schemas/settlement.py`, `services/commission_service.py`, `endpoints/settlements.py`, `endpoints/admin.py`, migration `a3c4d5e6f7a8` |
| Implementation | Ledger (accruals as debits, verified payments as credits, running balance; disputed amounts shown on hold) and period statements (≤366 days) for the seller and for admins. Seller or admin records a payment (method, reference, paid_on not in future, amount = sum of listed receivables, no double claims). Only `POST /admin/commission/payments/{id}/review` changes anything: `verified` → `paid_to_platform`; `rejected` → receivables released; claimed ids kept on the payment for audit. Disputed commissions block verification |
| Tests | `test_d1_*` (5) |
| Limitations | Evidence is a text reference; no file upload yet (question open). No automatic reminders/period close |

### Task 3.4 — Zero-stock inventory review

| Field | Value |
| --- | --- |
| Files | `endpoints/products.py`, migration `c5e6f7a8b9c1` |
| Implementation | `GET /products/me/inventory-review` lists active products with no purchasable stock. Data migration sends one in-app "Review your inventory" notification per affected seller; no stock is changed |
| Tests | `test_inventory_review_lists_unpurchasable_products`; migration data verified by `scripts/check_migration_batch3.sh` |

### Task 3.5 — External brand listings (D-5, D-7)

| Field | Value |
| --- | --- |
| Files | `models/brand_listing.py`, `models/catalog.py` (`managed_by_user_id`), `schemas/brand_listing.py`, `services/brand_listing_service.py`, `endpoints/brand_listings.py`, `endpoints/admin.py`, `schemas/search.py`, `router.py`, migration `b4d5e6f7a8b9` |
| Implementation | Separate `brand_listings` table: admin-only create/update; brand must be active and verified; `external_url` must be https on the official domain or a subdomain (no userinfo, no non-443 port); `source_type` ∈ official_website / official_catalogue / brand_provided / authorized_feed (DB check constraint) with `source_reference`; `last_verified_at` set on create and only on explicit `mark_verified`. Public search/detail only for active listings of verified brands; `GET /brand-listings/{id}/visit` re-validates the URL, records an anonymous click and returns 302. Cart/bargain/enquiry/checkout reference `products` only, so brand listings cannot enter them |
| Tests | `test_brand_listing_*` (4), `test_local_search_results_are_labelled` |
| Limitations | No brand self-service yet (`managed_by_user_id` reserved). Local sellers can still tag a product with a brand (question open) |

---

## Batch 4 — Security, financial integrity and hardening (2026-11-10)

Commits: `f359e03` (security, D-OTP, D-Brand, D-Refund, D-Commission Evidence), `f3c72ac` (M-8 drift, CI, pagination, image URLs, admin CLI, pinned dependencies).

### Batch 3 review findings (fixed here)

| # | Finding | Fix |
| --- | --- | --- |
| R9 | Delivery code available at `shipped` | New statuses `out_for_delivery` / `ready_for_pickup`; code only from those (D-OTP) |
| R10 | Any seller could tag any active brand | Verified sellers only, active **and** verified brands only (D-Brand) |
| R11 | No general audit log | `audit_logs` table and admin listing |
| R12 | No admin view of code issuance | `GET /admin/orders/{id}/delivery-otps` (never shows codes) |
| R13 | `test_otp_new_code_revokes_old` skipped its check when two codes matched | Resends until different, then always asserts |
| R14 | No partial refunds or commission credit | D-Refund implementation below |

### Task 4.1 — Persistent sessions (M-1, H-8)

| Field | Value |
| --- | --- |
| Files | `models/auth.py`, `models/user.py` (`session_version`), `services/session_service.py` (rewritten), `api/deps.py`, `endpoints/auth.py`, `core/security.py` (`sv` claim), `services/auth_service.py`, migration `d6f7a8b9c1d2` |
| Implementation | Logout stores the access `jti` in `revoked_tokens` and revokes the refresh row. Every refresh token is recorded in `refresh_tokens`; `POST /auth/refresh` (cookie + CSRF header, or JSON body) rotates it once under a row lock; a spent token presented again bumps `users.session_version` and revokes every refresh token of the user. Tokens carry `sv`; a mismatch is rejected. Password reset tokens carry `sv` and therefore work once; reset ends all sessions. Reset request no longer generates an undelivered token and says email is not enabled |
| Tests | `test_m1_*` (3, incl. a fresh app instance), `test_h8_*` (8, incl. concurrent refresh) |
| Limitations | Two tabs refreshing with the same token at the same moment are treated as reuse and logged out (standard rotation trade-off). No email delivery (D-9), so password reset is not usable by end users yet. Expired rows are pruned only by `session_service.prune_expired` (no scheduler) |

### Task 4.2 — Rate limiting and HTTP hardening (H-11, M-4, M-12, L-1, L-3, L-7)

| Field | Value |
| --- | --- |
| Files | `services/rate_limit_service.py`, `core/config.py`, `core/middleware.py`, `main.py`, `endpoints/health.py`, `core/database.py`, `schemas/auth.py` |
| Implementation | Fixed windows in `rate_limit_buckets` via one atomic upsert: login per IP (30/5 min) and failed logins per account (10/15 min, email hashed), register per IP (10/h), reset per IP (5/h) and per account (3/h), refresh per IP (60/min), product reports per user (20/day). 429 + `Retry-After`. `X-Forwarded-For` only with `TRUST_PROXY_HEADERS`. CORS only for `CORS_ORIGINS` (exact). Outside development startup refuses `*` CORS and disabled rate limits. Security headers, `X-Request-ID`, access log without query/body, generic 500 with request id, `/health/ready` checks the DB, API docs off outside development unless `ENABLE_API_DOCS`. `SQL_ECHO` replaces echo-in-development. Passwords over 72 bytes rejected (no silent bcrypt truncation). Health responses no longer include the environment |
| Tests | `test_h11_*` (5, incl. concurrent attempts sharing one counter), `test_m12_*` (4), `test_m4_cors_*`, `test_production_config_*`, `test_l3_*` |
| Limitations | Per-process limits are shared through PostgreSQL (one extra write per limited request). Behind a proxy `TRUST_PROXY_HEADERS` must be set correctly or all clients share one IP bucket |

### Task 4.3 — Audit log and admin controls (M-7, L-4, L-5)

| Field | Value |
| --- | --- |
| Files | `models/audit.py`, `services/audit_service.py`, `schemas/admin.py`, `endpoints/admin.py`, `endpoints/categories.py`, `endpoints/brands.py`, `endpoints/disputes.py`, `endpoints/settlements.py`, `services/storage_service.py` |
| Implementation | Audit rows written in the same transaction as: seller verification, payout batch, dispute resolution, delivery override, commission payment record/review, brand listing create/update, category/brand create/update/delete, user status change, OTP issue/reissue, product report review, refund approval/payment, seller document and evidence downloads. `PATCH /admin/users/{id}/status` (reason required, not self) suspends and ends sessions. `GET /admin/audit-logs` (admin only, filters, paginated). Duplicate admin aliases are marked deprecated and delegate to the `/admin` handlers. Download names are sanitised; no raw filename in headers |
| Tests | `test_m7_*` (4) |
| Limitations | Audit rows are append-only by convention (no DB trigger preventing updates by a DB superuser) |

### Task 4.4 — D-OTP: out_for_delivery trigger

| Field | Value |
| --- | --- |
| Files | `services/order_service.py`, `services/delivery_service.py`, `models/delivery.py`, `schemas/order.py`, `endpoints/orders.py`, `endpoints/admin.py`, `services/dispute_service.py`, migration `e7a8b9c1d2e3` |
| Implementation | Delivery: `processing → shipped → out_for_delivery → delivered`; pickup: `processing → ready_for_pickup → delivered`. Code issued only to the buyer in those two states, valid 24 h; resend revokes the previous code (`revoked_reason=resend`). After 5 wrong entries the code is blocked (`max_attempts`) and the buyer cannot self-issue until `POST /admin/orders/{id}/delivery-otp/reissue` (reason, audited, admin never sees a code). Expired codes are refused and marked `expired`. Every issue is an audit row; `issue_reason` = initial / buyer_resend / after_admin_reissue. Migration revokes codes issued under the old trigger (`trigger_changed`) |
| Tests | `test_dotp_*` (13, incl. concurrent wrong and correct confirmations) |
| Assumptions to confirm | `ready_for_pickup` is the pickup equivalent of `out_for_delivery`; a blocked code needs an admin reissue (otherwise the 5-attempt block could be bypassed by resending) |

### Task 4.5 — D-Brand: brand tags and counterfeit reports

| Field | Value |
| --- | --- |
| Files | `services/product_service.py` (`ensure_brand_tag_allowed`), `schemas/product.py`, `schemas/search.py`, `services/search_service.py`, `models/report.py`, `schemas/report.py`, `services/report_service.py`, `endpoints/products.py`, `endpoints/admin.py` |
| Implementation | Tagging requires a verified seller and an active, verified brand. Product responses include `seller` (name, slug, city, verification) and `brand_tag` with `relationship=independent_reseller` and a disclaimer naming the seller and saying it is not an official store; search results carry the same fields. `POST /products/{id}/reports` (signed in, not the owner, one open report per user per product). Admin queue and review: `dismiss`, `remove_brand_tag` or `unpublish` (note required; product never deleted; seller notified; audited) |
| Tests | `test_dbrand_*` (5) |
| Limitations | Existing products tagged with unverified brands before this change keep their tag until edited or reported |

### Task 4.6 — D-Refund: refunds and commission credits (H-3)

| Field | Value |
| --- | --- |
| Files | `models/refund.py`, `services/refund_service.py`, `services/dispute_service.py`, `services/commission_service.py`, `schemas/dispute.py`, `schemas/settlement.py`, `endpoints/admin.py`, `endpoints/orders.py`, migration `f8b9c1d2e3f4` |
| Rules | Refunds only for collected money. Full (`refund_buyer`): whole order total; order cancelled; payment `refund_due`. Partial (`partial_refund`, COD only): 0 < amount < order total; order stays delivered; payment `partial_refund_due`. Refund is `due` until an admin records method, reference and date (`POST /admin/refunds/{id}/record-payment`) → `paid`, payment `refunded` / `partially_refunded`. Commission after refund = 5% × (subtotal − refunded), floored at 0; the difference to what was charged becomes a `commission_adjustments` credit. Unpaid commission on a full refund is cancelled (no credit). Original commission and payment rows are never changed by a refund. Credits offset future commission: a payment may use `apply_credit_paisa`; the credit is reserved (`pending`), consumed when verified (`applied`) or `released` on rejection. Dispute resolution locks the dispute, order and commission rows |
| Tests | `test_full_refund_*` (3), `test_partial_refund_*` (4), `test_refund_payment_*`, `test_credit_*` (2), `test_concurrent_payments_cannot_spend_the_same_credit`, `test_dispute_resolution_is_not_applied_twice_concurrently`, `test_statement_includes_credits` |
| Assumptions to confirm | Partial-refund commission formula above (refund amount reduces the commissionable subtotal, even if part of it is the delivery fee). Who pays the buyer (seller or PakFind) is not modelled; the refund only records that it was paid |
| Limitations | Orders already `refund_due` before this migration have no Refund row; the check script lists them for manual review. Online-payment refunds are not possible (no provider) |

### Task 4.7 — D-Commission Evidence and upload hardening (M-2)

| Field | Value |
| --- | --- |
| Files | `models/refund.py` (`CommissionPaymentAttachment`), `services/commission_service.py`, `services/storage_service.py`, `services/document_service.py`, `endpoints/settlements.py`, `endpoints/admin.py` |
| Implementation | Reference already required (min 3 chars, whitespace-only rejected). Optional attachments: JPEG/PNG/PDF detected from magic bytes and must match the declared type, ≤5 MB read in chunks (stops at the limit), ≤3 per payment, only while `submitted`, stored under `storage/commission_evidence` (outside any web root, gitignored), SHA-256 recorded. Download only via `GET /admin/commission/payments/{id}/attachments/{aid}`: admin role, audited, `Cache-Control: no-store`. Sellers see metadata only. Seller documents use the same streamed read and magic-byte check |
| Tests | `test_evidence_*` (3) |
| Limitations | No antivirus scanning; magic bytes prove the format family, not that the file is harmless. Local disk storage only (backups/replication are an operations task) |

### Task 4.8 — Migration drift and CI (M-8, R7)

| Field | Value |
| --- | --- |
| Files | migration `a9c1d2e3f4a5`, `alembic/env.py` (`include_object`), `.github/workflows/backend-ci.yml`, `scripts/check_migration_batch4.sh` |
| Implementation | Drops 13 redundant unique constraints, each only after confirming the matching unique `ix_*` index exists (uniqueness unchanged; downgrade recreates them). The migration-only GIN index `ix_products_fts_gin` is excluded from autogenerate. `alembic check` now reports no drift. CI: Postgres 16 service, ruff, upgrade → downgrade base → upgrade, `alembic check`, all four migration data scripts, full pytest with `STRICT_DB=1`, pip-audit (report only) |
| Evidence | Local: `alembic check` → "No new upgrade operations detected"; duplicate email insert still rejected by `ix_users_email` |
| Limitations | The workflow has not run on GitHub yet in this session; its first run will be its real test |

### Task 4.9 — Remaining hardening (M-6, M-9, M-11, M-14, L-2, L-6)

| Issue | Change | Test |
| --- | --- | --- |
| M-6 | `limit` (1–200, default 50) / `offset` on order, bargain, enquiry, dispute, product, settlement lists | `test_m6_lists_are_bounded_and_paginated` |
| M-9 | Exact pins in `requirements.txt`; `requirements-dev.txt`; pip-audit in CI | pip-audit run locally (see Testing Report) |
| M-11 | `python -m app.cli seed-roles` / `create-admin` (password from env or prompt, idempotent, audited) | `test_m11_cli_bootstraps_admin_and_is_idempotent` |
| M-14 | Product image URLs must be absolute https without credentials or whitespace | `test_m14_image_urls_must_be_https` |
| L-2 | Unused imports/variables removed; `ruff --select F,E9` clean on app and tests | ruff |
| L-6 | Legacy mocks used `AsyncMock` for synchronous `Session.add`; fixed, no warnings | legacy suite |

---

## Batch 5 — Discovery, bargaining rules, privacy, reviews (2026-11-10)

Commit: `8dd0536`. Migration `b1d2e3f4a5b6` (checked with `scripts/check_migration_batch5.sh`).

### Task 5.1 — Full-text search (M-5, roadmap M11)

| Field | Value |
| --- | --- |
| Files | `models/product.py` (`search_vector`), `services/search_service.py`, `schemas/search.py`, `endpoints/search.py` |
| Before | `LIKE '%term%'` on title/description with unescaped user input (`%`, `_` acted as wildcards); the GIN index `ix_products_fts_gin` ('english') was never used; `sort_by=relevance` silently sorted by newest; category filter ignored sub-categories |
| Implementation | Generated `tsvector` column (title weight A, description weight B, `simple` configuration so Urdu/Roman Urdu words match as written) with a GIN index; the unused English index is dropped. Query text is reduced to word tokens (max 8) and turned into a prefix AND query (`lawn:* & suit:*`) — tsquery operators typed by users cannot change the query. Category/brand names matched with escaped `LIKE`. `relevance` orders by `ts_rank_cd`. Category filter includes all sub-categories. New filters `in_stock_only`, `bargaining_only`. `query` ≤ 200 chars, `page` ≤ 500. Stable ordering (id tie-break) |
| Tests | `test_m5_*` (4) |
| Limitations | No spelling tolerance (trigram) and no Urdu-script normalisation; vector/AI search not implemented (D-12) |

### Task 5.2 — Bargaining rules (M-16, roadmap M13)

| Field | Value |
| --- | --- |
| Files | `models/product.py` (`bargaining_enabled`, `ProductVariant.min_bargain_price_paisa`), `models/bargain.py` (unique partial index), `services/bargain_service.py`, `services/product_service.py`, `schemas/product.py`, `endpoints/bargains.py`, `endpoints/products.py` |
| Implementation | Sellers set a private minimum per variant (or top-level for simple products; 0 removes it). It must stay below the price (also when the price is lowered later). Buyer offers and buyer counter-offers below it are refused automatically without revealing the value. Sellers can switch bargaining off per product. Seller-facing product endpoints return `SellerProductResponse` (with the minimum); public endpoints never include it. Responses lock the session row (`FOR UPDATE`) so simultaneous accept/reject cannot both apply. Sessions past 24 h are marked `expired` when lists or new offers touch them (no scheduler needed). One open session per buyer and variant is enforced by a unique partial index. New offers are rate limited (30/day per buyer) to limit probing for the minimum |
| Tests | `test_m16_*` (3), `test_bargain_*` (4, incl. two concurrency tests) |

### Task 5.3 — Contact privacy (M-10, roadmap G) — reversible defaults

| Field | Value |
| --- | --- |
| Files | `services/privacy_service.py`, `services/enquiry_service.py`, `services/bargain_service.py`, `endpoints/orders.py`, `schemas/order.py`, `schemas/seller.py`, `core/config.py` |
| Implementation | Phone numbers (10+ digits with separators), e-mail addresses (incl. `[at]`/`[dot]` forms) and links (http, www, wa.me, t.me…) in enquiry subjects/messages, bargaining notes and review texts are replaced by `[contact removed]` (`ENQUIRY_MASK_CONTACT_DETAILS`). Prices and short numbers are untouched. Sellers see the buyer's phone/address only from confirmation until handover and for `BUYER_CONTACT_VISIBLE_DAYS_AFTER_DELIVERY` (7) days after delivery; otherwise the phone is masked (`*********67`), the address omitted and `buyer_contact_hidden=true`. Buyers and admins always see full data. Public seller profiles add a `whatsapp_url` (wa.me click-to-chat) built from the business phone, as the roadmap specifies. Enquiries rate limited (30/day per buyer) |
| Tests | `test_enquiry_contact_details_are_masked`, `test_seller_sees_buyer_contact_only_while_needed`, `test_public_seller_profile_whatsapp_link` |
| Limitations | Pattern-based masking can be evaded (e.g. numbers written as words). D-11 still open; both settings are configurable |

### Task 5.4 — Reviews and ratings (new)

| Field | Value |
| --- | --- |
| Files | `models/review.py`, `schemas/review.py`, `services/review_service.py`, `endpoints/reviews.py`, `endpoints/admin.py`, `endpoints/products.py`, `endpoints/sellers.py` |
| Rules | Buyer of a delivered order only, one review per order line (unique), rating 1–5 + optional text (contact details masked); author may edit; seller may reply once; anyone signed in except the author may report (one open report per user); admin dismisses or hides; admin can hide/restore directly with a note. Hidden reviews are kept but leave public lists and averages. Public views never show the reviewer. Product detail and seller profile show `rating_average`/`rating_count`; summaries include the 1–5 distribution. Reviews of non-public sellers are not listed. Audited moderation; notifications to seller (new review) and buyer (reply) |
| Tests | `test_reviews_*` (2), `test_review_reports_and_moderation` |
| Limitations | No review photos; no time limit for writing a review (reversible default) |

### Evidence

New Batch 5 tests against the previous commit `f4c52c0`: 16 failed, 1 passed (`test_reviews_of_unverified_seller_are_not_public` passes there only because the review endpoints did not exist and returned 404).

---

## Batch 6 — E-mail delivery, experimental code audit, error format (2026-11-10)

Commit: `b50387c`. Migration `c2e3f4a5b6c7` (new table `email_outbox` only).

### Audit of the owner's experimental local code (branch `backup/local-2026-11-10`, `2b7889d`)

The three files match recommendations 1, 3 and 4 of the earlier Antigravity report ("S3 storage", "SMTP provider", "Redis"). They were never wired in and could not run as written.

| Experimental change | Problems found | Decision |
| --- | --- | --- |
| `auth_service.send_email` (SMTP via env vars) | Used `EmailMessage`, `smtplib` and `logger` without importing/defining them; never called; would block the event loop | **Genuinely needed** (roadmap M5: e-mail verification and password reset cannot work without delivery). Re-implemented properly as `email_service` (below) with stdlib only |
| `session_service`: `import redis` | Unconditional import of a package not in requirements → app fails to start where it is not installed; nothing used it | **Not needed now.** Revocation, refresh rotation and rate limits already use PostgreSQL (Batch 4) and work across workers. Redis would add infrastructure without a current requirement. Revisit only for very high traffic or a task queue |
| `storage_service`: optional boto3 S3/MinIO client | Client factory never used by any upload/download; no tests; boto3 not in requirements | **Depends on hosting (owner decision Q11).** Local private storage works on a server with a persistent disk. On hosts with ephemeral disks (many PaaS) uploaded documents would be lost on redeploy, so S3-compatible storage would then be required. Integration points are `storage_service.save_*` / `get_*_path`. Not implemented now to avoid an untested dependency and a fake integration |

### Task 6.1 — Transactional e-mail (D-9 boundary)

| Field | Value |
| --- | --- |
| Files | `models/email.py`, `services/email_service.py`, `endpoints/auth.py`, `core/config.py`, `core/database.py` (`get_session_factory`), `cli.py` (`send-emails`, `prune`), `.env.example` |
| Implementation | Outbox row written in the same transaction as the event; delivered after the response by a background task using its own session; `FOR UPDATE SKIP LOCKED` so several workers never send twice; retries with exponential back-off up to `EMAIL_MAX_ATTEMPTS`, then `failed`; message bodies (which contain one-time links) are wiped once delivered or failed. Backends: `smtp` (any provider; STARTTLS or SSL; credentials from env), `console` (development only; logs the e-mail; status `logged`), `disabled`. Registration sends a verification link; `POST /auth/resend-verification` (rate limited, 409 when verified); password reset sends a single-use 30-minute link only to active accounts, with the same response for unknown addresses. Without a delivery channel no reset token is generated and the response says e-mail is not enabled. Production startup refuses `console`, incomplete SMTP settings, `SMTP_SECURITY=none` and a non-https `FRONTEND_BASE_URL` |
| Tests | `tests/integration/test_batch6_platform.py` — 8 e-mail tests against a **real SMTP server on localhost** (aiosmtpd): verification link works end to end, reset link works once and ends sessions, suspended accounts get nothing, outage → pending with error → delivered by a later retry, give-up after max attempts, disabled backend creates no token, resend rules, production settings |
| Limitations | No real provider configured (owner must choose and supply SMTP credentials: Q12). Retries of pending mail need `python -m app.cli send-emails` scheduled (cron/platform job). Registration still answers "Email already registered" (account enumeration; common trade-off, unchanged) |

### Task 6.2 — Consistent error responses

| Field | Value |
| --- | --- |
| Files | `main.py`, `core/middleware.py` |
| Implementation | Every error body is `{"detail": ..., "error": "<code>", "request_id": "..."}` with codes `bad_request`, `unauthenticated`, `forbidden`, `not_found`, `conflict`, `validation_error`, `rate_limited`, `internal_error`, … `detail` keeps its previous content, so existing clients keep working. Validation errors no longer echo submitted values (passwords/tokens) back. The CSRF rejection uses the same shape |
| Tests | `test_errors_have_a_consistent_shape`, `test_csrf_error_has_the_same_shape` |

### Task 6.3 — Legacy refund records

`POST /admin/orders/{id}/legacy-refund` (admin, reason, audited) creates the missing `due` refund for orders that the pre-Batch-4 code left in `refund_due` without a refund row (listed by `check_migration_batch4.sh`). Test: `test_legacy_refund_due_order_gets_a_refund_record`.

### Other

- Production-settings tests from Batches 1 and 4 now also pass `EMAIL_BACKEND` and an https `FRONTEND_BASE_URL` (intended stricter startup check).
- `requirements-dev.txt` adds `aiosmtpd==1.4.6` (test-only SMTP server).

---

## Batch 7 — API completeness for the frontend, account management, input bounds (2026-11-10)

Commit: `f453658`. No migration.

An inventory of all 119 routes (method, path, required role) was generated from the application and compared with what a buyer, seller and admin client needs. Gaps found and closed:

| Gap | Change | Test |
| --- | --- | --- |
| No single-order, bargain, enquiry or dispute detail endpoint | `GET /orders/{id}` (buyer/seller/admin; seller view privacy-masked), `GET /bargains/{id}`, `GET /enquiries/{id}` (participants), `GET /disputes/{id}` (participants + admin); others get 404 | `test_order_detail_visibility_and_privacy`, `test_bargain_enquiry_dispute_details_are_participant_only` |
| Cart quantity could not be changed | `PATCH /cart/{item_id}` (stock checked, bargained line stays 1 unit, owner only) | `test_cart_quantity_update_respects_stock_and_owner`, `test_bargained_cart_line_stays_single_unit` |
| No storefront product listing | `seller_slug` filter on `/search/products` | `test_search_by_storefront` |
| Users could not edit their profile or change their password | `PATCH /auth/me` (name, phone); `POST /auth/change-password` (current password required, wrong attempts share the login-failure limit, ends all other sessions, returns fresh cookies) | `test_profile_update_and_change_password`, `test_change_password_wrong_attempts_are_limited` |
| Admins could not browse users, orders or all storefronts | `GET /admin/users` (escaped search, role, status), `GET /admin/orders` (status, payment status, seller, buyer, order number), `GET /admin/sellers` (verification status); all paginated, admin only | `test_admin_browsing_endpoints` |
| Unbounded money, stock and quantity inputs could overflow BIGINT/INTEGER and return HTTP 500 | `schemas/limits.py`: money ≤ PKR 1 billion, stock ≤ 1,000,000, cart quantity per request ≤ 100; applied to every money/stock/quantity field and to search query parameters | `test_money_and_quantity_bounds_return_422_not_500` |

`test_c3_bargain_price_limited_to_one_unit` (Batch 1) now checks the one-unit rule with quantity 2 (still 400) and quantity 1000 separately (now 422 from the new bound).

## Batch 8 — Full backend audit, API documentation, completion report (2026-11-10)

Commit: `fc7d576`. Migration `d3f4a5b6c7d8` (indexes only; no data change).

### Audit method

1. Every model compared with the database (`alembic check`: no drift) and every foreign key checked for a supporting index.
2. Every route (129 operations) listed with its access dependency and compared with buyer, seller and admin screens (`scripts/export_api_docs.py`).
3. `ruff --select F,E9` plus a search for functions without callers; each candidate was checked for callers in app, tests and scripts before removal.
4. Live run of `uvicorn` against a freshly migrated database: health, readiness, docs, register, login, search, e-mail log output.
5. `pip-audit` on the pinned requirements.

### Findings and changes

| Finding | Change | Evidence |
| --- | --- | --- |
| Five foreign keys used in lookups had no index (`order_items.product_id`, `order_items.variant_id`, `cart_items.variant_id`, `cart_items.bargain_session_id`, `user_roles.role_id`) | `index=True` on the models + migration `d3f4a5b6c7d8` (reversible) | `test_foreign_key_lookups_are_indexed`; `alembic check` clean |
| INFO-level logs (access log, console e-mails) were silently dropped under uvicorn because no handler was configured for the `pakfind`/`app` loggers | `app/core/logging.py` `configure_logging()`; level from `LOG_LEVEL` (default `INFO`) | Live run shows access lines and the console verification e-mail |
| A frontend on a different subdomain cannot read the API host's `csrf_token` cookie | Login, refresh and change-password also return the CSRF value in the `X-CSRF-Token` response header (exposed through CORS) | `test_login_returns_csrf_token_header_matching_cookie` |
| Dead code: `auth_service.verify_password_reset_token` (superseded by the session-versioned reset in Batch 4), `cart_service.clear_user_cart` (checkout clears lines itself), unused `NewType`s and `SecurityContext` in `core/security.py` | Removed after confirming no callers | Full suite |
| Seller document limit hard-coded in `storage_service` | Uses `settings.MAX_SELLER_DOCUMENT_BYTES` | Full suite |
| `/search/sync-embeddings` described as embedding synchronisation although no model is integrated | Description states that only the text chunk is stored and `vector_data` stays empty (D-12) | API reference |
| No way to create starting categories/brands on a new database | `python -m app.cli seed-catalog` (roles, 10 categories, 6 brands; idempotent; brands are created unverified so they cannot be tagged until an admin verifies them) | Run twice on a fresh DB: second run creates nothing |
| Missing developer and integration documentation | `README.md`, `docs/API_REFERENCE.md`, `docs/openapi.json`, `docs/FRONTEND_INTEGRATION.md`, `docs/DEPLOYMENT.md`, `BACKEND_COMPLETION_REPORT.md` | — |

### Not changed (recorded)

- `python-jose` 3.5.0 and `ecdsa` 0.19.2 still have advisories with no fixed release (`pip-audit`); replacing python-jose with PyJWT is owner question Q9.
- Account enumeration on `POST /auth/register` (an existing e-mail returns 400) is kept: hiding it needs an e-mail-first sign-up flow, a product decision.

## Batch 9 — Verification codes, SMS provider, comparison, admin console (2026-11-11)

Migration `e4a5b6c7d8e9` (new tables `verification_codes`, `sms_messages`; column `users.is_phone_verified`, default false; no data changed).

Requested by the owner's "Master backend finalization & frontend" prompt (section C: e-mail and SMS codes; section B: phone verification, comparison; Phase 5: admin statistics).

| Need | Change | Tests (`test_batch9_verification.py`) |
| --- | --- | --- |
| E-mail verification by code (was: e-mailed link) | Registration e-mails a 6-digit code. `POST /auth/email/send-code` (public, same answer for unknown addresses), `POST /auth/email/verify-code`. The old link endpoint `/auth/verify-email` still works for links already sent | code single-use, only hash stored, wrong-attempt counter, expiry, 5-attempt block, new code invalidates old, cooldown, hourly limit, no account discovery |
| Password reset by code | `POST /auth/password/forgot`, `/auth/password/verify-code` (does not use up the code), `/auth/password/reset` (ends all sessions; marks the e-mail verified). Not sent when e-mail delivery is disabled | `test_password_reset_with_code`, `test_password_reset_code_not_sent_without_email_delivery` |
| Phone verification by SMS | `users.is_phone_verified`; Pakistani mobile numbers validated and stored as `+923XXXXXXXXX`; `POST /auth/phone/send-code`, `/auth/phone/verify-code` (signed in). Changing the number removes the verification. Code bound to the number it was sent to | `test_phone_*` |
| SMS provider | `sms_service`: `twilio` (REST API, basic auth; counts as sent only on HTTP 201 with a message SID = *accepted by the provider*, not a delivery receipt), `console` (development log), `disabled` (503). Every attempt logged in `sms_messages` with masked number, no body. Provider refusal → 502 and the code is cancelled. Production refuses `console` and incomplete Twilio settings | Twilio client tested against a local HTTP server answering like Twilio (real Twilio needs the owner's credentials) |
| Honest delivery wording | Code responses carry `delivery`: `queued` (e-mail stored for SMTP), `accepted` (SMS provider accepted), `logged` (development), `not_sent` | asserted in tests |
| Product comparison | `GET /products/compare?ids=..` (2–4 public products: price range, stock, rating, seller, category; never the private bargaining minimum) | `test_compare_products` |
| Admin dashboard data | `GET /admin/summary` (counts of real rows only: users by role, sellers by status, products, orders by status/payment status, orders per day for 14 days, COD collected, open disputes/reports, refunds due, commission outstanding, payments to review); `GET /admin/products` + `PATCH /admin/products/{id}/status` (reason required, audited); `GET /admin/brand-listings` (incl. inactive); `GET /admin/categories` (incl. inactive, with product counts) | `test_admin_summary_counts_real_rows`, `test_admin_product_moderation_is_audited`, `test_admin_categories_include_inactive` |
| Development sample data | `python -m app.cli seed-demo`: one storefront "PakFind Demo Store (sample data)" with 12 products whose descriptions start "Sample listing for development…"; refuses outside development; idempotent | `test_demo_seed_is_labelled_idempotent_and_development_only` |

Changed existing tests (intended behaviour change): Batch 6 e-mail tests now read the code instead of a link; the resend test checks the new cooldown; production-settings tests set `SMS_BACKEND=disabled`.

Limitations: no SMS or e-mail was sent to a real phone or mailbox (no provider credentials). Twilio "accepted" is not a delivery receipt; delivery status callbacks are not implemented. Existing users' phone numbers are not re-formatted by the migration; they are validated when a code is requested.
