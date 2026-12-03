# PakFind Setup Guide (Windows and Linux/macOS)

Two parts run side by side on your computer:

| Part | Folder | Address |
| --- | --- | --- |
| API (FastAPI + PostgreSQL) | `backend/` | http://localhost:8000 (docs at `/api/v1/docs`) |
| Website (React) | `frontend/` | http://localhost:3000 |

## 1. Install once

- Python 3.13, Node.js 20 or newer (24 works), PostgreSQL 16 or newer (18 works), Git.
- You need the password of the PostgreSQL `postgres` user. If you have forgotten it, see "Forgotten PostgreSQL password" at the end.

## 2. Get the code

```powershell
cd "C:\Users\HK HUB\OneDrive\Documents\PakFind"
git switch dev/backend-remediation
git pull --ff-only origin dev/backend-remediation
```

## 3. Start PostgreSQL (Windows)

PostgreSQL runs as a Windows service. Check it, and start it if it is stopped (PowerShell **as Administrator** for `Start-Service`):

```powershell
Get-Service postgresql*
Start-Service postgresql-x64-18      # use the exact name shown by the previous command
```

## 4. Database

Create the two databases (enter the `postgres` password when asked):

```powershell
createdb -h localhost -U postgres pakfind_dev
createdb -h localhost -U postgres pakfind_test
```

If `pakfind_dev` already exists and holds data you care about, **back it up first** and check that the file is not empty:

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\PakFind_backups"
pg_dump -h localhost -p 5432 -U postgres -d pakfind_dev -Fc -f "$env:USERPROFILE\PakFind_backups\pakfind_dev_before_upgrade.dump"
Get-Item "$env:USERPROFILE\PakFind_backups\pakfind_dev_before_upgrade.dump"
```

## 5. API (virtual environment, migrations, seed data, server)

```powershell
cd "C:\Users\HK HUB\OneDrive\Documents\PakFind\backend"
py -3.13 -m venv .venv                         # only the first time
.venv\Scripts\Activate.ps1                     # every new terminal; the prompt then starts with (.venv)
pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env                    # only the first time; never commit .env
```

If PowerShell refuses to run `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

Open `backend\.env` and set at least `POSTGRES_PASSWORD` (your real PostgreSQL password). Keep `ENVIRONMENT=development`, `EMAIL_BACKEND=console` and `SMS_BACKEND=console` until you set up real e-mail (section 8): codes are then printed in the API window instead of being sent.

```powershell
alembic current                                # shows the database version (empty for a new database)
alembic upgrade head                           # applies migrations; the head is f0a1b2c3d4e5 (Batch 10)
python -m app.cli seed-catalog                 # roles, categories, brands (safe to repeat)
python -m app.cli seed-demo                    # optional: labelled sample storefront with 12 products
python -m app.cli create-admin --email you@example.pk --full-name "Your Name"
uvicorn app.main:app --reload                  # http://localhost:8000/api/v1/docs
```

`create-admin` asks for the password (it is never typed on the command line). Since Batch 10 **every account must verify its e-mail before it can log in, administrators included**: open http://localhost:3000/login, log in, and the site takes you to the code screen. Choose "Send a new code"; with `EMAIL_BACKEND=console` the code appears in the API window (see section 7).

Linux/macOS: use `python3.13 -m venv .venv && source .venv/bin/activate` and `cp .env.example .env`.

## 6. Website

In a second terminal:

```powershell
cd "C:\Users\HK HUB\OneDrive\Documents\PakFind\frontend"
npm ci                                          # only after a pull that changed package-lock.json
npm run dev                                     # http://localhost:3000
```

## 7. Finding verification codes locally (console e-mail)

With `EMAIL_BACKEND=console`, the API window prints each e-mail:

```
[console e-mail] to=you@example.com subject=Verify Your PakFind Account
Assalam-o-Alaikum ...
    482913
```

The six-digit line is the code. Codes last 10 minutes, work once and stop after 5 wrong attempts. This printing only happens in development; production refuses to start with `console`.

## 8. Real e-mail delivery (needs your account)

Put these in `backend\.env` (never in Git), restart `uvicorn`, then send a test e-mail:

| Setting | Gmail (good for testing) | Brevo (free tier, better for a real site) |
| --- | --- | --- |
| `EMAIL_BACKEND` | `smtp` | `smtp` |
| `SMTP_HOST` | `smtp.gmail.com` | `smtp-relay.brevo.com` |
| `SMTP_PORT` | `587` | `587` |
| `SMTP_SECURITY` | `starttls` | `starttls` |
| `SMTP_USER` | your Gmail address | the SMTP login shown in Brevo |
| `SMTP_PASSWORD` | a 16-character **app password** | an SMTP key |
| `SMTP_SENDER` | your Gmail address | a sender address you verified in Brevo |
| Where to get it | Google Account → Security → 2-Step Verification (must be on) → App passwords | brevo.com → sign up → SMTP & API → SMTP |

```powershell
python -m app.cli send-test-email --to you@example.com
```

"Accepted by the SMTP server" means the provider took the message; look in the inbox (and spam folder) to confirm it arrived. Then register a new account on the website: the code arrives by e-mail with the subject "Verify Your PakFind Account".

SMS (phone verification) works the same way with `SMS_BACKEND=twilio` and `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_FROM_NUMBER` or `TWILIO_MESSAGING_SERVICE_SID` from https://console.twilio.com.

## 9. Tests

```powershell
# backend (venv active); uses pakfind_test, which it empties
cd "C:\Users\HK HUB\OneDrive\Documents\PakFind\backend"
$env:STRICT_DB=1; pytest -q
# frontend
cd "C:\Users\HK HUB\OneDrive\Documents\PakFind\frontend"
npm run lint; npm run typecheck; npm test; npm run build
```

End-to-end browser test (needs the API running with its output saved to a file, and Playwright):

```powershell
# terminal 1, in backend: uvicorn app.main:app *> api.log
# terminal 2, in frontend:
npm i --no-save playwright@1.56.1; npx playwright install chromium
$env:E2E_API_LOG="..\backend\api.log"; $env:E2E_ADMIN_EMAIL="you@example.pk"; $env:E2E_ADMIN_PASSWORD="<your admin password>"; npm run e2e
```

## Forgotten PostgreSQL password (Windows)

This changes a PostgreSQL setting file for a few minutes. Run PowerShell **as Administrator**, adjust `18` to your version:

1. Copy `C:\Program Files\PostgreSQL\18\data\pg_hba.conf` to `pg_hba.conf.bak`.
2. In `pg_hba.conf`, change `scram-sha-256` to `trust` on the `127.0.0.1/32` and `::1/128` lines.
3. `Restart-Service postgresql-x64-18`
4. `psql -h localhost -U postgres -c "ALTER USER postgres PASSWORD 'choose-a-new-password';"`
5. Restore the backup file over `pg_hba.conf`, then `Restart-Service postgresql-x64-18` again.
6. Put the new password in `backend\.env` as `POSTGRES_PASSWORD`.
