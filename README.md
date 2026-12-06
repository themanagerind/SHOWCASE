# SHOWCASE

Online storefront PWA for offline retailers in India. **Read [SPEC.md](SPEC.md) first** — it is the single source of truth.

## Community Marketplace (9a listings and 9b WhatsApp contact built; safety tools next)

Besides retailer shops, people buy and sell their own used items from their personal account (at most 5 active
listings, free, 30 days each). Open it from the card at the bottom of **Nearby** or **Profile** (`/market`).

- **Listing**: title, price, 1–5 photos and condition are required; everything else is optional — category, brand,
  model, year bought, bill/warranty, fixed or negotiable price, and extras for some categories (mobiles: storage/RAM;
  cars & bikes: km, fuel, owner; furniture: material; fashion: size).
- **Location**: posting needs location permission; buyers pick a distance of 2/5/10/20/30 km (30 km is the maximum)
  and see only the area and an approximate distance, never the address.
- **Contact**: no in-app chat. A "Chat on WhatsApp" button below the photos opens WhatsApp to the seller's login
  number with a ready message. The seller can turn it off per listing (on by default). The number is given only when
  a buyer taps the button (30 a day per person), never in listing, search or profile data.
- **Photos** are shrunk on the phone and re-saved by the server without hidden GPS data.
- **Next (9c)**: reports, admin queue and prohibited items.

Full rules: [SPEC.md §4.13](SPEC.md).

## Run with Docker

```bash
cp .env.example .env          # fill in real values (openssl rand -hex 32 for JWT_SECRET)
docker compose up --build     # App: http://localhost:3000  API docs: http://localhost:8001/docs
```

## Test server (staging)

For testers before launch: no real SMS (fixed OTP for your listed numbers only), mock THE-MANAGER, Razorpay test
mode, and a "TEST MODE" strip on every page. In `.env` set `ENV=staging`, `SMS_PROVIDER=test`,
`TEST_PHONES=["98XXXXXXXX", ...]`, `TEST_OTP_CODE=<6 digits>`, `PUBLIC_API_URL`, `THE_MANAGER_API_KEY` (any value; the mock
uses the same) and Razorpay **test** keys, plus strong secrets as for production. Then:

```bash
docker compose -f docker-compose.yml -f docker-compose.staging.yml up --build -d
```

Testers log in with a listed number and the fixed code; any other number is refused. Rules: SPEC.md §12.

## Backend development

```bash
cd backend
python3.13 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements-dev.lock
# requirements*.lock pin the exact, hash-checked versions the tests pass with (Docker uses requirements.lock).
# After changing pyproject.toml: uv pip compile pyproject.toml --python-version 3.13 --generate-hashes -o requirements.lock
#   (and with --extra dev -o requirements-dev.lock), then run the tests.
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --port 8001
```

## Tests

Tests need PostgreSQL with PostGIS and run against the real Alembic migration (database `showcase_test`, override with `TEST_DATABASE_URL`).

```bash
cd backend && .venv/bin/pytest
```

## Frontend development

```bash
cd frontend && npm install
npm run dev                   # http://localhost:3000 (expects the API on :8001)
npm run typecheck && npm run build
```

Demo data for local testing: `cd backend && .venv/bin/python -m scripts.seed_demo`, then open http://localhost:3000/sharma-electronics?src=qr (dev OTPs are printed in the API log).

Test accounts for every role (admin, support, customers, approved / pending / rejected shops) and a fixed OTP:

```bash
docker compose exec api python -m scripts.seed_roles   # prints the numbers and the TEST_PHONES line
```

Put `SMS_PROVIDER=test`, the printed `TEST_PHONES=[...]` and `TEST_OTP_CODE=123456` in `.env`, then
`docker compose up -d` again. Those numbers log in with 123456; other numbers are refused while this is on.

## Admin access

```bash
cd backend && .venv/bin/python -m scripts.create_admin --phone 98XXXXXXXX            # SUPER_ADMIN
cd backend && .venv/bin/python -m scripts.create_admin --phone 98XXXXXXXX --role SUPPORT
```

The admin logs in with OTP like everyone else and gets an **Admin** link (`/admin`).

## Online payments (Razorpay)

Set `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` and `RAZORPAY_WEBHOOK_SECRET` in `.env`, and in the Razorpay
dashboard add a webhook to `https://<api-host>/api/v1/webhooks/razorpay` for `payment.captured`.
Until the keys are set, retailers see "pay the Showcase team by UPI" and admins record payments manually.

## THE-MANAGER wallet codes (local testing)

```bash
cd backend && MOCK_TM_KEY=dev-shared-key .venv/bin/uvicorn scripts.mock_the_manager:app --port 8000
# Showcase .env: THE_MANAGER_BASE_URL=http://localhost:8000  THE_MANAGER_API_KEY=dev-shared-key
```
Demo codes: `DEMO1500` (₹1,500), `DEMO0500`, `SHOP2500`, `TINY0100`. For production set the real THE-MANAGER URL and the
shared key (same value as THE-MANAGER's `ECOM_STORE_API_KEY`).

## THE-MANAGER resident prefill (local testing)

With the same mock running, open `http://localhost:8000/dev/shop-now?mobile=9123456789` — it acts as the
"Shop Now" button: a 5-minute single-use token, then Showcase `/welcome` → login with the number filled in →
OTP → profile form filled from THE-MANAGER → Save → nearby shops. Contract for THE-MANAGER:
`docs/integrations/the-manager-prefill.md`. Without THE-MANAGER configured, `/welcome` falls back to the normal signup.
