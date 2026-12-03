# PakFind Backend Configuration Guide

All settings are loaded via `app/core/config.py` (`Settings(BaseSettings)` from `.env` and environment variables).

## 1. Database Isolation (CRITICAL)
- `DATABASE_URL` / `POSTGRES_DB`: Primary database (`pakfind_dev`). **Never** run destructive test scripts or unapproved migrations against `pakfind_dev`.
- `TEST_DATABASE_URL` / `POSTGRES_TEST_DB`: Isolated test database (`pakfind_test`). All integration tests and development migrations verify `SELECT current_database() == 'pakfind_test'` before mutating.

## 2. AI & Discovery Settings
- `LLM_PROVIDER`: `"none"` (default), `"openai"`, or `"gemini"`.
- `LLM_API_KEY`: Optional API key. When unset, Assistant A & Assistant B operate in deterministic catalog mode and report `ai_capability_status="pending_external_ai"`.
- `LLM_MODEL`: Optional model identifier.
- `MAX_SEARCH_IMAGE_BYTES`: Default `5242880` (5 MiB).
- `URL_SEARCH_TIMEOUT_SECONDS`: Default `8`.
- `URL_SEARCH_MAX_BYTES`: Default `1048576` (1 MiB).

## 3. Payment & Courier Settings
- `ENABLED_PAYMENT_GATEWAYS`: Default `"cod"`. Online gateways (`jazzcash`, `easypaisa`, `payfast`, `card`) require contracted merchant credentials and HMAC secrets before activation.
- Courier adapters (`TCS`, `Leopards`, `PostEx`) require `TCS_API_*`, `LEOPARDS_API_*`, or `POSTEX_API_TOKEN` credentials.

## 4. Email & SMS
- `EMAIL_BACKEND`: `"console"` (dev), `"smtp"`, or `"disabled"`.
- `SMS_BACKEND`: `"console"` (dev), `"twilio"`, or `"disabled"`.
- Outside development (`ENVIRONMENT` not in `dev`/`test`/`local`), insecure default secrets and `console` email/SMS backends are rejected at startup.
