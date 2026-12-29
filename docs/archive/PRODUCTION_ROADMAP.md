# AUTOforYOU — Roadmap to production

> A document for the project owner. It is written in plain language — without code.

---

## What is checked AUTOMATICALLY now (every time the code changes)

Run: `python manage.py test` → 199 tests → all green.

| What we check | How exactly |
|---|---|
| **Registration with consent** | A new user registers → signs in → sees their profile. Without the tick «Погоджуюсь» (I agree) — registration is blocked. |
| **Cost calculator** | A request for a real case (Copart broker, petrol 2.0L 2018, $5 000) → the response contains all items (auction fee, freight, excise, VAT, pension) → the total matches the sum. The flag `is_estimate=true` is always set. |
| **LiqPay payment** | Creating a payment → a valid callback → the listing is unlocked. Wrong signature → rejected, the listing is not touched. Repeated callback → the payment is not doubled (idempotency). |
| **B2B gating** | An ordinary buyer → 403 on the B2B board and 404 on a wholesale lot. A verified dealer → access. An administrator → access. |
| **Dealer application** | Submitting an application → the administrator approves it → the flag `is_verified_dealer=True` → the dealer gets access to wholesale lots. |
| **Limit of paid APIs** | After exceeding the limit of requests to the car registry (Opendatabot) → the server returns 429 Too Many Requests. |
| **Legal consent** | Registration without the tick → 400. With the tick → the consent date is written to the database. |
| **JWT security** | Sign-out → the refresh token is revoked and no longer works. |
| **Copart/IAAI tariffs** | 50 tiers of fees checked by formula (Copart $5 000 broker → $504 total). |
| **Frontend build** | `npx tsc --noEmit` → 0 TypeScript errors. |

---

## What the owner checks BY HAND before launch

### LiqPay payment in sandbox mode

This is the only thing that cannot be fully checked by an autotest — a real LiqPay sandbox and a public URL are needed.

#### Step 1. Get LiqPay test keys

1. Go to **liqpay.ua** → «Кабінет» (Cabinet) → «Технічні налаштування» (Technical settings) → «Тестовий режим» (Test mode).
2. There will be two keys:
   - **Public key** — starts with `sandbox_i` (or something similar)
   - **Private key** — a long string
3. Save both keys.

#### Step 2. Enter them into `.env` on the server

```env
LIQPAY_PUBLIC_KEY=your_sandbox_public_key
LIQPAY_PRIVATE_KEY=your_sandbox_private_key
LIQPAY_SANDBOX=true
```

> ⚠️ While `LIQPAY_SANDBOX=true`, no real money is charged. Switch to `false` only after the final check.

#### Step 3. Run the server on a public domain

LiqPay sends the callback (payment notification) to your server. It **cannot reach `localhost`** — a public address on the internet is needed.

Options:
- **Option A (recommended):** deploy to a server straight away (Railway, VPS) — then you get a public URL automatically.
- **Option B (for a local check):** use `ngrok` — a tool that creates a public tunnel to your computer.

**How to use ngrok for a local test:**

```bash
# 1. Install ngrok: https://ngrok.com/download
# 2. Run (while Django is running on port 8000):
ngrok http 8000
# 3. ngrok will show a URL like https://abc123.ngrok.io
# 4. Enter it in .env:
# SERVER_URL=https://abc123.ngrok.io/api/v1/payments/liqpay/callback/
```

#### Step 4. Make a test payment

1. Create a listing (or choose an existing one).
2. Press the payment button → you will get to the LiqPay page.
3. Enter the **LiqPay test card:**
   - Number: **4242 4242 4242 4242**
   - Expiry date: any future date (for example, 12/26)
   - CVV: **any 3 digits** (for example, 123)
4. Confirm the payment.

#### Step 5. Check the result

- In the **LiqPay personal account** → «Транзакції» (Transactions) a test transaction with the status «Успішно» (Successful) should appear.
- In the **database** (or in the Django admin → Payments) the payment should become `completed`.
- The listing that was paid for should change its status to `in_stock`.

#### Step 6. Switch to live keys (only after a successful check)

```env
LIQPAY_PUBLIC_KEY=your_live_public_key
LIQPAY_PRIVATE_KEY=your_live_private_key
LIQPAY_SANDBOX=false
```

> ⚠️ After this — real money. First make sure of the sandbox.

---

## What cannot yet be checked automatically before launch

| Item | Status | What is needed |
|---|---|---|
| Live LiqPay payment via sandbox | ⚠️ **Manual check needed** | Sandbox keys + a public URL (see the instructions above) |
| NBU rate (updated daily) | ⚠️ Celery + Redis | Set up a cron task on the server |
| Telegram bot (notifications) | ⚠️ Bot token | Insert `TELEGRAM_BOT_TOKEN` into `.env` |
| Opendatabot (UA car registry) | ⚠️ API key | Buy a key at opendatabot.ua |
| Import of auction lots (Apify) | ⚠️ Apify token | Register at apify.com |
| Legal pages | ⚠️ Lawyer | Three templates are ready, a check by a lawyer is needed before publication |
| Real freight tariffs | ⚠️ Broker | UsLandRoute, OceanFreight, EuToUa — to be clarified with the broker |

---

## Final checklist before «GO LIVE»

- [ ] LiqPay sandbox: the test payment went through successfully
- [ ] Celery + Redis is running on the server (the NBU rate update works)
- [ ] `LIQPAY_SANDBOX=false` and the live keys are entered in the production `.env`
- [ ] `DEBUG=false` in the production `.env`
- [ ] `SECRET_KEY` is a random string in the production `.env` (not the default one)
- [ ] `ALLOWED_HOSTS=yourdomain.com` is entered
- [ ] `CORS_ALLOWED_ORIGINS=https://yourdomain.com` is entered
- [ ] SSL certificate is installed (HTTPS)
- [ ] Legal pages are checked by a lawyer and removed from noindex
- [ ] Freight tariffs are agreed with the broker and updated in the DB
- [ ] The 2026 subsistence minimum in `seed_rates.py` is current
- [ ] `python manage.py test` → 199 tests OK before each deployment

---

## What is next (prompt 15 — DevOps and deployment)

- Docker Compose: `web` (Django) + `worker` (Celery) + `beat` (Celery Beat) + `bot` (Telegram) + `nginx`
- `Dockerfile`, `.dockerignore`, environment variables via `.env`
- `deploy.sh` — an update script: `git pull → migrate → collectstatic → restart`
- Instructions for deployment to Railway / VPS (Ubuntu)
