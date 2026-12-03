# PakFind frontend

React 19 + TypeScript + Vite. Talks only to the PakFind FastAPI backend (`/api/v1`).

## Run locally

Start the backend first (see `../SETUP_GUIDE.md`). Then, from this folder:

```bash
npm ci
npm run dev          # http://localhost:3000; /api is proxied to http://127.0.0.1:8000
```

`VITE_API_PROXY_TARGET` changes where the dev server sends `/api`. In production, either serve the built files from the same domain as the API (recommended) or set `VITE_API_BASE_URL` at build time; see `.env.example`.

## Checks

```bash
npm run lint         # ESLint
npm run typecheck    # TypeScript
npm test             # Vitest unit tests (client, validation, form components)
npm run build        # production build in dist/
npm run e2e          # real-browser journey against a running API (see e2e/run.mjs header)
```

## Structure

| Path | What |
| --- | --- |
| `src/api/client.ts` | The only place that calls `fetch`: cookies, CSRF header, single shared refresh on 401, error mapping |
| `src/api/types.ts`, `src/admin/types.ts` | Response shapes (mirror `../docs/openapi.json`) |
| `src/auth/` | Session state (`AuthProvider`), `RequireAuth`, `RequireRole`, role-based landing after login (`roles.ts`) |
| `src/components/` | Logo, header/footer layout, form fields (password toggle, 6-digit code input), product card, states |
| `src/pages/` | Landing (buyer homepage), info pages (categories, how it works, about, FAQ, contact), sell and seller registration, discovery (search, product, compare), auth (login, shopper register, verify e-mail, verify phone, forgot password), account with shopping activity, help/privacy/terms |
| `src/seller/` | Seller dashboard: overview, store profile and documents, delivery and pickup, products and stock, orders, enquiries, bargaining, sales and commission, notifications; store set-up |
| `src/theme/` | Light/dark theme provider and toggle (saved choice, device default) |
| `src/admin/` | Admin dashboard: overview, users, sellers and verification, products, categories, brands and listings, orders, disputes, reports, refunds, commission, audit log |
| `src/styles/` | Design tokens (`global.css`) and per-area styles |
| `e2e/run.mjs` | End-to-end journey (Playwright) |

## Design ("pastel bazaar", redesign F1.1)

- Palette: warm cream `#FAF8F1` and ivory `#FFFDF8` surfaces, sage `#B8D8C0` and mint `#DDF1E3` for freshness, deep forest green `#245B43` for actions and emphasis, charcoal `#26332D` text. Peach `#F6DFD2`, lavender `#EAE3F5` and butter `#F7EDC8` are supporting accents (category art, badges, soft background light).
- Glass: `.glass` surfaces (translucent ivory, 18 px blur, white hairline border, soft green-tinted shadow) on the sticky header, search bars, filters, step and FAQ cards, auth card, admin sidebar and panels. Body copy always sits on a near-opaque surface for contrast.
- Type: Bricolage Grotesque (bold display), Instrument Sans (text), Noto Nastaliq Urdu (Urdu accents), self-hosted through `@fontsource`.
- Motion: one shared IntersectionObserver for scroll reveals (`components/Reveal.tsx`), page fade on route change, card lift on hover, floating hero cards and slow background light. Everything stops under `prefers-reduced-motion`.
- Product imagery: products without photos get a pastel category illustration (`components/CategoryArt.tsx`). No stock photos or fake product images are used.
- Dark mode (F2): the same token names redefined under `:root[data-theme='dark']` — deep forest `#0D1612` page, `#142019` surfaces, light sage `#A6DBB8` for actions and links, `#E8EEE9` text. Saved per browser; the device setting decides on the first visit.
- Tokens: all colours, radii, shadows, glass and timing values are CSS variables in `src/styles/global.css`.
- Logo: a lowercase “p” whose bowl is a magnifying lens holding an eight-point khatam star. Forest tile, ivory letter, butter star. Files: `public/favicon.svg`, `../docs/brand/`.

## Routes

| Who | Routes |
| --- | --- |
| Everyone | `/`, `/categories`, `/products`, `/products/:slug`, `/compare`, `/how-it-works`, `/about`, `/faq`, `/contact`, `/sell`, `/help`, `/privacy`, `/terms` |
| Sign-up and login | `/register` (shoppers), `/sell/register` (sellers), `/login`, `/verify-email`, `/forgot-password` |
| Signed in | `/account`, `/verify-phone`, `/seller/setup` |
| Sellers | `/seller`, `/seller/store`, `/seller/settings`, `/seller/products`, `/seller/products/new`, `/seller/products/:id/edit`, `/seller/orders`, `/seller/orders/:id`, `/seller/enquiries`, `/seller/bargains`, `/seller/earnings`, `/seller/notifications` |
| Administrators | `/admin` and its pages (protected in the browser and, on every request, by the backend) |

An administrator account cannot be created from the website. Use the backend CLI described in `../SETUP_GUIDE.md`.

## Rules the code follows

- No fake data in components. Lists, counts and products come from the API. Development sample data comes from the backend (`python -m app.cli seed-demo`) and is labelled as sample data.
- No button without a working action. Success messages appear only after the API confirms.
- Features the backend does not offer (online payment, image search, ordering in the web app) are not shown as available.
