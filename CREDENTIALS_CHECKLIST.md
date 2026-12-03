# PakFind — Credentials & Accounts Checklist

Everything below is already wired in code and stays **off** until the values are set in `backend/.env`.
Nothing here can be finished without the owner's own accounts. Never commit these values.

| # | Integration | Sign up with | Put in `backend/.env` | How to check it works |
|---|---|---|---|---|
| 1 | **E-mail** (verification, password reset) | Gmail app password, Brevo, Mailgun or any SMTP provider | `EMAIL_BACKEND=smtp`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_SENDER`, `SMTP_SECURITY` | `python -m app.cli send-test-email --to you@example.com` |
| 2 | **SMS** (phone verification) | Twilio | `SMS_BACKEND=twilio`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_FROM_NUMBER` *or* `TWILIO_MESSAGING_SERVICE_SID` | `GET /api/v1/auth/sms-status`, then verify a phone from *My account* |
| 3 | **AI text** (Advisor replies, buyer–seller assistant, bargaining advice) | OpenAI or Google Gemini | `LLM_PROVIDER=openai` or `gemini`, `LLM_API_KEY`, `LLM_MODEL` | Advisor badge changes from “Deterministic Catalog Advisor” to the provider name |
| 4 | **JazzCash** | JazzCash merchant account | `JAZZCASH_MERCHANT_ID`, `JAZZCASH_PASSWORD`, `JAZZCASH_INTEGRITY_SALT`, add `jazzcash` to `ENABLED_PAYMENT_GATEWAYS` | `GET /api/v1/payments/gateways`; sandbox payment first |
| 5 | **Easypaisa** | Easypaisa merchant account | `EASYPAISA_STORE_ID`, `EASYPAISA_HASH_KEY`, add `easypaisa` to `ENABLED_PAYMENT_GATEWAYS` | same as above |
| 6 | **PayFast** | PayFast (Pakistan) merchant | `PAYFAST_MERCHANT_ID`, `PAYFAST_SECURED_KEY`, add `payfast` to `ENABLED_PAYMENT_GATEWAYS` | same as above |
| 7 | **TCS** courier | TCS corporate account | `TCS_API_USERNAME`, `TCS_API_PASSWORD`, `TCS_COST_CENTER_CODE` | `GET /api/v1/orders/couriers/status` |
| 8 | **Leopards** courier | Leopards account | `LEOPARDS_API_KEY`, `LEOPARDS_API_PASSWORD` | same |
| 9 | **PostEx** courier | PostEx merchant | `POSTEX_API_TOKEN` | same |
| 10 | **M&P** courier | M&P account | `MP_API_KEY`, `MP_ACCOUNT_NO` | same |
| 11 | **Photo storage** (optional; Postgres works today) | Cloudflare R2 or AWS S3 | `MEDIA_STORAGE_PROVIDER=r2` or `s3`, `S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_PUBLIC_BASE_URL` | upload a product photo from the seller dashboard |
| 12 | **Real visual image search** | A vision embedding model (e.g. CLIP/SigLIP, self-hosted or API) + `pgvector` on PostgreSQL | **Not wired yet** — needs a small adapter in `image_search_service.py` and a migration for a vector column | Today’s search compares colours only and says so |

## Payment notes (important)
- Online payments are verified **only** through signed webhooks (`POST /api/v1/payments/webhook/{gateway}`, HMAC checked in constant time). Test every gateway in its sandbox before enabling it for buyers.
- Cash on delivery stays available whatever is enabled.
- The payment-protection ledger is a record-keeping foundation, **not** regulated escrow. Holding buyer funds needs a licensed partner.

## Frontend (public values only)
`frontend/.env.local`: `VITE_SUPPORT_EMAIL`, `VITE_SUPPORT_PHONE`, `VITE_SOCIAL_FACEBOOK`, `VITE_SOCIAL_INSTAGRAM`, `VITE_SOCIAL_X`. Every `VITE_` value is visible to visitors; never put secrets there.

## First admin
`python -m app.cli create-admin --email you@example.pk --full-name "Your Name"` — the admin then verifies the e-mail with a code (printed in the API log while `EMAIL_BACKEND=console`).
Add `--verified` only if you, as the server operator, vouch for the address (for example before SMTP is set up).
