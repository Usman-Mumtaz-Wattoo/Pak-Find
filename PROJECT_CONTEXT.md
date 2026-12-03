# PakFind — Project Context

> **Persistent Project Memory** — Always read this file together with `FEATURE_STATUS.md` and `DEVELOPMENT_LOG.md` before continuing development.
> **2026-12-04 revamp:** palette, fonts, home page, navigation, Advisor guest mode and image-search fixes are described in `REVAMP_REPORT_2026-12-04.md`, which supersedes the palette and font notes in section 3 and 6 below.
> **Last Verified:** 2026-12-01 (Branch `feat/luxury-frontend-rebuild`, HEAD `e89f7ec`)

---

## 1. Product Vision & Mission

**PakFind** is a Pakistan-focused AI-powered product discovery, verification, price comparison, bargaining, and multi-vendor online shopping platform.

**Core Vision:** `Find → Compare → Discover → Negotiate → Buy → Track` (and `Find → Verify → Buy → Track`)

PakFind brings together:
1. **Local Pakistani shops** (e.g., Lahore markets such as Barkat Market, Gulberg, Ichhra, etc. that lack their own websites) by giving them verified digital storefronts, product/variant/stock catalogs, delivery zones, pickup options, customer Q&A, bargaining, and order management.
2. **Official Pakistani & international brands** (e.g., Khaadi, Sapphire, Ethnic) via verified official brand listings that link out to the brand's genuine website (`external_brand_site` / `Visit Website`), without fabricating partnerships or live scraped feeds.

### Non-Negotiable Truthfulness & Safety Rules
- **Never fabricate** products, sellers, prices, stock, availability confirmations, reviews, courier tracking numbers, or payment confirmations.
- Distinguish clearly between: `verified_price` / `seller_reported` / `external_price` / `unavailable`, and between `recently_confirmed`, `confirmed_unavailable`, `unconfirmed`, and `outdated` stock.
- Never simulate successful online payments when gateways are unconfigured. Cash on Delivery (COD) is the only active payment method.
- Keep buyer-seller communication inside PakFind with contact masking (`[contact removed]` on phone numbers, emails, links) and post-delivery contact privacy.
- Money is always represented as integer **paisa** (`100 paisa = Rs 1`). Delivery fees remain separate from negotiated product prices.

---

## 2. Core Features & Business Logic

1. **Multi-Modal Product Discovery & Smart Search**
   - Natural-language + Roman Urdu search parsing (e.g., `"Black kurta under 5000"`, `"5 hazar tak black kurta"`, size, color, city, occasion, style, gender, material, budget preference).
   - PostgreSQL `simple` `tsvector` full-text search (prefix matching without English stemming so Urdu/Roman Urdu words match accurately).
   - Unified search combining verified local shops and official brand listings.
   - Product URL search (`POST /api/v1/search/url`) with strict SSRF protection (blocks loopback/private/link-local IPs, validates redirects, caps size & timeout) and catalog matching (`external_price_verified=false`).
   - Image search (`POST /api/v1/search/image`): validates MIME/magic bytes/size (5 MiB) + keyword fallback; true visual similarity search is `BLOCKED` until a vision embedding model + `pgvector` index are configured.
   - Side-by-side comparison (`GET /api/v1/products/compare`) for 2–4 products with delivery-inclusive totals, `is_cheapest_total` (only when all items have known delivery fees), and cross-category warnings.
   - Future scope: video/reel-based discovery.

2. **Two Separate AI Assistant Modes (Deterministic Fallback Without LLM Key)**
   - **Assistant A — Buyer-Seller Communication Assistant (`POST /api/v1/assistant/ask`)**: Checks verified listing/stock attributes first; if missing or outdated, creates a seller enquiry and notifies the seller instead of inventing answers. Reports `ai_capability_status="pending_external_ai"` when `LLM_API_KEY` is unset.
   - **Assistant B — Personal Shopping Advisor (`/api/v1/shopping-advisor/*`)**: Multi-turn preference gathering (occasion, budget, city, color, size), searches the real PakFind catalog, explains why items match, and builds cart drafts that only add items to the cart when `buyer_confirmed: true`.

3. **Smart Bargaining Engine + AI Bargaining Assistant**
   - Alternating buyer/seller negotiation (`pending` / `countered` → `accepted` / `rejected` / `expired` / `cancelled` / `used`), row-locked (`FOR UPDATE`), 24h expiry, buyer cancel, stock-validated `quantity`, single-use checkout price snapshot.
   - Sellers can set `bargaining_enabled` and private `min_bargain_price_paisa` (never exposed to buyers).
   - **Pending Future Rule:** Seller *automatic discount allowance* (auto-approve offers within Rs X below list price, e.g., Rs 700 with Rs 15 allowance → auto-approve Rs 685) is NOT yet implemented in backend or frontend.
   - **AI Bargaining Assistant (`POST /api/v1/bargains/assistant/advise`)**: Evaluates real category comparables, suggests offers/counteroffers, and drafts English/Roman Urdu messages; never leaks seller floor price and never acts autonomously.

4. **Customer Account, Cart, Multi-Seller Checkout & COD Orders**
   - Guests can browse, compare, and maintain a localStorage cart (`POST /api/v1/cart/guest/preview`), then log in / register at checkout (`POST /api/v1/cart/merge`).
   - Multi-seller checkout splits cart items into one order per seller, reserves stock atomically, calculates seller delivery fees or shop pickup, and enforces single-use bargain redemption.
   - **COD Flow**: Checkout creates `status="pending_payment"`, `payment_status="pending"`; `POST /api/v1/payments/initiate` (`cod`) moves order to `confirmed`; fulfillment moves `confirmed -> processing -> shipped / ready_for_pickup -> out_for_delivery -> delivered` via hashed 6-digit buyer delivery OTP (`POST /orders/{id}/delivery-otp` → `POST /orders/{id}/confirm-delivery`); seller records COD cash collected post-delivery (`POST /orders/{id}/cod-collection`).
   - **Pending Buyer Account Features:** Saved addresses, recent searches, and recently viewed products are NOT yet implemented in backend or frontend.

5. **Trust, Safety, Moderation, Settlements & Admin Console**
   - Verified-purchase-only product reviews + single seller reply + buyer edit + review reporting.
   - Product reporting (counterfeit/misleading/prohibited) + admin queue + takedown/restore.
   - 7-day post-delivery dispute window + buyer/seller/admin dispute messages + admin refund tracking (`due -> paid` manual recording).
   - 5% COD seller commission ledger, credits, monthly statements, manual payment reporting + receipt attachment upload, and admin review.
   - Immutable admin audit log (`GET /api/v1/admin/audit-logs`) and platform summary (`GET /api/v1/admin/summary`).

---

## 3. Verified Technical Architecture & Stack

### Backend (`backend/`)
- **Framework:** Python 3.13, FastAPI `0.162.2`, Starlette `1.10.0`, Uvicorn `0.54.0`
- **ORM / DB / Migrations:** SQLAlchemy `2.1.8` async (`asyncpg==0.32.0`), PostgreSQL, Alembic `1.20.1`
- **Validation & Security:** Pydantic `2.14.3`, `pydantic-settings==2.16.2`, `PyJWT==2.15.0`, `bcrypt==5.0.0`, `cryptography==50.0.2`
- **Tests / Lint:** `pytest==9.2.0`, `pytest-asyncio`, `httpx==0.28.1`, `ruff`
- **API Scale:** 153 paths / 167 endpoint operations under `/api/v1` (plus `/`, `/health`, `/health/ready`).

### Frontend (`frontend/`)
- **Core:** React `19.2.0`, TypeScript `5.9.3`, Vite `7.3.7`, React Router DOM `7.18.4`
- **Styling:** Custom CSS token architecture in `frontend/src/styles/` (13 CSS files, Warm Ivory `#FAF4F0`/`#FFF5EF`, Deep Cocoa `#3D2C2E`/`#291D1E`, Soft Champagne `#F2D0A9`, Muted Terracotta `#C97C5D`, Deep Oxblood `#8C1C13`/`#843C45`, light & dark modes). *(Note: Frontend uses custom CSS, custom `api()`/`useApi` hook, custom `validation.ts`, and `LineIcon.tsx` SVGs — NOT Tailwind, TanStack Query, React Hook Form, Zod, Lucide, or Framer Motion.)*
- **Tests & Tooling:** Vitest `5.0.5`, `@testing-library/react`, `jsdom`, Playwright `1.65.1`, ESLint `9.38.0`

### Databases & Safety Boundaries
- **`pakfind_dev`**: Owner's historical development database. **NEVER** reset, truncate, seed, migrate, or mutate without explicit owner permission. Currently pre-`b3c4d5e6f7a8`; `deferred=True` columns on `Product` and `ProductEnquiry` keep shared code compatible, while `wishlist_items` and `shopping_advisor_*` tables (`c4d5e6f7a8b9`) do not yet exist on `pakfind_dev`.
- **`pakfind_test`**: Isolated test database owned by non-superuser `pakfind_test_user`, currently at Alembic head `c4d5e6f7a8b9` with zero schema drift (`alembic check` clean). All integration tests enforce `STRICT_DB=1` via `backend/tests/integration/safety.py`.

---

## 4. Development Strategy & Rules

1. **Synchronized Development Rule:** Complete the frontend for every verified backend feature **before** starting new backend features.
2. **Backend Read-Only During Frontend Catch-Up:** Do not alter backend code, APIs, or DB schemas while completing Phases 5B–5D unless a verified bug is reported and approved.
3. **Paired Stage D Rule:** Once existing backend/frontend parity and Stage C stabilization are complete, every new feature (e.g., auto-bargain allowance, saved addresses, recent searches/viewed products, order item title snapshot) is built as a single paired Backend + Migration + Tests + Frontend + E2E phase.
4. **Repository Structure Note:** Authoritative backend is `backend/` and authoritative frontend is `frontend/`. Duplicate/legacy folders `PakFind/` and `review_package/` exist in root alongside uncommitted working-tree files on `feat/luxury-frontend-rebuild` (which is not pushed to `origin`). Never delete or discard without owner confirmation.
5. **Phase 5B–5D Catch-Up Status (2026-12-01):** Frontend catch-up Phases 5B (Discovery, URL/Image Search, Compare), 5C (Shopping Advisor B, AI Bargaining Assistant, Bargain Quantity, Variant Min Bargain Price), and 5D (Account Password Change, Notification Pagination & Badge, Buyer Dispute Replies, Review Edit/Report, Commission Receipt Upload, Seller Dashboard Metrics, Admin Brand Verify) are **complete and verified** (`typecheck` 0 errors, `lint` 0 errors, `vitest run` 9 files / 46 tests passed, `vite build` 122 modules passed), with `backend/` and databases untouched.


---

## 5. Git Checkpoint & Remaining Development Roadmap (Before Visual Redesign)

- **Active Branch:** `feat/luxury-frontend-rebuild` (local-only; not pushed to `origin`)
- **Latest Checkpoints:**
  - `16507ed` — `checkpoint(backend): preserve verified Phase 1-3 backend, migrations, docs & tests`
  - `29514bf` — `checkpoint(frontend): preserve luxury UI foundation, Phase 5B-5D & project docs`

### Part 1 — Core Shopping & Marketplace Completion (Paired Backend + DB Migration + Frontend + Tests)
1. **Saved Addresses:** Add, edit, delete, set default, multiple delivery addresses, validation, strict user ownership, and Checkout integration.
2. **Recent Searches:** Store recent searches for signed-in users, deduplicate, limit/paginate, display in search experience, allow individual & full clear.
3. **Recently Viewed Products:** Record product views, deduplicate/limit/paginate, display in buyer account & relevant shopping surfaces, respect ownership.
4. **Seller Automatic Bargain Allowance:** Seller-controlled automatic discount allowance (e.g. Rs 700 list, Rs 15 allowance -> auto-approve Rs 685) while strictly enforcing per-product and per-variant minimum bargain prices, quantity, stock, expiry, single-use redemption, and clear product vs delivery fee breakdown.
5. **Order Item Title Snapshot:** Snapshot product title, variant info, agreed price, and key item details on order creation (backward-compatible migration) so historical orders remain readable if listings change/delete.
6. **Product Image Storage — S3/R2:** S3-compatible / Cloudflare R2 provider abstraction, magic-byte/MIME/size validation, safe unique keys, auth checks, metadata storage, and fallback to local/Postgres storage when external credentials are unset.

### Part 2 — Advanced AI, Payments & External Integrations (Paired Backend + DB Migration + Frontend + Tests)
1. **Real AI Image Search:** Visual feature extraction / embeddings + similarity retrieval + ranking + UI distinction between live visual similarity vs keyword fallback + honest adapter when vision credentials/vector index are unavailable.
2. **Live LLM Integration (Modes A & B):** Provider abstraction (OpenAI / Gemini), secure key management, rate limits/usage controls, safe prompting, explicit fallback disclosure when `LLM_API_KEY` is unset, mocked/testable coverage.
3. **JazzCash & Easypaisa Payments:** Provider adapters, initiation, verification, webhook/callback HMAC validation, idempotency, transaction records, secure status transitions, refund tracking; COD preserved. Never simulate live merchant credentials.
4. **Courier Integrations & Tracking (TCS, Leopards, PostEx, M&P):** Adapter architecture, shipment creation, tracking number storage, status updates/polling/webhook, seller fulfillment & buyer tracking UI without faking live courier tracking.
5. **SMS OTP Integration:** Provider abstraction, OTP generation/verification, expiry, rate & attempt limits, abuse prevention, no OTP leakage in production logs/responses.
6. **Video & Reel Product Discovery:** Video upload validation, safe media storage, product association, metadata, discovery API + functional frontend UI + moderation.
7. **Payment Protection / Escrow Foundation:** Explicit protection state, order/payment linkage, milestone release/refund transitions, audit history, dispute integration, idempotency, permission checks (clearly documented as foundation without simulating regulated fund custody).

---

## 6. CURRENT PRIORITY MILESTONE — Complete Frontend Visual Redesign First

> **Priority Order Update:** User directed to execute the complete frontend visual redesign FIRST across all pages before auth repair or backend Part 1/Part 2 changes, preserving 100% of API contracts, DB schemas, migrations, and backend logic.

### Visual Direction (PakFind Luxury Identity)
- **Palette:** Warm Ivory canvas (`#FBF9F3` / `#FFFFFF` cards), Deep Forest Green primary (`#163A2B` / `#1E4D38`), Sage Green secondary (`#557A63` / `#6E8F79`), Soft Mint surface tint (`#DDF0E4` / `#E7F4EC`), subtle Pale Lime editorial highlight (`#E6F2B8` / `#CFE289` — never neon), Charcoal ink (`#17231D`), and grounded Dark Forest footer (`#112A1F`) with crisp high contrast and full light & dark theme support.
- **Cleanliness & Restraint:** Strong editorial typography (`Bricolage Grotesque` + `Instrument Sans` + `Noto Nastaliq Urdu`), generous whitespace, `lucide-react` icons, centered section headers, grounded dark footer, responsive desktop/tablet/mobile layouts, smooth 3-image 4-second hero slideshow.
- **Avoid:** Unnecessary AI-style gradients, messy colors, random decorative `.blob` shapes, excessive glassmorphism, neon colors, decorative diagrams, excessive animations, or cluttered layouts.
- **Brand Identity:** Use the authentic PakFind logo (`Logo.tsx` / `pakfind-luxury-emblem.svg`) consistently across header, auth cards, seller/admin dashboards, and footer.
- **Scope:** Entire application — public pages (`Landing`, `Discover`, `ProductDetail`, `Compare`, `ShoppingAdvisor`, `Reels`, `Shop`, `Storefront`, `InfoPages`, `StaticPages`, `Sell`), Auth pages (`Login`, `Register`, `VerifyEmail`, `ForgotPassword`, `VerifyPhone`), Buyer `Account` + `AccountActivity`, Seller Dashboard (`SellerLayout` + 7 modules), and Admin Console (`AdminLayout` + 4 modules) — preserving 100% of API contracts and workflows.
