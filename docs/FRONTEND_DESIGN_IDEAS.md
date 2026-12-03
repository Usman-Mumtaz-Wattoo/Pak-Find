# Frontend Design Ideas (reference only)

Collected 2026-11-11 for the future PakFind frontend. **Frontend development has not started.** Nothing here is a commitment; every number shown in the UI must come from a real API endpoint (`docs/API_REFERENCE.md`), and UI must not suggest features the backend does not have (`docs/FRONTEND_INTEGRATION.md`, "Not available").

Sources:

1. CoreUI Free React Admin Template v5.7.0 (MIT) — live preview https://preview.themewagon.com/coreui-react/#/dashboard; read from its source code, https://github.com/coreui/coreui-free-react-admin-template.
2. Dribbble tag "ecommerce-landing-page" — https://dribbble.com/tags/ecommerce-landing-page (≈1,500 shots). Shot titles and studios were read, but the thumbnails had not loaded, so the patterns below are general and not copied from any one design. Those designs belong to their authors. Use them for inspiration only and never copy a layout, illustration or brand.
3. `ui-ux-pro-max` skill (pinned commit `6ae86f6`), queries "ecommerce marketplace local shopping" (design system) and "ecommerce marketplace" (landing pattern).

---

## A. Public storefront / landing page (buyers)

### Recommended structure — "Marketplace / Directory" (search first)

| # | Section | PakFind content | API |
| --- | --- | --- | --- |
| 1 | Header | Logo, search bar, city selector, Cart (count), Sign in / account menu, "Sell on PakFind" | `/cart`, `/auth/me` |
| 2 | Hero (search focused) | One line value prop ("Find it locally in Pakistan"), large search with suggestions, popular searches as chips | `/search/products` |
| 3 | Categories | Icon grid of top-level categories | `/categories` |
| 4 | Featured / newest products | Product cards: image, title, price in PKR, seller name + city, rating, "Bargain" badge when enabled, stock state | `/search/products?sort_by=newest` |
| 5 | Shop by city / area | Chips or cards for active cities | `/search/cities` |
| 6 | Official brands | Verified brand listing cards with "Official" label; local sellers' brand tags always with the disclaimer | `/brand-listings`, `/brands` |
| 7 | Trust and how it works | Cash on Delivery, verified sellers only, delivery code (OTP) at handover, disputes, reviews from real orders | static text (must match real rules) |
| 8 | Seller CTA | "Open your shop" → onboarding | `/sellers/onboard` |
| 9 | Footer | About, help, policies, contact, social links | static |

### Patterns worth using (from the Dribbble set)

- **Large hero, short headline, one clear CTA.** Many popular shots ("Ecommerce Management – Landing Page", "Product page for E-commerce") use a short headline, one main action and a lot of white space. For PakFind the main action is the search bar.
- **Big product photography on clean backgrounds.** The fashion and kitchenware shots (Collusion, Vivienne Rôse, Crockery & Kitchenware) are mostly photography with very little text. Seller images will vary in quality, so use fixed aspect-ratio frames and a neutral card background.
- **Category and collection blocks** in a bento or grid layout with a large title per block.
- **Mobile-first product cards** (Vogueon series): image, name, price, quick add, and a wishlist heart. Wishlist is not in the backend, so leave it out or add it to the backend first.
- **Restrained motion.** The animated and 3D shots (Smart Water Bottle, 3D scene) look impressive but are heavy. For PakFind's mobile users on slow data, keep to 150–300 ms hover/press transitions and respect `prefers-reduced-motion`.
- **Brutalist or very dark styles** (IRON THEORY, futuristic furniture) suit niche brands, not a general marketplace. Avoid them.

### Product detail page

Gallery, title, price (paisa → PKR formatting), variant selector, stock state, seller card (name, city, rating, WhatsApp link, "Visit shop" → `seller_slug` search), "Make an offer" (bargain), "Ask the seller" (enquiry), delivery coverage note, rating summary + reviews (`/reviews/product/{id}`, `/summary`), brand disclaimer when tagged.

---

## B. Dashboards (seller and admin) — from CoreUI

### Layout

- **Sidebar:** dark, collapsible to icons only, menu built from one config array (name, route, icon, optional badge, groups with section titles). On mobile it opens as an overlay with a close button.
- **Sticky header:** sidebar toggle, search modal, notification bell, light/dark/auto theme switch (choice remembered), and a user menu with Profile, Settings and Logout. Breadcrumb sits under the header, and the header gets a shadow on scroll.
- **Page pattern:** KPI cards first, then one main trend chart, then a detail table ("overview → trend → detail").

### Components to reuse

| CoreUI element | PakFind use |
| --- | --- |
| Stat card with trend and sparkline (`CWidgetStatsA`) | Seller: today's orders, orders in processing, COD collected this month, commission due. Admin: verification queue, open disputes, reports |
| Left-border KPI box (label + big number + coloured left border) | Open bargains, new enquiries, out-of-stock products, average rating |
| Main chart card with Day/Month/Year toggle | Orders / sales over time (**needs a summary endpoint — see C**) |
| Table with avatar, two-line cell, progress bar, last activity | Recent orders: order number, status badge, payment status, "needs delivery code", "contact hidden" |
| Badge counts in header | Unread notifications (`/notifications/unread-count`) |
| Search modal with recent searches | Buyer product search; admin user/order search (`/admin/users?q=`, `/admin/orders?order_number=`) |

### Do not copy from the template

Fake data, social-network stat cards, card/PayPal/Stripe payment icons (PakFind is Cash on Delivery only), country flags (Pakistan only — use cities), hard-coded badge numbers, "Lock account", online-status dots, and download buttons without an export endpoint. Icon-only header buttons in the template have no accessible name. Give every icon button an `aria-label`.

---

## C. Backend gaps found while collecting these ideas

| Need | Status | Suggestion |
| --- | --- | --- |
| Dashboard charts and KPI totals | No aggregate endpoint; only lists | `GET /settlements/me/summary` (seller) and `GET /admin/summary` (admin): counts by status, orders per day, COD totals for a date range |
| Wishlist / saved items | Not implemented | Add only if the owner wants it |
| Export (CSV) | Not implemented | Only if needed; otherwise no download buttons |

These are proposals. They are not implemented.

---

## D. Starting visual direction (from ui-ux-pro-max)

This is a suggestion to review. It is not a decided brand.

- **Pattern:** search-first marketplace (section order in A).
- **Palette idea:** primary green `#059669`, secondary `#10B981`, urgency/CTA orange `#EA580C`, foreground `#064E3B`, cards `#FFFFFF`, muted text `#475569`, error `#DC2626`. Check every text and background pair for 4.5:1 contrast before adopting.
- **Typography idea:** Rubik for headings and Nunito Sans for body. Urdu text needs a separate font with RTL support. Test the "Urdu/RTL" question with the skill's `--rtl` searches before deciding.
- **Rules:** SVG icons (no emoji), visible focus states, 44×44 px touch targets, mobile breakpoints 375/768/1024/1440, `prefers-reduced-motion`, and lazy-loaded WebP/AVIF images with reserved space.

## E. Open questions for the owner (frontend)

1. Framework (Next.js for SEO on product pages, or a React SPA such as the CoreUI template)?
2. Urdu interface (RTL) at launch, or English first?
3. Brand colours and logo — does PakFind already have them?
4. Mobile app later, or a responsive web app only?
