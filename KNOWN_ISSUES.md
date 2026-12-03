# Known Issues and Limitations

## Update 2026-12-04 (see REVAMP_REPORT_2026-12-04.md)
- K-11 / K-12: image search exists but compares **colour histograms only** (Pillow); it is labelled that way in the UI. Recognising the same item needs a vision embedding model + pgvector.
- K-27 is outdated: the Shopping Advisor exists and now also works without an account (`POST /shopping-advisor/guest/turn`, nothing stored, rate-limited).
- K-32: demo photos are still Unsplash links; the home carousel and category fallbacks use self-hosted WebP photography in `frontend/public/images/showcase/`. Licensed photography for shoes, beauty, sports and groceries is still needed.
- Reels: the feature works but there are no reels in the data; the page shows an empty state until sellers publish clips.
- `frontend/src/styles/boutique-home.css` is no longer imported (replaced by `home.css`); safe to delete.

Updated 2026-11-13 (after Batch 12: botanical themes, guest cart, demo inventory, search price comparison). Nothing here is hidden in the UI: features that do not exist are not offered.

## Needs the owner's accounts or decisions

| # | Issue | Effect today | What is needed |
| --- | --- | --- | --- |
| K-1 | No SMTP provider configured | E-mails (verification and reset codes) are only printed in the development log | SMTP account and sender address (Q12) |
| K-26 | Real e-mail delivery not yet confirmed | The SMTP sender, HTML templates and retries are built and tested against a local SMTP server, but no message has been sent through a real provider because no SMTP credentials were given. Needs `SMTP_*` values (see `SETUP_GUIDE.md` section 8) and one `send-test-email` run | SMTP account (Gmail app password or Brevo) |
| K-2 | No SMS provider configured | Phone verification works only with the development `console` backend; with `disabled` it answers 503 | Twilio account (SID, token, sender) or approval of another provider |
| K-3 | Twilio "accepted" is not a delivery receipt | The UI says the provider accepted the code, never that it arrived | Optional: delivery-status callbacks |
| K-4 | No online payments | Cash on Delivery only; gateway webhook returns 501 | Provider contract and sandbox credentials |
| K-5 | No courier or delivery tracking | Delivery is confirmed by the buyer's code | Courier decision |
| K-6 | Private files on local disk | Needs a persistent, backed-up disk | Hosting decision (Q11) |
| K-7 | ~~`python-jose` / `ecdsa` advisories~~ | Resolved in Batch 10: replaced by PyJWT 2.15.0; `pip-audit` reports no known vulnerabilities | — |
| K-8 | Open business questions Q5–Q8, Q10, D-3, D-11 | Documented defaults in `DEVELOPMENT_PROGRESS.md` | Owner answers |

## Product gaps (not built yet)

| # | Gap | Notes |
| --- | --- | --- |
| K-9 | ~~Buyer ordering in the web app (cart and checkout)~~ | Built in Batch 11: add to cart, cart page, checkout (delivery or pickup, cash on delivery), order-placed page, cancel, report a problem and review from My orders. Not offered: card or wallet payment (K-4), several variants of one product in a single add (choose one option at a time) |
| K-10 | ~~Seller dashboard in the web app~~ | Built in F2 (`/seller/*`); Batch 11 added photo upload, review replies, order problems (disputes) and commission payment reporting. Remaining: attaching a receipt file to a commission payment from the dashboard (API exists: `POST /settlements/commission/payments/{id}/attachments`); the transaction reference is required instead |
| K-29 | Order items show the product's current name | Order lines have no title snapshot; the name is read from the product when the order is shown. If a seller renames a product, old orders show the new name. A snapshot column would fix it |
| K-30 | Product photos are stored in PostgreSQL | `media_files` keeps uploaded photos (2 MB each, 600 per seller) in the database so they survive free hosts without a persistent disk. Fine for a demo; a real launch should move them to object storage (S3, Cloudflare R2) |
| K-31 | Guest cart is kept per browser | A visitor's cart (product ids and quantities only) is stored in that browser's localStorage until checkout; it does not follow the visitor to another device and is lost if site data is cleared or storage is blocked (then it lasts for the page view). After login it moves to the account cart on the server. Prices and stock are always taken from the server |
| K-32 | Demo photos are links to Unsplash | Demo products use free-licence Unsplash photos linked by URL (https://unsplash.com/license). They need internet access to load; when they cannot load, the card shows category art. Real sellers upload their own photos. One demo product (cricket ball) has no photo |
| K-33 | Price comparison covers PakFind sellers only | Search compares listings from verified PakFind sellers. No outside marketplace prices are fetched or shown. Results carry `source: "pakfind"` so a contracted seller integration could be added later as a labelled source. Similar listings are never merged: there is no catalogue that says two shops' listings are the identical item |
| K-34 | Checkout still needs an account | Guests can browse, compare and fill a cart without an account; at checkout they log in or create one (name, e-mail, mobile, password, e-mail code). True guest checkout (no account) was not built: orders, delivery codes, cancellation and reviews are tied to an account, and e-mail delivery is not yet confirmed on the owner's machine (K-26) |
| K-11 | Image search | Not supported by the backend; not shown in the UI |
| K-12 | AI / semantic search | Keyword full-text search only (D-12) |
| K-13 | Official brand listings are not mixed into product search results | They are managed in admin; a public brand-listing page is not built yet |
| K-14 | Registration reveals whether an e-mail is already registered | Product decision (e-mail-first sign-up would hide it). Since Batch 10 the answer is a 409 that also says whether the address still needs verification, so the person knows the next step |
| K-22 | No "get one of my products" API | The seller edit page pages through `GET /products/me` (200 per page) to find the product. A `GET /products/me/{id}` endpoint would be cleaner |
| K-23 | No popularity or trending signal | The backend records no views or sales ranking for search. The homepage "Discover something new" section therefore runs real filtered searches (price, stock) instead of claiming a trending list |
| K-24 | No contact-form endpoint | The Contact page offers routes to existing features and a mailto link (only when `VITE_SUPPORT_EMAIL` is set); it does not show a form that would send nothing |
| K-25 | Enquiries and bargains carry only a product id | The seller pages look up titles from the seller's own products (first 200). Buyer pages show the price but not the product name |
| K-27 | No AI shopping assistant | The Batch 10 prompt asked to keep an "AI Shopping Assistant" unchanged, but no such feature exists in the code (backend or frontend). Nothing was built or removed |
| K-28 | Legacy link-based e-mail endpoints remain | `POST /auth/verify-email` (token link), `/auth/request-password-reset` and `/auth/reset-password` (link) from Batch 6 still work but the website uses the code endpoints. `POST /auth/resend-verification` needs a session, which unverified accounts can no longer get; the public `/auth/email/send-code` replaces it. Kept for API compatibility; can be removed later |
| K-15 | Admin pages show short ids for sellers and orders in some tables | Names need extra lookups; acceptable for now |

## Environment and process

| # | Issue | Notes |
| --- | --- | --- |
| K-16 | Owner's local database one migration behind | The owner's `pakfind_dev` reached `f0a1b2c3d4e5` (Batch 10) on 2026-11-12. Batch 11 adds `a2b3c4d5e6f7` (`media_files`); run `alembic upgrade head` after pulling |
| K-17 | No load test, penetration test or restore drill | Required before going live |
| K-18 | Privacy policy and terms are drafts | Marked as drafts on the pages; need legal review |
| K-20 | Frontend development tools: 7 moderate `npm audit` advisories (minimatch inside typescript-eslint, lint-time only) | Production dependencies: 0 advisories. Fixed when typescript-eslint moves to minimatch 11 |
| K-21 | `frontend/.npmrc` sets `legacy-peer-deps` | npm 10.9 crashes resolving vitest's optional peers; all needed packages are listed explicitly |
| K-19 | No built-in scheduler | `app.cli send-emails` and `app.cli prune` must be scheduled by the host |
