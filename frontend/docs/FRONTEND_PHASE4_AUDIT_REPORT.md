# PakFind — Phase 4: Frontend Audit & Backend Integration Gap Analysis

**Date:** 2026-11-27  
**Scope:** Audit-only inspection of `frontend/` against the completed Phase 1–3 backend (`backend/`). Zero source files modified.

---

## 1. Existing Frontend Architecture
- **Framework & Tooling:** React `19.2.0`, TypeScript `5.9.3`, Vite `7.3.7`, React Router DOM `7.18.4`, Vitest `5.0.5`, Testing Library, Playwright `1.65.1`, ESLint `9.38.0`.
- **Styling System:** Custom CSS architecture with luxury theme tokens (`luxury-system.css`, `boutique-home.css`, `global.css`, `layout.css`, `auth.css`, `discover.css`, `account.css`, `seller.css`, `admin.css`, `shop.css`, `info.css`, `landing.css`; legacy `botanical-system.css` still present). Light/dark theme managed by `ThemeContext.tsx`.
- **API Client (`src/api/client.ts`):** Fetch wrapper targeting `/api/v1` with `credentials: 'include'`, automatic `X-CSRF-Token` header management (from response header + `csrf_token` cookie), single-flight `POST /auth/refresh` retry on `401`, and structured `ApiError` (`status`, `code`, `requestId`, `fieldErrors`, `retryAfter`).
- **Auth & RBAC (`src/auth/AuthContext.tsx`, `src/auth/guards.tsx`, `src/auth/roles.ts`):** Cookie-based HTTP-only JWT session, `localStorage` hint (`pakfind.session`), `RequireAuth` and `RequireRole` (`buyer`, `seller`, `admin`) route guards.
- **State & Data Fetching:** Context providers (`AuthContext`, `CartContext` with guest `localStorage` cart + `/cart/guest/preview` + `/cart/merge`, `ThemeContext`) and custom `useApi` hook (`src/lib/useApi.ts`) with `AbortController` cancellation, loading/error/reload support.

---

## 2. Complete Page & Component Inventory
- **Public & Shopper Pages (`src/pages/`):**
  - `Landing.tsx` (`/`), `Discover.tsx` (`/products`), `ProductDetail.tsx` (`/products/:slug`), `Compare.tsx` (`/compare` — redirects to `/products`), `Storefront.tsx` (`/stores/:slug`), `Shop.tsx` (`/cart`, `/checkout`, `/order-placed`), `CheckoutAccount.tsx`, `Account.tsx` (`/account`), `AccountActivity.tsx` (orders, reviews, disputes, enquiries, bargains, notifications tabs), `Sell.tsx` (`/sell`, `/sell/register`), `InfoPages.tsx` (`/how-it-works`, `/discover-pakfind`, `/about`, `/faq`, `/contact`, `/categories`), `StaticPages.tsx` (`/help`, `/privacy`, `/terms`, `*`).
- **Auth Pages (`src/pages/auth/`):** `AuthShell.tsx`, `Login.tsx`, `Register.tsx`, `VerifyEmail.tsx`, `VerifyPhone.tsx`, `ForgotPassword.tsx`.
- **Seller Portal (`src/seller/`):** `SellerLayout.tsx`, `Overview.tsx`, `StorePages.tsx`, `ProductPages.tsx`, `OrderPages.tsx`, `InboxPages.tsx`, `CustomerCare.tsx`, `Earnings.tsx`, `Documents.tsx`, `SellerSteps.tsx`.
- **Admin Console (`src/admin/`):** `AdminLayout.tsx`, `Overview.tsx`, `PeoplePages.tsx`, `CataloguePages.tsx`, `OrderPages.tsx`, `common.tsx`.
- **Reusable Components (`src/components/`):** `Layout.tsx`, `BuyBox.tsx`, `ProductActions.tsx`, `PriceComparison.tsx`, `ProductCard.tsx`, `ProductPhoto.tsx`, `AddToCartButton.tsx`, `Fields.tsx`, `States.tsx`, `Logo.tsx`, `LineIcon.tsx`, `CategoryArt.tsx`, `CategoryIcon.tsx`, `Reveal.tsx`.

---

## 3. Feature-by-Feature Status & 4. Backend Endpoint Mapping

| # | Feature | Status | Frontend Implementation | Backend Endpoint | Integration / Schema Notes |
| :- | :--- | :--- | :--- | :--- | :--- |
| 1 | Homepage & navigation | **COMPLETE AND VERIFIED** | `Landing.tsx`, `Layout.tsx` | `GET /categories`, `/search/products`, `/search/cities` | Connected; loading/error states handled. |
| 2 | Signup, login & email verification | **COMPLETE AND VERIFIED** | `Register.tsx`, `Login.tsx`, `VerifyEmail.tsx`, `VerifyPhone.tsx`, `ForgotPassword.tsx` | `/auth/register`, `/auth/login`, `/auth/email/*`, `/auth/phone/*`, `/auth/password/*` | Connected with CSRF & refresh retry. |
| 3 | Buyer dashboard (`/account`) | **PARTIALLY IMPLEMENTED** | `Account.tsx`, `AccountActivity.tsx` | `/auth/me`, `/orders/buyer`, `/enquiries/buyer`, `/bargains/buyer`, `/notifications` | Missing wishlist tab, bargain response/cancel actions, enquiry reply/mark-read, notification `offset` pagination. |
| 4 | Seller registration & dashboard | **PARTIALLY IMPLEMENTED** | `Sell.tsx`, `SellerLayout.tsx`, `seller/Overview.tsx` | `/sellers/onboard`, `/sellers/me`, `/sellers/me/dashboard` | `Overview.tsx` fires 6 separate requests; new `GET /sellers/me/dashboard` is not wired. |
| 5 | Admin dashboard | **COMPLETE AND VERIFIED** | `admin/Overview.tsx`, `PeoplePages.tsx`, `CataloguePages.tsx`, `OrderPages.tsx` | `/admin/summary`, `/admin/users`, `/admin/sellers`, `/admin/products`, `/admin/orders` | Connected with `RequireRole('admin')`. |
| 6 | Product listings & details | **COMPLETE AND VERIFIED** | `ProductDetail.tsx`, `BuyBox.tsx`, `Storefront.tsx` | `/products/public/{slug}`, `/sellers/{slug}`, `/reviews/product/{id}` | Connected; variants, reviews, and seller info render cleanly. |
| 7 | Categories, brands & filters | **PARTIALLY IMPLEMENTED** | `Discover.tsx`, `InfoPages.tsx` | `GET /categories`, `GET /search/products` | `Discover.tsx` omits new Phase 1 filters: `gender`, `material`, `min_rating`, `availability_status`. |
| 8 | English & Roman Urdu search | **PARTIALLY IMPLEMENTED** | `Discover.tsx`, `Landing.tsx` | `GET /search/products` | Backend parses English + Roman Urdu; `Discover.tsx` does not display new `applied_filters` (`gender`, `material`, `recipient`, `use_case`). |
| 9 | Multi-seller search results | **COMPLETE AND VERIFIED** | `Discover.tsx`, `PriceComparison.tsx` | `GET /search/products` | Unified local shops + official brand listings connected. |
| 10 | Price & delivery fee display | **PARTIALLY IMPLEMENTED** | `PriceComparison.tsx`, `ProductCard.tsx` | `GET /search/products` | Displays delivery areas/totals; new `price_status` (`seller_reported`/`external_price`/`unavailable`) badge not wired. |
| 11 | Product variants & stock availability | **COMPLETE AND VERIFIED** | `BuyBox.tsx`, `ProductCard.tsx`, `seller/ProductPages.tsx` | `POST /products/{id}/confirm-availability` | Availability status + seller confirmation connected. |
| 12 | Image search | **IMPLEMENTED BUT NOT CONNECTED** *(Backend `BLOCKED` by vision model)* | None | `POST /api/v1/search/image` | No frontend UI; backend accepts upload + optional `fallback_query` and returns honest `BLOCKED` status. |
| 13 | Product URL search | **IMPLEMENTED BUT NOT CONNECTED** | None | `POST /api/v1/search/url` | Backend SSRF-safe URL search complete; no frontend UI. |
| 14 | Product comparison (`/compare`) | **IMPLEMENTED BUT NOT CONNECTED** | `Compare.tsx` (redirects to `/products`) | `GET /api/v1/products/compare` | Backend returns delivery-inclusive totals, `is_cheapest_total`, `comparison_warnings`; `/compare` only redirects. |
| 15 | Wishlist | **IMPLEMENTED BUT NOT CONNECTED** | None | `GET/POST /api/v1/wishlist`, `DELETE /api/v1/wishlist/{product_id}` | Backend complete; zero frontend UI or API calls. |
| 16 | AI Assistant A (availability) | **COMPLETE AND VERIFIED** | `ProductActions.tsx` | `POST /api/v1/assistant/ask` | Connected with honest `pending_external_ai` handling and enquiry escalation. |
| 17 | AI Shopping Advisor B | **IMPLEMENTED BUT NOT CONNECTED** | None | `POST/GET /api/v1/shopping-advisor/sessions`, `/messages`, `/cart-draft` | Backend complete; zero frontend UI or API calls. |
| 18 | Buyer-seller messaging | **PARTIALLY IMPLEMENTED** | `ProductActions.tsx`, `AccountActivity.tsx`, `seller/InboxPages.tsx` | `/enquiries`, `/enquiries/{id}/reply`, `/enquiries/{id}/read`, `/enquiries/{id}/confirm` | Buyer `AccountActivity.tsx` cannot reply or call `POST /enquiries/{id}/read`. |
| 19 | Contact info masking | **COMPLETE AND VERIFIED** | `ProductActions.tsx` (notice), backend-enforced | `/enquiries`, `/bargains` | Enforced server-side; privacy notice displayed. |
| 20 | Bargaining & counteroffers | **PARTIALLY IMPLEMENTED** | `BuyBox.tsx`, `AccountActivity.tsx`, `seller/InboxPages.tsx` | `/bargains`, `/bargains/{id}/respond`, `/bargains/{id}/cancel`, `/bargains/assistant/advise` | Buyer cannot accept/counter/reject/cancel in `AccountActivity.tsx`; `quantity` & AI Bargaining Assistant not wired. |
| 21 | Shopping cart | **COMPLETE AND VERIFIED** | `CartContext.tsx`, `Shop.tsx`, `AddToCartButton.tsx` | `/cart`, `/cart/{id}`, `/cart/guest/preview`, `/cart/merge` | Guest + authenticated cart sync works. |
| 22 | Checkout & delivery/pickup | **COMPLETE AND VERIFIED** | `Shop.tsx` | `POST /api/v1/orders/checkout` | Multi-seller split, delivery/pickup selection connected. |
| 23 | COD & online payments | **COMPLETE AND VERIFIED** *(Online `BLOCKED` by credentials)* | `Shop.tsx`, `AccountActivity.tsx` | `POST /api/v1/payments/initiate` | COD connected; online gateways disabled on backend until merchant credentials configured. |
| 24 | Order history & tracking | **COMPLETE AND VERIFIED** | `AccountActivity.tsx`, `seller/OrderPages.tsx` | `/orders/buyer`, `/orders/seller`, `/orders/{id}/status`, `/delivery-otp`, `/confirm-delivery` | Full status timeline & OTP handover connected. |
| 25 | Notifications | **PARTIALLY IMPLEMENTED** | `AccountActivity.tsx`, `seller/InboxPages.tsx`, `SellerLayout.tsx` | `/notifications`, `/unread-count`, `/{id}/read`, `/read-all` | Missing `offset` pagination UI ("Load more") and buyer navbar unread badge. |
| 26 | Seller product & inventory mgmt | **COMPLETE AND VERIFIED** | `seller/ProductPages.tsx` | `/products/me`, `/products`, `/products/{id}`, `/media/product-images`, `/confirm-availability` | Full CRUD + stock review + image upload connected. |
| 27 | Admin verification & moderation | **PARTIALLY IMPLEMENTED** | `admin/PeoplePages.tsx`, `CataloguePages.tsx` | `/admin/sellers/{id}/verify`, `/admin/products/{id}/status`, `/admin/brands/{id}/verify` | `CataloguePages.tsx` uses `PATCH /brands/{id}` instead of audited `PATCH /admin/brands/{id}/verify`. |
| 28 | Refunds & disputes | **COMPLETE AND VERIFIED** | `AccountActivity.tsx`, `seller/CustomerCare.tsx`, `admin/OrderPages.tsx` | `/disputes`, `/admin/disputes/{id}/resolve`, `/admin/refunds` | Connected across buyer, seller, and admin. |
| 29 | External brand redirection | **COMPLETE AND VERIFIED** | `ProductCard.tsx`, `PriceComparison.tsx` | `/brand-listings/{id}/click` | Redirects cleanly with official-brand labeling. |

---

## 5. Missing Functionality (Backend Ready, No Frontend UI)
1. **Wishlist** (`/wishlist` save toggle on `ProductCard` / `ProductDetail` + saved items tab in `/account`).
2. **AI Shopping Advisor B** (interactive drawer/page for `/shopping-advisor/sessions`, multi-turn messages, and buyer-confirmed `cart-draft`).
3. **AI Bargaining Assistant** ("Get AI Advice" button in `BuyBox` & `seller/InboxPages` calling `POST /bargains/assistant/advise`).
4. **Side-by-Side Product Comparison View** (wiring `GET /products/compare` with city/area delivery totals, `is_cheapest_total`, and `comparison_warnings` instead of redirecting `/compare` -> `/products`).
5. **Product URL Search & Image Search UI** (in `Discover.tsx`: URL paste lookup via `POST /search/url` and image upload + fallback hint via `POST /search/image`).
6. **Buyer Bargain Actions & Enquiry Reply/Read** in `AccountActivity.tsx`.

## 6. Broken or Incomplete Integrations
- `CataloguePages.tsx` calls `PATCH /brands/{id}` instead of `PATCH /admin/brands/{id}/verify` (misses domain verification + admin audit trail).
- `seller/Overview.tsx` does not consume `GET /sellers/me/dashboard` (performs 6 parallel list fetches instead).
- `Discover.tsx` does not pass `gender`, `material`, `min_rating`, or `availability_status` to `/search/products`, nor render `price_status`.

## 7. Security & Authentication Gaps
- Core auth/CSRF/RBAC is strong (HTTP-only cookies + `X-CSRF-Token` + `RequireRole`).
- Ensure any new file upload (Image Search) uses `FormData` without manually setting `Content-Type` (so `client.ts` preserves multipart boundary) and enforces client-side 5 MiB + JPEG/PNG/WEBP pre-check matching backend limits.
- Ensure Shopping Advisor B `cart-draft` UI requires an explicit buyer confirmation click (`buyer_confirmed: true`) before adding items to cart.

## 8. Responsive Design Issues
- All 13 CSS files contain `@media` breakpoints (checked `1`–`16` rules per stylesheet).
- **Risk for Phase 5:** Adding new horizontal filter chips (`gender`, `material`, `min_rating`), URL/Image search controls in `Discover.tsx`, and a side-by-side comparison table on `/compare` must use horizontal scroll containers / stacked mobile cards (`max-width: 768px`) to avoid horizontal overflow.

## 9. External Dependencies
- **AI Assistants A, B & Bargaining Assistant:** `LLM_API_KEY` (frontend must gracefully display deterministic fallback notice when `ai_capability_status === "pending_external_ai"`).
- **Image Search:** Vision embedding model + `pgvector` (frontend must display honest `BLOCKED` notice + keyword fallback input when `capability_status === "BLOCKED"`).
- **Online Payments & Couriers:** JazzCash/Easypaisa/PayFast & TCS/Leopards/PostEx credentials (COD remains the only active payment option).

## 10. Prioritized Implementation Roadmap & 11. Recommended Order
1. **Priority 1 — Core Buyer Workflows:** Wire buyer bargain accept/counter/reject/cancel + AI Bargaining Assistant (`AccountActivity.tsx`, `BuyBox.tsx`), enquiry reply + `/read`, and `Wishlist` (`ProductCard.tsx`, `ProductDetail.tsx`, `AccountActivity.tsx`).
2. **Priority 2 — Smart Search & Comparison:** Add `gender`/`material`/`min_rating`/`availability_status` filters, `price_status` badges, URL search & Image search controls in `Discover.tsx`, and wire `GET /products/compare` in `Compare.tsx`.
3. **Priority 3 — Shopping Advisor B:** Add Personal Shopping Advisor UI (`/shopping-advisor/sessions`, messages, buyer-confirmed `cart-draft`).
4. **Priority 4 — Seller & Admin Polish:** Wire `GET /sellers/me/dashboard` in `seller/Overview.tsx`, AI Bargaining Assistant in `seller/InboxPages.tsx`, `PATCH /admin/brands/{id}/verify` in `admin/CataloguePages.tsx`, and notification `offset` pagination.

## 12. Exact Files Needing Modification in Phase 5
- `frontend/src/api/types.ts` (new TypeScript interfaces for Wishlist, ShoppingAdvisor, BargainAdvise, ComparedProduct, ImageSearch, UrlSearch, SellerDashboardMetrics, updated SearchPage)
- `frontend/src/pages/Discover.tsx` & `frontend/src/components/PriceComparison.tsx`
- `frontend/src/pages/Compare.tsx`
- `frontend/src/components/ProductCard.tsx`, `frontend/src/components/BuyBox.tsx`, `frontend/src/pages/ProductDetail.tsx`
- `frontend/src/pages/AccountActivity.tsx` & `frontend/src/pages/Account.tsx`
- `frontend/src/seller/Overview.tsx` & `frontend/src/seller/InboxPages.tsx`
- `frontend/src/admin/CataloguePages.tsx`
- `frontend/src/components/Layout.tsx` & `frontend/src/App.tsx` (optional Shopping Advisor route/drawer)
