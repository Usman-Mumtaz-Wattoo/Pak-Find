# PakFind Backend API Handoff (Frontend Integration Guide)

Base prefix: `/api/v1`

## 1. Search & Discovery
- `GET /api/v1/search/products` — Unified local-shop + official-brand search with `query`, `category_slug`, `brand_slug`, `min_price_paisa`, `max_price_paisa`, `city`, `area`, `size`, `color`, `occasion`, `style`, `listing_type`, `in_stock_only`, `bargaining_only`, `sort_by`, `page`, `page_size`.
- `GET /api/v1/search/cities` — Active verified seller cities.
- `POST /api/v1/search/image` — Multipart form (`file`, optional `fallback_query`, `city`). Returns image validation metadata, `capability_status="BLOCKED"` until vision embeddings are configured, and keyword-matched `items` if `fallback_query` is provided.
- `POST /api/v1/search/url` — JSON `{ "url": "https://...", "city": "Lahore", "page_size": 10 }`. Extracts external metadata safely and returns matching PakFind catalog items with `external_price_verified: false`.

## 2. AI Assistants (Separated by Role)
### Assistant A — Buyer-Seller Communication Assistant
- `POST /api/v1/assistant/ask` — Body `{ "product_id" | "product_slug", "question" }`. Answers from verified listing/availability data or creates a seller confirmation enquiry (`awaiting_seller_confirmation`).
- `POST /api/v1/products/{product_id}/confirm-availability` — Seller confirms current stock status.
- `POST /api/v1/enquiries/{enquiry_id}/confirm` — Seller confirms and replies to a buyer enquiry.

### Assistant B — Personal Shopping Advisor
- `POST /api/v1/shopping-advisor/sessions` — Body `{ "title?", "initial_message?", "budget_min_paisa?", "budget_max_paisa?", "preferred_city?" }`.
- `GET /api/v1/shopping-advisor/sessions` — List buyer's advisor sessions.
- `GET /api/v1/shopping-advisor/sessions/{session_id}` — Get full message history & extracted preferences.
- `POST /api/v1/shopping-advisor/sessions/{session_id}/messages` — Send follow-up turn; returns `recommendations` + `follow_up_questions`.
- `POST /api/v1/shopping-advisor/sessions/{session_id}/cart-draft` — Body `{ "items": [{ "product_id", "variant_id?", "quantity" }], "buyer_confirmed": false|true }`. Only adds to cart when `buyer_confirmed: true`.

## 3. Buyer Wishlist
- `GET /api/v1/wishlist` — Paginated saved products.
- `POST /api/v1/wishlist` — Body `{ "product_id": "<uuid>" }`.
- `DELETE /api/v1/wishlist/{product_id}` — Remove saved product.

## 4. Seller Dashboard & Admin
- `GET /api/v1/sellers/me/dashboard` — Live inventory, order, COD, enquiry, bargain, and dispute counts.
- `PATCH /api/v1/admin/brands/{brand_id}/verify` — Admin brand & official domain verification (`{ "is_verified": true, "official_domain": "brand.pk", "reason": "..." }`).
- `PATCH /api/v1/admin/products/{product_id}/status` — Admin product takedown / restore.

## 5. Health & Readiness
- `GET /api/v1/health` — Process liveness.
- `GET /api/v1/health/ready` — Database connectivity + capability readiness flags (`llm_configured`, `image_search_embeddings`, `payment_gateways`, `email_delivery`, `sms_delivery`).

## 6. Smart Bargaining & AI Bargaining Assistant (Phase 2)
