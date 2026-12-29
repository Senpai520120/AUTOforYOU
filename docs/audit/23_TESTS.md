# Audit: 23 — Tests (cross-cutting plan)

Branch `finish-site` @ `d4cbfab`, 2026-09-25. Phase C. The code was not changed; tests were not run in this phase.
Sources: `docs/BRIEF.md` §3 and §5, `docs/audit/13_tests.md` (main entry), sections "Tests" of packages 01–12, section "Actual runs" in `STATUS.md`.

Markers in the column "When": **N** — the function already exists, the test can be written now; **F** — first the function or a fix is needed, the test is written together with it.

---

## 1. Actual runs

Carried over from `STATUS.md` unchanged.

| Check | Status | Result |
|---|---|---|
| `python manage.py test` | done | `DATABASE_URL= REDIS_URL= .venv/Scripts/python.exe manage.py test` → **Ran 433 tests in 325.8s, OK**. Via `venv/` (a second environment in the root) it fails on import: `No module named 'celery'`. |
| `npm run build` | done | exit 0, Next 16.2.9, 27 pages; `/sitemap.xml` is pre-rendered at build time (revalidate 1h). |
| `npx tsc --noEmit` | done | exit 0, no errors. |
| Playwright e2e | not run | `docker compose up -d --build` → backend in a restart loop: `exec /app/docker/entrypoint.sh: no such file or directory`. Cause: `core.autocrlf=true`, no `.gitattributes`, the working copies of `docker/entrypoint.sh` and `deploy.sh` with CRLF (`git ls-files --eol` → `i/lf w/crlf`). On Windows the stack from a fresh build does not come up; in CI (Linux) it is not reproduced. The code was not changed per the audit condition. |

Conclusions for the plan:
- the working environment is `.venv/`. The `venv/` environment is broken (no `celery`); it must be deleted or described in the README (stage 0);
- tests are run with empty `DATABASE_URL` and `REDIS_URL`. Otherwise Postgres and Redis from `.env` are used, see 13-C2;
- e2e on Windows is blocked by CRLF. A `.gitattributes` with `*.sh text eol=lf` is needed (12-Q14), this is the first step of stage 0.

---

## 2. Coverage map

Django — number of `def test_` (13_tests.md). E2E — number of Playwright tests that touch the direction (one test may belong to two directions).

| Application / direction | Django | E2E | What is covered | Main gaps |
|---|---:|---:|---|---|
| `users` (accounts, dealers, B2B gating) | 38 (+≈10 in `tests/test_e2e.py`) | 5 `register` + 4 `negative` + 5 `test-1` | Registration with consent, JWT logout/blacklist, ban on escalation of `role`/`is_staff`, dealer application, B2B gating | `me/calculations`, `me/shipments`, `me/trusted-shops`, `dealers/application`: not a single test (13-S2). No e2e for login, logout and the personal cabinet. The §3 functions do not exist, nor the tests (13-S7) |
| `pricing` (calculator) | 64 (+9 API in `tests/test_e2e.py`) | 4 `catalog` + 5 `negative` | Excise, duty, VAT, EV/PHEV, `Decimal`, IAAI boundaries on the seed, cache, NBU rate task, `is_estimate` | Empty tariffs → "not configured" (422). `valid_from/valid_to` and overlaps (02-Q4). Rate ≤ date (02-Q5). `Calculation` snapshot. `GET /rates/`. False "tier boundaries" (13-Q6). No broker requests at all (02-Q1) |
| `integrations` | 46 | 0 | Opendatabot without key/with mock, registry cache, lot import, task idempotency, 401 on the VIN report | Three tests without a mock of a paid API (13-S9). NHTSA decode, Apify with a token, leak of `apikey` in an error (03-S1), integration status in the admin |
| `listings`, `vehicles`, `shipments` (import) | 12 + 0 + 10 | 2 `catalog` + 1 `ssr` | Wholesale detail 404, N+1, CHECK constraints, container isolation | `listings/create` to any logged-in user (04-S1). VIN via `/vehicles/` (13-S5). `vehicles/tests.py` is empty. No e2e for B2B, lot card, containers |
| `local_listings` (C2C) | 87 | 1 `ssr` + links in `home`/`test-1` | Submission, moderation, owner rights, photos (type, limit 15), term, promotion, contact, anti-spam, ban, visibility | Size and substitution of photos, EXIF (13-S8). Anonymous on PATCH/DELETE/promote. Falsely green 13-Q5. Not a single e2e scenario for C2C |
| `favorites` / `saved_searches` / `notifications` | 28 (in `tests/`) | 0 | 401, isolation of lists, duplicates, saved search task | Someone else's `id` in `mark-read`, GET/PATCH of someone else's saved search, 401 for `favorites/status` and `unread-count` (13-S4). Someone else's pending item in favourites (05-S7). 13-Q8 |
| `reports` | 7 | 0 | Reports, 401, duplicate, on oneself | Admin actions `hide_listing`/`ban_reported_user` (13-S11) |
| `deals` | 31 | 0 | Deal and rating service, API happy path, 401 on the list | **`listing-buyers` with email without tests (13-S1, critical)**. Outsider on confirm/cancel/review via API (13-S3). 13-Q7 |
| `messaging` | 23 | 0 | Starting a dialogue, 401, 403 to someone else for reading and sending, counter | Anonymous on `conversations/<pk>/`. Anti-spam and throttling of replies (06-S6). Imported dialogues |
| `payments` (LiqPay) | 8 (+11 in `tests/test_e2e.py`, +10 in `local_listings`) | 0 | Checkout validation, callback signature, idempotency | Tests fix the amount from the client (13-S6, #24). Empty key (06-S1), someone else's `listing_unlock` (06-S2), amount check (06-S3), `sandbox` in production (06-S4) |
| `telegram_bot` | 41 | 0 | Runtime via a real webhook, linking, middleware, `send_notification`, webhook secret | `DELETE telegram/link/` without tests. Successful path of publishing to the channel, HTML escaping (07-S3), broker request (07-Q2) |
| `cars` (legacy) | 0 | 0 | — | Legacy `/api/calculate/` on hard-coded rates (04-S3) |
| Frontend: legal pages, SEO, cookie | — | 3 `register` + 4 `ssr` | Links to `/terms`/`/privacy`, 4 footer links, SSR without JS, sitemap contains `/ua` | Cookie banner (everywhere suppressed), `robots.txt`, `noindex`, canonical, mobile version, a11y |
| Infrastructure | 0 | 0 (indirectly the whole e2e stack in CI) | CI: migrations, openapi relevance, e2e on the docker stack | Security headers, HTTPS, `deploy.sh`, backups, CRLF in `*.sh` |

Total: **433 Django tests** (15 files, 2 empty) and **33 Playwright tests** (6 files, one project Desktop Chrome, without authorisation).

---

## 3. Matrix 401/403 for endpoints with personal data

From 13_tests.md. ✓ — the test exists, ✗ — it does not, ~ — partially, n/a — not applicable. Links to lines — in 13_tests.md.

| # | Endpoint | 401 | 403/404 to someone else | Closed by |
|---|---|:-:|:-:|---|
| 1 | `auth/profile/` | ✓ | n/a (escalation ✓) | — |
| 2 | `auth/me/calculations/` | ✗ | ✗ | 23-D6 |
| 3 | `auth/me/shipments/` | ✗ | ✗ | 23-D7 |
| 4 | `auth/me/trusted-shops/` | ✗ | ✗ | 23-D8 |
| 5 | `auth/me/trusted-shops/<pk>/` | ✗ | ✗ (IDOR) | 23-D8 |
| 6 | `dealers/apply/` | ✓ | n/a | — |
| 7 | `dealers/application/` | ✗ | ✗ | 23-D9 |
| 8 | `local/listings/<pk>/` PATCH/DELETE | ✗ | ✓ | 23-D14 |
| 9 | `local/listings/<pk>/contact/` | ✓ | ✓ | — (limit: 23-D80) |
| 10 | `local/listings/<pk>/images/` | ✓ | ✓ | — |
| 11 | `…/images/<img_id>/` | ✗ | ~ (photo of someone else's listing via one's own `pk` ✗) | 23-D14 |
| 12 | `local/listings/<pk>/promote/` | ✗ | ✓ | 23-D14 |
| 13 | `local/my-listings/` | ✓ | ✓ | — |
| 14 | `messages/start/` | ✓ | n/a | — |
| 15 | `messages/conversations/` | ✓ | ✓ | — |
| 16 | `messages/conversations/<pk>/` | ✗ | ✓ | 23-D11 |
| 17 | `messages/unread-count/` | ✓ | n/a | — |
| 18 | `deals/` | ✓ | ✗ | 23-D10 |
| 19 | `deals/<pk>/confirm\|cancel\|review/` | ✗ | ~ (service only) | 23-D10 |
| 20 | `deals/listing-buyers/<id>/` (**buyers' email**) | ✗ | ✗ | **23-D5** |
| 21 | `favorites/` | ✓ | ✓ | — (someone else's pending: 23-D15) |
| 22 | `favorites/status/` | ✗ | n/a | 23-D12 |
| 23 | `notifications/` | ✓ | ✓ | — |
| 24 | `notifications/mark-read/` | ✗ | ✗ | 23-D12 |
| 25 | `notifications/unread-count/` | ✗ | n/a | 23-D12 |
| 26 | `saved-searches/` | ✓ | ✓ | — |
| 27 | `saved-searches/<pk>/` | ✗ | ~ (DELETE ✓, GET/PATCH ✗) | 23-D13 |
| 28 | `payments/liqpay/checkout/` | ✓ | n/a (someone else's `listing_unlock` ✗) | 23-D72 |
| 29 | `shipments/`, `/<pk>/` | ✓ | ✓ | — |
| 30 | `reports/` | ✓ | n/a | — |
| 31 | `telegram/link-token/` | ✓ | n/a | — |
| 32 | `telegram/link/` DELETE | ✗ | n/a | 23-D91 |
| 33 | `vehicles/<vin>/report/`, `/registry/` | ✓ | n/a | — |
| 34 | `b2b/board/`, wholesale detail | ✓ | ✓ | — |
| 35 | `listings/create/` | ✗ | ✗ (role) | 23-D49 |
| 36 | `vehicles/`, `/<pk>/` (VIN, AllowAny) | ✗ | ✗ | 23-D16 |

Fully closed 15 of 36, without a single test 9 (№ 2, 3, 4, 5, 7, 20, 32, 35, 36), partially 12. The requirement of brief §3 is not met. After 23-D5…D16, D49, D72, D91 the matrix is closed entirely. New endpoints of stage 1 (export, deletion, password reset, broker requests) are added to the matrix at once with 401/403 tests: 23-D29, D30, D38.

---

## 4. Missing Django tests by brief stages

### Stage 0 — Foundation (stable test environment)

| ID | What to check | File | When | From |
|---|---|---|:-:|---|
| 23-D1 | Safeguard: under the test runner `OPENDATABOT_API_KEY`, `APIFY_TOKEN`, `CARVERTICAL_*`, `LIQPAY_*`, the SMTP account are empty, as already done for Telegram. The test fails if a key from `.env` has leaked | `core/tests.py` (new) + `core/settings.py` | F | 13-C1, 13-S9 |
| 23-D2 | Safeguard: in tests the cache is `LocMemCache`/`DummyCache`, `CELERY_TASK_ALWAYS_EAGER=True` even when `REDIS_URL` is set | `core/tests.py` | F | 13-C2 |
| 23-D3 | Isolation of the tariff cache: after a class with the seed in `setUpClass`, the next test with empty tariffs does not see the old tiers (common base class with `cache.clear()` in `setUp`) | `pricing/tests.py` | N | 13-Q13 |
| 23-D4 | Telegram safeguard: after each test the `Update.event_type` cache is empty. The cleanup is moved to a common base class or `tearDownModule` | `telegram_bot/tests.py` | N | 07 (`Update.event_type` pitfall) |

Not a test, but part of stage 0: a common `tests/factories.py` instead of helpers copied into 9 files (13-Q12), and moving `setUpClass` + `call_command` to `setUpTestData` (13-Q15).

### Stage 1 — Security and accounts

| ID | What to check | File | When | From |
|---|---|---|:-:|---|
| 23-D5 | `deals/listing-buyers/<id>/`: anonymous → 401, outsider → 403, owner → only their own buyers, staff → 200. The response has no email | `deals/tests.py` | N | 13-S1, 06-S5, 10-S3 |
| 23-D6 | `auth/me/calculations/`: 401, user A does not see calculations of B | `users/tests.py` | N | 13-S2, 02 |
| 23-D7 | `auth/me/shipments/`: 401, isolation | `users/tests.py` | N | 13-S2 |
| 23-D8 | `auth/me/trusted-shops/` and `<pk>/`: 401, GET/PATCH/DELETE of someone else's → 404 | `users/tests.py` | N | 13-S2 |
| 23-D9 | `dealers/application/`: 401, only one's own application is returned | `users/tests.py` | N | 13-S2 |
| 23-D10 | Deals API: anonymous on confirm/cancel/review → 401, outsider → 403/404, `/deals/` does not show someone else's deals | `deals/tests.py` | N | 13-S3 |
| 23-D11 | `messages/conversations/<pk>/`: anonymous on GET/POST → 401 | `messaging/tests.py` | N | 13 (matrix № 16) |
| 23-D12 | `notifications/mark-read` with someone else's `id` does not change the status of someone else's notification; `notifications/unread-count` and `favorites/status` → 401 | `tests/test_favorites_notifications_saved_searches.py` | N | 13-S4 |
| 23-D13 | `saved-searches/<pk>/`: anonymous → 401, GET/PATCH of someone else's → 404 | same place | N | 13-S4, 05 |
| 23-D14 | Local listings: anonymous on PATCH/DELETE/promote/`images/<img_id>` → 401; photo of someone else's listing via one's own `pk` → 404 | `local_listings/tests.py` | N | 13 (matrix № 8, 11, 12) |
| 23-D15 | Favourites: someone else's pending/rejected/hidden is not added and does not reveal the title, price and photo; non-existent `listing_id` → 400 | `tests/test_favorites…py` | F | 05-S7, 05 |
| 23-D16 | `/vehicles/` and `/<pk>/`: anonymous and buyer do not receive the VIN of wholesale and container cars | `vehicles/tests.py` | F | 13-S5, 04-S2 |
| 23-D17 | `owner_name` with empty first and last name does not contain part of the email (list, detail) | `local_listings/tests.py` | F | 05-S3, 10-S1 |
| 23-D18 | The counterparty's email is absent from `DealUserSerializer`, `ParticipantSerializer` and the notification text | `deals/tests.py`, `messaging/tests.py` | F | 06-S5, 08-S11 |
| 23-D19 | C2C photos: a file larger than the limit → 400; text/HTML with `image/jpeg` → 400 (check via Pillow); EXIF GPS is absent after upload; the file name is replaced | `local_listings/tests.py` | F | 13-S8, 05-S1, 05-S2 |
| 23-D20 | Login via cookie: `Set-Cookie` HttpOnly/Secure/SameSite, no tokens in the response body; a request with the cookie without CSRF → 403 | `users/tests.py` | F | 01-S1, 08-S1, 08-S3, 13-S7 |
| 23-D21 | Refresh rotation: reuse of the old refresh → 401. `logout` blacklists only its own refresh, the SimpleJWT exception text does not reach the client | `users/tests.py` | N | 08-Q1, 01-S13 |
| 23-D22 | Login attempts limit: the N-th failure → 429 or blocking by account even from different IPs, unblocking by time, the response does not reveal whether the account exists | `users/tests.py` | F | 01-S2 |
| 23-D23 | Throttling is not bypassed by substituting `X-Forwarded-For` (after `NUM_PROXIES`) | `core/tests.py` | F | 12-S9 |
| 23-D24 | Real limits: `override_settings` with a small limit for `expensive`, `contact`, `messages` → a request over the limit gets 429 | `integrations/tests.py`, `local_listings/tests.py`, `messaging/tests.py` | N | 13-Q11 |
| 23-D25 | Password reset: the email goes out (locmem), the link is one-time, expires, the response is the same for an existing and a non-existent email | `users/tests.py` | F | 01-S3, 08-S5 |
| 23-D26 | Password change: the old password is required, all previous refresh tokens go to the blacklist | `users/tests.py` | F | 01-S3 |
| 23-D27 | Email confirmation: the link sets `is_email_verified`, a repeated and someone else's link are rejected | `users/tests.py` | F | 01-S4, 08-S4 |
| 23-D28 | CAPTCHA in demo mode lets the request through. When CAPTCHA is on, a request without a token → 400 (registration, login, dealer application) | `users/tests.py` | F | 01-S5 |
| 23-D29 | Account deletion: anonymous → 401, data is anonymised, tokens are revoked, deals and messages of the other side are not deleted by cascade | `users/tests.py` | F | 01-S6, 11-S2, 06-S11 |
| 23-D30 | Data export: anonymous → 401, only one's own data, the export contains all models from 11-S3 (correspondence, deals, reviews, reports and others) | `users/tests.py` | F | 11-S2, 11-S3 |
| 23-D31 | Role broker: the broker sees requests and calculations, buyer and dealer → 403 | `users/tests.py` | F | 01-S7, 02-S6 |
| 23-D32 | Ban revokes refresh tokens, the old refresh → 401 | `users/tests.py` | F | 01-S12 |
| 23-D33 | Registration: weak password → 400, mismatch of `password2` → 400, the response to a duplicate email does not reveal whether the account exists | `users/tests.py` | N/F | 01, 01-S11 |
| 23-D34 | Audit of rights: bypass of `urlpatterns`, every API view has explicit `permission_classes` or is on the whitelist of public ones | `core/tests.py` | N | 01-S8 |
| 23-D35 | Swagger, Redoc and the schema with `API_DOCS_PUBLIC=false` → 401/403 for anonymous | `core/tests.py` | F | 01-S15 |
| 23-D36 | Phone format in the profile and in the dealer application: junk → 400 | `users/tests.py` | F | 01-S17 |

### Stage 2 — Import and broker requests

| ID | What to check | File | When | From |
|---|---|---|:-:|---|
| 23-D37 | Request after the calculation: 201; 400 without consent, without phone, with a wrong phone; throttling; the calculation is linked to the request | `pricing/tests.py` or a new requests application | F | 02-Q1, 09-Q1 |
| 23-D38 | Access to requests: anonymous → 401, buyer → 403, broker and admin → 200, the client sees only their own | same | F | 02-S6, 01-S7 |
| 23-D39 | The broker changes the request status (allowed transitions, a disallowed one → 400), the notification is queued via `on_commit` (mock) | same | F | 02-Q1, 07-Q2 |
| 23-D40 | Empty tariffs → 422 with a list `missing`, without 500 and without invented figures | `pricing/tests.py` | N/F | 02, 13 (item 8) |
| 23-D41 | Exception in the calculation → 500 without `str(exc)` in the body | `pricing/tests.py` | F | 02-S1, 09-S5 |
| 23-D42 | `Calculation` stores a frozen snapshot of inputs, rates and the actual rate date. In the admin the snapshot is read-only | `pricing/tests.py` | N/F | CLAUDE.md item 3, 02-S4, 02-Q10 |
| 23-D43 | A tariff with `valid_to` in the past and `valid_from` in the future is not applied; on overlap the newest one is applied | `pricing/tests.py` | F | 02-Q4 |
| 23-D44 | The rate is taken with a date ≤ `calculation_date`, the boundaries of `calculation_date` are checked | `pricing/tests.py` | F | 02-Q5, 02-Q14 |
| 23-D45 | Pension contribution: choice of the bracket at the thresholds 165× and 290×, the base of application | `pricing/tests.py` | F | 02-Q2 |
| 23-D46 | EV/PHEV via API without `battery_capacity_kwh` → 400 or an explicit warning, not excise 0 | `pricing/tests.py` | F | 02-Q3 |
| 23-D47 | `GET /pricing/rates/`: response per the owner's decision (public or 401) | `pricing/tests.py` | N | 02-S3 |
| 23-D48 | `POST /calculate/`: scope `expensive`, anonymous does not create a `Calculation` on every call | `pricing/tests.py` | F | 02-S2 |
| 23-D49 | `listings/create/`: buyer → 403, someone else's `calculation` → 400, `channel`/`status` are not set by the client | `listings/tests.py` | F | 04-S1, 07-S1, 02-S5, 13-S12 |
| 23-D50 | The public `ListingSerializer` does not return `seller` and `calculation` | `listings/tests.py` | F | 04-S5, 09-S4 |
| 23-D51 | Catalogue: `max_price=abc` → 400 or ignored, not 500 | `listings/tests.py` | N | 04 |
| 23-D52 | B2B: an expired urgent buyout is not sorted above the regular one | `listings/tests.py` | N | 04 |
| 23-D53 | Changing the container status creates a `TrackingEvent` and notifies watchers (mock of Telegram and email), an invalid transition is rejected | `shipments/tests.py` | N/F | 04 |
| 23-D54 | Admin actions of approving and revoking a dealer synchronise `is_verified_dealer`, a repeated application → 409 | `users/tests.py` | N | 04-S7, 13-S11 |
| 23-D55 | Photos `VehicleImage`/`TrackingEvent`: EXIF removed, size limit, name replaced | `vehicles/tests.py`, `shipments/tests.py` | F | 04-S4 |
| 23-D56 | Legacy `/api/calculate/` is removed (404/410) or does not use hard-coded rates | `cars/tests.py` | F | 04-S3 |

### Stage 3 — External integrations

| ID | What to check | File | When | From |
|---|---|---|:-:|---|
| 23-D57 | Opendatabot: on an HTTP error the response text and the log do not contain `apikey` | `integrations/tests.py` | F | 03-S1 |
| 23-D58 | A provider error is not cached, the cache TTL is respected | `integrations/tests.py` | F | 03-Q1 |
| 23-D59 | `VinDecodeView`/NHTSA (mock): parsing of the response, network error → a clear text without httpx details, `ErrorCode` of an invalid VIN, `%3F`/`%23` in the VIN are rejected | `integrations/tests.py` | N/F | 03-S3, 03-S6 |
| 23-D60 | `VinReportView`: without a key an honest "not configured", no plausible fake; demo flag in the response | `integrations/tests.py` | F | 03-S7 |
| 23-D61 | Apify with a token (httpx mock): success, empty result, error | `integrations/tests.py` | N | 03 |
| 23-D62 | Lot import: non-numeric `year`/`mileage`, repeated import after a change of the `Listing` status | `integrations/tests.py` | N | 03-Q3, 03-Q2 |
| 23-D63 | `upload_lot_photos`: size limit, a non-image is rejected, redirects to other hosts are not followed | `integrations/tests.py` | F | 03-S5 |
| 23-D64 | Management commands `import_lot` and `upload_lot_photos` (network mock) | `integrations/tests.py` | N | 03 |
| 23-D65 | Register: `raw` and `owners` are not returned to an ordinary user | `integrations/tests.py` | F | 03-S2 |
| 23-D66 | Contract of the adapters for each provider (NBU, NHTSA, carVertical, Opendatabot, Apify, LiqPay, SMTP, Telegram): empty key → `configured: false` without fake fields; a placeholder from `.env.example` → "not configured"; a `.env` variable switches the implementation | `integrations/tests.py` | F | 03, BRIEF §2 |
| 23-D67 | Integration status page in the admin: admin → 200, the others → 403 | `integrations/tests.py` | F | 03 |
| 23-D68 | NBU: an empty response is not swallowed silently, an outdated rate gives a warning, the demo rate is marked | `pricing/tests.py` | F | 02-Q13, 02-C8 |
| 23-D69 | SMTP: reset and confirmation emails go through the locmem backend; without SMTP setup — an honest status | `users/tests.py` | F | 13 (§5 item 3) |
| 23-D70 | Task logs do not contain `telegram_id` (`assertLogs`) | `integrations/tests.py` | F | 03-S4, 07-S9 |
### Stage 4 — Ads across Ukraine (C2C)

| ID | What to check | File | When | From |
|---|---|---|:-:|---|
| 23-D71 | Checkout: the sum is calculated by the server, the client's `amount` is ignored. Replaces the checks that fix #24 | `payments/tests.py`, `tests/test_e2e.py` | F | 13-S6, 06-S2 |
| 23-D72 | Checkout of `listing_unlock` for someone else's listing → 403; the client's `result_url` and `server_url` are ignored | `payments/tests.py` | F | 06-S2, 06-S7 |
| 23-D73 | Callback with an empty `LIQPAY_PRIVATE_KEY` is rejected | `payments/tests.py` | F | 06-S1 |
| 23-D74 | Callback with mismatched `amount`/`currency`/`action` is rejected | `payments/tests.py` | F | 06-S3 |
| 23-D75 | Status `sandbox` with `LIQPAY_SANDBOX=false` is not counted as a payment | `payments/tests.py` | F | 06-S4 |
| 23-D76 | Callback transitions: failed→completed does not apply the tariff again, `reversed` rolls back the effect, the response does not reveal details | `payments/tests.py` | F | 06-S8, 06-S13 |
| 23-D77 | Editing an expired ad and paying for RENEW move it to pending | `local_listings/tests.py` | F | 05-S4 |
| 23-D78 | Adding and deleting a photo in an active ad sends it to re-moderation | `local_listings/tests.py` | F | 05-S9 |
| 23-D79 | DELETE of an ad with deals or reports does not erase reviews and reports (soft delete) | `local_listings/tests.py` | F | 05-S5 |
| 23-D80 | Contact: 429 after the limit, viewing the phone is recorded in the journal | `local_listings/tests.py` | F | 05-S6 |
| 23-D81 | Filters: `price_min=abc` → 400, multi-currency prices | `local_listings/tests.py` | N | 05 |
| 23-D82 | Promotion: an inactive ad → 400, an unknown tariff → 404 (anonymous — in 23-D14) | `local_listings/tests.py` | N | 05 |
| 23-D83 | Saved search: broken JSON of filters does not break the task; an ad approved after the launch gets into the next run | `tests/test_favorites…py` | N | 05 |
| 23-D84 | Reports: on a hidden ad, a race of duplicates, brute-forcing ids; admin actions hide/ban/dismiss via the admin's `Client` | `reports/tests.py` | N/F | 05-S10, 13-S11 |
| 23-D85 | Deals: parallel confirmation of two deals, propose on sold, repeated offer after cancellation | `deals/tests.py` | N | 06 |
| 23-D86 | Messages: anti-spam in replies (hard/soft), limit of replies | `messaging/tests.py` | F | 06-Q1, 06-S6 |
| 23-D87 | Dialogues on import lots (`listing_type='import'`): visible only to the broker by role, not to any `is_staff` | `messaging/tests.py` | F | 06-S9, 13 |
| 23-D88 | The Telegram notification is queued via `on_commit` (mock `send_notification.delay`) | `messaging/tests.py`, `deals/tests.py` | N | 06 |
| 23-D89 | PATCH without `contact_phone` does not erase the phone; the owner sees their own phone in the owner serializer | `local_listings/tests.py` | N/F | 10-Q1, 10 |
| 23-D90 | VIN prefill: a separate throttle for anonymous, invalid VIN symbols → 400 | `local_listings/tests.py` | F | 05-S8 |

### Stage 5 — Telegram bot

| ID | What to check | File | When | From |
|---|---|---|:-:|---|
| 23-D91 | `DELETE telegram/link/`: 401; 400 "not linked"; 200 resets `telegram_id` and invalidates unused tokens | `telegram_bot/tests.py` | N/F | 07, 07-S6 |
| 23-D92 | Linking a `telegram_id` already taken by another account → a clear response, not 500 | `telegram_bot/tests.py` | N | 07-Q1 |
| 23-D93 | Linking token: two parallel updates — only one passes, a new token invalidates the old ones | `telegram_bot/tests.py` | F | 07-S4, 07-S6 |
| 23-D94 | `link-token` without `TELEGRAM_BOT_USERNAME` → `link: null`, POST → 405 | `telegram_bot/tests.py` | N | 07 |
| 23-D95 | `post_listing_to_channel` (Bot mock): `send_photo`, fallback to text, `TelegramRetryAfter`, choice of the B2B channel, wholesale without a B2B channel is not published to the general one | `telegram_bot/tests.py` | N/F | 07, 07-S2 |
| 23-D96 | HTML escaping of `make`/`model` in `/latest` and in the post | `telegram_bot/tests.py` | F | 07-S3 |
| 23-D97 | Auto-post only after moderation and via `on_commit`, the post is deleted on `sold` | `telegram_bot/tests.py` | N/F | 07 |
| 23-D98 | The broker request goes to the `chat_id` from the admin (mock); without setup — an honest status, the request is saved | `telegram_bot/tests.py` | F | 07-Q2, 02-Q1 |
| 23-D99 | `set_webhook` without a secret → `CommandError`, `unset_webhook` | `telegram_bot/tests.py` | N | 07 |
| 23-D100 | Webhook: invalid JSON → 400, an exception in the handler does not crash the process | `telegram_bot/tests.py` | N | 07 |
| 23-D101 | `send_notification` on `TelegramForbiddenError` (the user blocked the bot) | `telegram_bot/tests.py` | N | 07 |
| 23-D102 | Token admin: the token is not shown in full, `user`/`expires_at`/`used` are read-only | `telegram_bot/tests.py` | F | 07-S7 |

### Stage 6 — Design and UX

No separate Django tests are required. API errors in a clear format are covered by 23-D40 and 23-D41, the rest is checked by Playwright (section 5).

### Stage 7 — Launch readiness

| ID | What to check | File | When | From |
|---|---|---|:-:|---|
| 23-D103 | `override_settings(DEBUG=False, …)`: the API response has HSTS, `nosniff`, `X-Frame-Options` | `core/tests.py` | N | 12, 01-S9 |
| 23-D104 | With `X-Forwarded-Proto: https` there is no redirect (`SECURE_PROXY_SSL_HEADER`) | `core/tests.py` | N/F | 12-S2 |
| 23-D105 | `/healthz` answers 200 and checks the DB (if the endpoint is absent — create it) | `core/tests.py` | F | 12 |
| 23-D106 | `manage.py check --deploy` on production settings without warnings. HSTS preload only by a flag from `.env` | `core/tests.py` + CI | F | 01, 01-S10, 01-S18 |
| 23-D107 | Logging: no email and phone in the 500 logs and requests (`assertLogs` with a personal-data filter) | `core/tests.py` | F | 01-S14, 12-S8 |
| 23-D108 | `flushexpiredtokens` is in the Celery beat schedule | `core/tests.py` | F | 01 |

CI checks, not Django: `shellcheck deploy.sh docker/*.sh`, absence of CRLF in `*.sh`, `docker compose config --quiet`, `hadolint`, `gitleaks`, backup → restore → `manage.py check` (12).

**Total Django: 108** (stage 0 — 4, 1 — 32, 2 — 20, 3 — 14, 4 — 20, 5 — 12, 6 — 0, 7 — 6).

---

## 5. Missing Playwright scenarios by stages

Each scenario contains success and an error or a bypass (brief §5 item 3). Scenarios that need login use `storageState` from the infrastructure below.

### Stage 0 — basic scenarios for what already works

| ID | Scenario | Success | Error / bypass | When | From |
|---|---|---|---|:-:|---|
| 23-P1 | Login | Correct password → `/me`, the cabinet menu is in the header | Wrong password → a message, we stay on `/login` | N | 08 |
| 23-P2 | Closed pages | After login `/me/*`, `/b2b`, `/local/new` open, return via `next` | Guest → redirect to `/login` (now client-side only, 08-S7). `next` with an external URL is ignored (10-S7) | N/F | 08-S7, 10-S7 |
| 23-P3 | Logout | Logout → the cabinet is unavailable | A repeated request with the same refresh is rejected | F | 08-S2 |
| 23-P4 | Session longer than the access token term | A short `ACCESS_TOKEN_LIFETIME` in the test stack, parallel requests — the user stays logged in | An expired refresh → a clear transition to `/login`, not an empty page | F | 08-Q1 |
| 23-P5 | Cabinet pages | buyer sees `/me`, their own ads, favourites, messages, deals | API 500 (`page.route`) → a visible error, not an empty state | N | 08 |
| 23-P6 | Registration to the end | Unique email → account created, login done | Duplicate email → the server error text (not only `.text-red-600`) | N | 13-Q4, 13-S10 |
| 23-P7 | Cookie banner | First visit — banner; «Лише необхідні»/«Прийняти всі» hide it and remember the choice; «Відкликати згоду» on `/cookies` brings the banner back | Before consent there are no requests to third-party domains (except images) | N | 11 |

### Stage 1 — Security and accounts

| ID | Scenario | Success | Error / bypass | When | From |
|---|---|---|---|:-:|---|
| 23-P8 | Tokens in cookies | After login there are no tokens in `localStorage`, the cookie is HttpOnly, the SSR cabinet page works | `page.request` with the cookie without the CSRF header → 403 | F | 01-S1, 08-S1, 08-S3 |
| 23-P9 | Login limit | After unblocking, login works | N failures → a clear «спробуйте пізніше» («try later»), not «Невірний пароль» («wrong password») | F | 01-S2, 08-S8 |
| 23-P10 | Password reset | Email (mail-catcher) → link → new password → login | Reusing the link and an expired link → an error | F | 01-S3, 08-S5 |
| 23-P11 | Password change | Change in the cabinet, login with the new password | The second browser context is thrown to `/login` | F | 01-S3 |
| 23-P12 | Email confirmation and CAPTCHA | Registration with CAPTCHA in demo mode → email → confirmation | An unconfirmed account is restricted; without passing CAPTCHA the form is not sent | F | 01-S4, 01-S5, 08-S4 |
| 23-P13 | My data | Export is downloaded as JSON with one's own data; deletion → login is impossible | Deletion without confirmation by password is rejected | F | 01-S6, 11-S2, 08-S6 |
| 23-P14 | Leaks in SSR HTML | An authorised user sees the seller's phone via the button | `page.request.get` of the ad page: the HTML has no phone, no email and no part of the email in `owner_name` | N/F | 05-S3, 10-S1, BRIEF §3 |

### Stage 2 — Import and broker requests

| ID | Scenario | Success | Error / bypass | When | From |
|---|---|---|---|:-:|---|
| 23-P15 | Calculation → request | The request form → the screen «заявку отримано, брокер зв'яжеться» (request received, the broker will contact you) | Without consent and without phone the form is not sent; a wrong phone → a field error | F | 02-Q1, 09-Q1 |
| 23-P16 | Calculator without tariffs | Normal calculation with a breakdown | 422 (`page.route` or empty tariffs) → «тарифи не налаштовані» (tariffs not configured), not JSON | F | 02, 09-S5 |
| 23-P17 | Electric car | Battery capacity → excise ≠ 0 | EV without capacity → a field error | F | 02-Q3, 02-C5 |
| 23-P18 | Demo banner | All tariffs verified → no banner | There is an unverified tariff → the banner is visible | F | 02-C3 |
| 23-P19 | B2B board | A verified dealer sees the board, the transition to a lot does not give 404 | Guest → `/login`; buyer → «Доступ обмежено» (access restricted); `role=admin` without `is_staff` → «Доступ обмежено» | N/F | 09-S2, 09-Q2, 04-S6 |
| 23-P20 | Dealer application | With consent → status pending in the cabinet | Without consent it is blocked; repeated → the 409 message; an invalid URL of documents → a field error | N | 04, 09 |
| 23-P21 | Lot catalogue | Filter and pagination are kept in the URL and after reload | An invalid `max_price` in the URL — the page does not crash | N | 04, 09 |
| 23-P22 | Lot card | Retail opens; `title`, `og:image` and canonical match the URL from the sitemap | Wholesale by a direct link → 404 for a guest | N | 04, 09 |
| 23-P23 | Containers | The watcher sees the container and progress in `/me/shipments` | Guest → `/login`; someone else's container via API → 404 | N | 04 |
| 23-P24 | Broker cabinet | The broker sees requests and changes the status | buyer does not see the section, a direct URL → no access | F | 01-S7, 02-S6 |

### Stage 3 — External integrations

| ID | Scenario | Success | Error / bypass | When | From |
|---|---|---|---|:-:|---|
| 23-P25 | VIN report | Without a key — the banner «Демо / не налаштовано» (demo / not configured), without a fake presented as real data | Provider error (`page.route`) → a clear message; guest → `/login` (API 401) | F | 03, 03-S7 |
| 23-P26 | Vehicle registry | Search by number in demo mode shows a demo mark | An invalid number → a field error; anonymous → 401 | N/F | 03 |
| 23-P27 | Integration status | The admin sees the status of all providers | A non-admin → no access | F | 03 |

### Stage 4 — Ads across Ukraine (C2C)

| ID | Scenario | Success | Error / bypass | When | From |
|---|---|---|---|:-:|---|
| 23-P28 | Submission | Fields + 2 photos → the screen «на модерації» (under moderation) → pending in «Мої оголошення» | A file > 8 MB or `.gif` → a clear error; the 16th photo is unavailable | N | 05, 10 |
| 23-P29 | Moderation → publication | Staff approves (API or fixture) → the ad is visible in `/ua` and in search | A pending ad is not visible to someone else by a direct URL | N | 05, 13 |
| 23-P30 | Phone display | An authorised user sees the phone | A guest pressing the button goes to `/login` | N | 05, 10 |
| 23-P31 | Editing | Changing the price keeps the phone; changing only the phone does not send to moderation | Someone else on `/local/<id>/edit` → 403/404, no form | F | 10-Q1, 10-Q3, 10-S5 |
| 23-P32 | Anti-spam | A normal description is saved | A contact in the description → an error at the `description` field | N | 10 |
| 23-P33 | Filters `/ua` | Apply → URL with parameters → reload restores them | «Back» returns the previous filters; a junk parameter does not crash the page | N | 10 |
| 23-P34 | Favourites | Add → it is in `/me/favorites`, remove it, the empty state | Guest → `/login` | N | 05, 10 |
| 23-P35 | Saved search | Save → it is in `/me/saved-searches`, delete it | Guest → `/login` | N | 05, 10 |
| 23-P36 | Report | The report is sent | A repeated one → the server error text | N | 10-Q6 |
| 23-P37 | Correspondence | The buyer writes → the seller replies → unread counters | The button is not visible to the owner; someone else's `/me/messages?conv=<id>` → access error | N | 06, 10 |
| 23-P38 | Deal | «Продано» (sold) → choice of buyer → confirmation → review → badge and rating | Cancellation → «скасовано» (cancelled); someone else cannot confirm (API 403) | N | 06 |
| 23-P39 | Notifications | Bell, «прочитано» (read), «прочитати все» (read all) | An API error → a visible message | N | 06 |
| 23-P40 | Promotion | Tariff → URL `liqpay.ua/.../checkout` with the sum from the tariff (sandbox mock) → return → TOP | A failed payment → the status does not change; a substituted sum in the request is ignored (after #24); with `LIQPAY_SANDBOX=false` there is no sandbox banner | N/F | 06, 10, 13-S6 |

### Stage 5 — Telegram bot

| ID | Scenario | Success | Error / bypass | When | From |
|---|---|---|---|:-:|---|
| 23-P41 | `/me/telegram` | Link `t.me/...?start=link_...`; for a linked account the status and «Відв'язати» (unlink), unlinking works | Guest → `/login`; `link: null` (bot not configured) → a clear message, not a broken link | N | 07 |
| 23-P42 | Request → broker | A request from the calculator is visible to the broker in the admin, the mock goes to Telegram | Telegram not configured → the request is saved, the admin sees the status "not configured" | F | 07-Q2 |

### Stage 6 — Design and UX

| ID | Scenario | Success | Error / bypass | When | From |
|---|---|---|---|:-:|---|
| 23-P43 | Mobile version (Pixel 7, iPhone) | Home, catalogues, calculator, burger menu, messages work | At 375 px there is no horizontal scroll | N | 13-Q18, 08, 09 |
| 23-P44 | Mobile forms | The ad form and the calculator can be filled at 375 px, a photo can be deleted | Field errors are visible without sideways scrolling | N | 09, 10 |
| 23-P45 | Error states | The 404 page is designed | API 500 or network failure → a message, not an empty list | N | 08 |
| 23-P46 | Empty states | Favourites, messages, my ads, searches without data show a hint | A loading error is not passed off as an empty state | N | BRIEF §4 stage 6 |
| 23-P47 | Accessibility | axe on login, register, `/me`, the calculator, the ad form — no serious/critical violations | The form is operable from the keyboard, errors are linked to fields | N | 08 |
| 23-P48 | SEO metadata | Public pages have `<title>` without a double suffix, `meta description`, `html[lang=uk]` | Private pages with `noindex` | N | 11 |
| 23-P49 | `robots.txt` and sitemap | The sitemap has `<loc>…/ua</loc>` and active ads | No `/me`, `/b2b`, `/local/new` and inactive ads; `robots.txt` closes `/me`, `/b2b`, `/local/new`, `/admin/`, `/api/` | N | 11, 13-Q16 |
| 23-P50 | Legal pages | The footer contains all 5 links, including «Повернення коштів» (refunds) | No `[... заповнити]` (fill in), `{LOCAL_LISTING_MAX_ACTIVE}` and «Шаблон» (template) labels when the approval flag is on | N | 11 |

### Stage 7 — Launch readiness

| ID | Scenario | Success | Error / bypass | When | From |
|---|---|---|---|:-:|---|
| 23-P51 | Security headers (TLS stand) | The home page and the ad page send HSTS, CSP, `X-Content-Type-Options` | `http://` redirects to `https://` | F | 12, 12-S2, 12-S3 |
| 23-P52 | Large upload | A photo within the limit is uploaded | A file > 20 MB → a clear error, not a 413 without text | F | 12 |
| 23-P53 | Private media | Public ad photos open | `/media/tracking_photos/…` is unavailable to someone else | F | 12-S7 |
| 23-P54 | Smoke after deployment (`@smoke`, read only) | After `deploy.sh` on a production-like stand all public pages and `/healthz` answer 200 | An unavailable backend → a designed front-end error page, not a raw 500 | F | 12, BRIEF §4 stage 7 |

**Total Playwright: 54** (stage 0 — 7, 1 — 7, 2 — 10, 3 — 3, 4 — 13, 5 — 2, 6 — 8, 7 — 4).

### e2e infrastructure (stage 0)

**Unblock the launch.**
- `.gitattributes`: `*.sh text eol=lf`, renormalise `docker/entrypoint.sh` and `deploy.sh`. In CI add a check that there is no CRLF in `*.sh` (the blocker from section 1, 12-Q14).
- One working Python environment (`.venv/`), delete `venv/` without `celery` or describe it.
- Run Playwright only from `frontend/`: add a script or a warning to the root `package.json` (pitfall `TEST_CASES.md:24-31`).

**Authorisation: `globalSetup` + `storageState`.**
- A project `setup` (`testMatch: /.*\.setup\.ts/`) on which the other projects depend (`dependencies: ['setup']`). It is more reliable than a single `globalSetup`: traces are visible, there are retries.
- In `auth.setup.ts`, for each role (buyer, seller, dealer, staff, broker) log in via the UI or `POST /api/v1/auth/token/` and save `page.context().storageState({ path: 'e2e/.auth/<role>.json' })`. Now the tokens are in `localStorage`, and `storageState` saves them (the origin must match `baseURL`). After the switch to cookies (01-S1) the code does not change, the cookies are saved.
- In the specs `test.use({ storageState: 'e2e/.auth/dealer.json' })`. Add the directory `e2e/.auth/` to `.gitignore`.
- For 23-P4 (session) — a separate project with a short `ACCESS_TOKEN_LIFETIME` via a variable in `.env` of the test stack.

**Mobile project.**
- `{ name: 'mobile-chrome', use: devices['Pixel 7'] }` and `{ name: 'mobile-safari', use: devices['iPhone 13'] }` (WebKit must be installed in CI: `npx playwright install --with-deps chromium webkit`).
- Mark mobile specs `@mobile` and filter them with `grep`/`grepInvert`, so that desktop tests do not run twice.

**Data fixtures.**
- A new management command `manage.py e2e_seed`, idempotent, works only with `E2E_SEED_ALLOWED=true` and `DEBUG`/test stack. Creates:
  - users `buyer@e2e.test`, `seller@e2e.test`, `dealer@e2e.test` (`is_verified_dealer=True`), `staff@e2e.test` (`is_staff=True`), `broker@e2e.test` (after the broker role) with the password from `E2E_PASSWORD`;
  - an active and a pending ad of the seller with photos from `frontend/e2e/fixtures/`;
  - retail and wholesale `Listing` with `Vehicle`, a container with watcher = buyer, a dialogue buyer↔seller, a deal;
  - seed of tariffs (`seed_rates`, `seed_auction_fees`), so that the calculation does not depend on manual data (13-C3, 13-C4).
  All records are marked (domain `@e2e.test`, prefix `[E2E]` in the title).
- In CI run `docker compose exec -T backend python manage.py e2e_seed` after `up` and before `npx playwright test`.
- Data that the test changes is created inside the test via `test.extend` with the fixture `api` (`request.newContext` + the role's token): for example a new ad for 23-P28 or a new user with a unique email `e2e-${Date.now()}-${workerIndex}@e2e.test` (fixes 13-Q1 and 13-S10).
- Moderation in 23-P29 — via the staff API if it exists, otherwise via `e2e_seed --approve <id>` (the existence of a moderation API was not checked).
- `globalTeardown` or a separate CI step: `manage.py e2e_cleanup` deletes everything with `@e2e.test`.

**Stable test environment.**
- A separate compose project (`docker compose -p autoforyou-e2e`), a clean DB for each run (`down -v`), without the production `.env`.
- A ban on running against production: the config fails if `E2E_BASE_URL` is not localhost or not on the whitelist of stands (13-S10).
- `webServer` in `playwright.config.ts` or a readiness wait step (`/healthz`, `wait-on`), instead of manual startup (13-C5).
- All external providers in demo mode (empty keys), the Telegram token is empty, LiqPay — sandbox, the redirect to `liqpay.ua` is intercepted by `page.route`. For emails — a mail catcher in compose (Mailpit), for 23-P10, P12.
- Fixed `locale: 'uk-UA'` and `timezoneId: 'Europe/Kyiv'`; `retries: 1` in CI, `trace: 'on-first-retry'`, `screenshot: 'only-on-failure'`.
- `workers: 1` while the data is shared. After the switch to fixtures with unique data, it can be parallelised.
- Rule for all negative tests: check the absence of a network request (`page.waitForRequest` with a timeout or a counter in `page.on('request')`) and `validity.*`, not an instant "there is no result" (13-Q2, 13-Q3).

---

## 6. Falsely green and fragile tests

| ID | Test | Problem | What to do |
|---|---|---|---|
| 13-Q1 | e2e `register.spec.ts:22-34` "without consent" | **Falsely green**: `toHaveURL(/register/)` is instant, `not.toBeChecked` is trivial, the email is fixed | Check `validity.valueMissing` of the checkbox and the absence of a request to `/auth/register/`, a unique email |
| 13-Q2 | e2e `negative.spec.ts:136-143` "empty form" | **Falsely green**: `toHaveCount(0)` right after the click | Wait for the absence of a request to `/pricing/calculate/` during the timeout |
| 13-Q3 | e2e `negative.spec.ts:91-134` (calculator) | They prove the presence of `min`/`max`, but not the blocking of sending; `noValidate` will not catch it | The same rule: watch the network |
| 13-Q4 | e2e `negative.spec.ts:67,79` | The server error is checked by the class `.text-red-600` | Compare the error text |
| 13-Q5 | `local_listings/tests.py:112-119,847-850` `test_phone_not_in_list_response` | **Falsely green**: the ad is pending, the list is empty, `if results:` is not executed | Make the ad active, `assertTrue(results)` before the check |
| 13-Q6 | `pricing/tests.py:523-543` `TestAuctionFeeBoundary` | A ready stub tier is passed, the boundaries are not checked. Rounding does not check ROUND_HALF_UP | Check the choice of tier via `_lookup_tier` on the boundary values ±0.01, take a sum with half a cent |
| 13-Q7 | `deals/tests.py:77,86,91` | `assertRaises(msg=)` does not check the exception text | `assertRaisesMessage` |
| 13-Q8 | `tests/test_favorites…py:269-287` "does not duplicate" | Green at `count_first == 0` | `assertGreater(count_first, 0)` before the comparison |
| 13-Q9 | `tests/test_e2e.py:241-244` `test_rates_date_in_response` | Checks the key `warning`, not the date | Check the rates date field in the response |
| 13-Q10 | `integrations/tests.py:460`, `tests/test_e2e.py:563`, `local_listings/tests.py:941,954` | Too wide asserts (`in (200, 201, 400)`, `!= 429`) | One expected code |
| 13-Q11 | `integrations/tests.py:501-516`, `tests/test_e2e.py:529-553` | The mock `allow_request=False` checks only that the class is connected | Replace or supplement with 23-D24 |
| 13-S6 | `payments/tests.py:30-35`, `tests/test_e2e.py:291-298` | They fix issue #24: the sum from the client is considered normal | Rewrite together with 23-D71 |
| 13-S9 | `integrations/tests.py:582-585` `test_authenticated_allowed`, `:452-462` `test_apify_no_token_returns_demo_true`; `tests/test_e2e.py:555-567` `test_within_limit_responds_normally` | Without a mock of a paid API: the result depends on `.env`, real paid requests are possible | Mock the provider, plus the safeguard 23-D1 |
| 13-Q13 | `pricing/tests.py:576-579,645-649`, `tests/test_e2e.py:157-161` | The tariff cache survives a transaction rollback, a hidden dependency on order | 23-D3, `cache.clear()` in the common base class |
| 13-Q14 | `pricing/tests.py:584,602,669-709` | Tests call the private `pricing.views._lookup_*`, the end-to-end calculation is assembled by hand | After moving the logic into a service (02-Q6) test the public service |
| 13-Q15 | the same classes | `setUpClass` + `call_command` | `setUpTestData` |
| 13-Q16 | e2e `ssr.spec.ts:51-53` | The sitemap is checked by the substring `'/ua'` | Check `<loc>…/ua</loc>` (23-P49) |
| 13-Q17 | `cars/tests.py`, `vehicles/tests.py` | Empty stubs | Fill `vehicles` (23-D16, D55), `cars` — together with 23-D56 or delete |
| 13-Q12 | 9 files | Duplication of scenarios and helpers | `tests/factories.py`, remove duplicates of B2B gating, consent, dealer 409, registry 401/429 |
| 07 (pitfall) | `telegram_bot/tests.py:109-114` | The cleanup of `Update.event_type` is only in `BotRuntimeTestCase`: a new test outside the subclass gives segfault 139 in CI | 23-D4 |
| 13-C3 | `pricing/tests.py:711-758`, `tests/test_e2e.py:222-239` | The numbers are tied to placeholder values of the seed | Describe in `BACKEND_TESTS.md` and `LAUNCH_CHECKLIST.md` that the tests use their own seed |
| 13-S10 | e2e `negative.spec.ts:16,49-61` | Registrations accumulate in the stack's DB; on production — junk accounts | Unique `@e2e.test`, `e2e_cleanup`, a ban on production URLs |
| 13-Q19 | `TEST_CASES.md:5`, `BACKEND_TESTS.md` (4 inaccuracies), `tests/test_e2e.py:3` | The documentation diverges from the code (394 against 433, "tier boundaries", class name, "in-memory SQLite") | Update the documents together with stage 0 |
