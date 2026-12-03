# PakFind Revamp — Report (2026-12-04)

Status labels: **Complete and verified** · **Partially implemented** · **Not implemented** · **Blocked by external credentials** · **Failed testing**.
PakFind is **not production-ready**: payments, courier booking, SMTP/SMS delivery, deployment, backups and load/penetration testing are unverified.

## 1. Repository inspection
- Folder received as a zip extract: **no `.git` history**. Docs mention branch `feat/luxury-frontend-rebuild` / HEAD `e89f7ec`; those cannot be checked here.
- Backend FastAPI + async SQLAlchemy + Alembic (32 migrations, head `e2f3a4b5c6d7`); frontend React 19 + Vite 7, custom CSS tokens, `lucide-react`.
- `PROJECT_CONTEXT.md` / `FEATURE_STATUS.md` / `KNOWN_ISSUES.md` partly contradict each other (e.g. saved addresses listed as both complete and missing). This report reflects tests re-run on 2026-12-04.
- Two test files (`test_batch3_business_model.py`, `test_batch4_security.py`) were edited in the owner's folder during this work by another session. Those edits were kept, not overwritten.

## 2. Backend audit — verified issues and fixes
| Issue | Fix | Status |
|---|---|---|
| Shopping Advisor required login (backend + frontend) although it must be public | New `POST /api/v1/shopping-advisor/guest/turn`: same catalogue-only logic, stores nothing, 30 turns / 10 min per IP; saved sessions and cart drafts still need an account | Complete and verified |
| Image search "vectors" fell back to hashing raw compressed bytes when Pillow was missing (Pillow was not in `requirements.txt`) → meaningless similarity | Pillow added; undecodable images give no vector; soft 16-bin colour histograms | Complete and verified |
| Image search only considered the 50 newest listings | Pages through all public local listings | Complete and verified |
| Similarity threshold 0.45 matched almost anything | Threshold 0.90; responses and UI say "colour and tone" similarity, not item recognition | Complete and verified (limited by method) |
| Product photos were never indexed for image search (only via a manual endpoint) | Seller's own uploaded primary photo is indexed on product create/update; `python -m app.cli reindex-image-vectors` backfills | Complete and verified |
| Public `/health/ready` disclosed configured gateways/LLM/SMS/e-mail | Returns only `status` + `database` | Complete and verified |
| Stale test expected brand listings never to appear in unified search | Test now asserts they are labelled external-redirect, never checkout items (owner's concurrent edit kept) | Complete and verified |
| Unused import (ruff F401) | Removed | Complete and verified |

Also added: `create-admin --verified` (explicit operator opt-in; the default still requires e-mail verification, as `test_m11` requires). See `CREDENTIALS_CHECKLIST.md` for every account still needed.

Not changed (need decisions or credentials): true visual search (CLIP/SigLIP + pgvector), live LLM, JazzCash/Easypaisa/PayFast, courier APIs, Twilio SMS, SMTP, contact-form endpoint, category image column.

## 3. Database & authentication
- Migrations upgrade cleanly on an empty PostgreSQL 16 database; `alembic check`: no drift. **No migration was added** in this revamp.
- Tests ran on an isolated `pakfind_test` database owned by a non-superuser role. The owner's `pakfind_dev` was never touched.
- Auth (cookies, CSRF double-submit, RBAC, rate limits) unchanged; guest advisor endpoint sits outside CSRF because it uses no cookies.

## 4. Design system
Tokens in `frontend/src/styles/global.css` (light + dark). Old token names kept, values remapped, and every hardcoded legacy colour across 13 CSS files and the SVG logo remapped:
Midnight Navy `#101D2B` · Deep Jade `#087E68` (dark mode `#3CC2A3`) · Champagne Gold `#D5AE70` · Warm Ivory `#F5F2EB` · White · Deep Charcoal `#18232E` · secondary text `#5B6777` (the requested `#718096` fails WCAG AA on ivory; it is used for placeholders only) · borders `#E5E7EB`.
Typography: Plus Jakarta Sans (display) + Inter (text), self-hosted via `@fontsource-variable`.

## 5. Pages
| Area | Status |
|---|---|
| Home: split hero, showcase carousel, unified Text/Image/URL search, DB categories, About, Advisor banner, 4-step expandable guide, recently viewed (account + guest), seller CTA, FAQ removed | Complete and verified |
| Navigation: Home · Categories · Reels · Advisor · About; search icon → Shop; glass header; mobile menu | Complete and verified |
| Footer with policies; contact details only from `VITE_SUPPORT_EMAIL` / `VITE_SUPPORT_PHONE` | Complete and verified |
| Shopping Advisor: conversational UI, suggested prompts, product cards in replies, guest mode | Complete and verified |
| Categories page with listing photography | Complete and verified |
| Shop/Discover: lighter header, decluttered cards (variants, delivered total), mobile filter toggle | Complete and verified |
| Product detail: gallery with arrows and counter, eyebrow and price bar, buy box, trust strip, real delivery zones from the seller, seller card, related products from the same category | Complete and verified |
| Cart and checkout: 3-step progress indicator, larger line items, summary card; order logic unchanged | Complete and verified |
| Account: profile header with role chips and section jumps, shortcut list | Complete and verified |
| Login / signup | Restyled (split photo layout kept; primary button now jade) |
| Seller and admin dashboards | Restyled: cleaner KPI cards; navigation and tables unchanged |
| Reels: vertical 9:16 cards, tap to play, mute, one plays at a time, pauses off-screen, featured-product link; 4 labelled **demo** reels added by `seed-demo` (made from project photos) | Complete and verified |
| About and Contact: rewritten copy (problem, shoppers, sellers, principles; contact routes + direct contact only from configured values) | Complete and verified |

### Carousel
`components/ShowcaseCarousel.tsx`: cross-fade + slow settle, 6 s autoplay with progress indicators, arrows, pause/play, ←/→ keys, touch swipe, pauses on hover/focus/hidden tab, no autoplay under reduced motion, drops slides whose image fails, fixed aspect ratio (no layout shift). Slides: four self-hosted photos (PNG 1.4 MB → WebP 10–96 kB at 560/960/1600 px) plus up to two real, in-stock, non-sample listings from the live catalogue.
Photography gap: no licensed shoes/beauty/sports/groceries/accessories/kids/books photos exist yet. The build environment could not reach image hosts, and the owner's Higgsfield account is on the Free plan, which cannot generate images (needs Basic or higher). Those categories show illustrated tiles until photos are added (or appear automatically once sellers upload listing photos).

## 6. Tests (actual, 2026-12-04)
- Backend: `ruff --select F,E9` clean; `alembic check` clean; full suite against real PostgreSQL 16 with `STRICT_DB=1`: **487 passed, 0 failed** (baseline before this work: 477 passed, 2 failed). Full ruff ruleset still reports ~2,200 style findings (import order etc.), unchanged; CI only enforces F,E9.
- Frontend: typecheck 0 errors, ESLint 0, Vitest 12 files / 61 tests passed, production build passed.
- Browser: Chrome screenshots of home (light/dark, 1440 + 390 px), shop, product, categories, reels, advisor, about, contact, login, cart, seller dashboard (dark), admin console against a real API with demo data; no console errors; no horizontal overflow.

## 7. Local setup after this change
```
cd backend && pip install -r requirements.txt   # adds pillow
python -m app.cli reindex-image-vectors         # optional backfill
cd ../frontend && npm install                   # adds Plus Jakarta Sans + Inter fonts
npm run dev
```
No database migration is required. A new admin from `create-admin` must verify the e-mail address before logging in (by design, see `test_m11`); with `EMAIL_BACKEND=console` the code is printed in the API log.
