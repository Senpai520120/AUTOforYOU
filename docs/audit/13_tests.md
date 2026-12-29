# Audit: 13 — Tests

Branch `finish-site` @ `d4cbfab`, 2026-09-25. The tests were **not run** (the main agent runs them). Everything below was obtained by reading the code.

## Composition

### Django tests (433 tests, the number counted by `def test_`)

| File | Lines | Tests | Classes |
|---|---:|---:|---:|
| `local_listings/tests.py` | 1092 | 87 | 22 |
| `pricing/tests.py` | 917 | 64 | 22 |
| `integrations/tests.py` | 590 | 46 | 12 |
| `telegram_bot/tests.py` | 515 | 41 | 13 |
| `users/tests.py` | 397 | 38 | 9 |
| `tests/test_e2e.py` | 572 | 38 | 6 |
| `deals/tests.py` | 321 | 31 | 6 |
| `tests/test_favorites_notifications_saved_searches.py` | 303 | 28 | 6 (+ `SetupMixin`) |
| `messaging/tests.py` | 213 | 23 | 7 (+ `SetupMixin`) |
| `listings/tests.py` | 166 | 12 | 3 |
| `shipments/tests.py` | 99 | 10 | 1 |
| `payments/tests.py` | 66 | 8 | 1 |
| `reports/tests.py` | 106 | 7 | 1 |
| `cars/tests.py` | 2 | 0 | — empty stub «Create your tests here» |
| `vehicles/tests.py` | 2 | 0 | — empty stub |
| `tests/__init__.py` | 0 | — | — |

The apps `favorites`, `notifications`, `saved_searches` and `core` have no `tests.py` of their own. They are covered by `tests/test_favorites_notifications_saved_searches.py`.

In `.claude/worktrees/agent-a0e9aa80/` there is an old copy of the repository with its own `tests.py` and `frontend/e2e/`. The directory is in `.gitignore:44`, and `.claude` has no `__init__.py`, so `manage.py test` most likely does not pick it up (not verified by a run). But it is a source of confusion when grepping.

### Playwright (33 tests in 6 files)

| File | Lines | Tests |
|---|---:|---:|
| `frontend/e2e/catalog.spec.ts` | 92 | 5 |
| `frontend/e2e/home.spec.ts` | 69 | 5 |
| `frontend/e2e/negative.spec.ts` | 144 | 9 |
| `frontend/e2e/register.spec.ts` | 74 | 5 |
| `frontend/e2e/ssr.spec.ts` | 55 | 4 |
| `frontend/e2e/test-1.spec.ts` | 59 | 5 (the file name is kept by the owner's decision) |
| `frontend/playwright.config.ts` | 46 | — one project `chromium` (Desktop Chrome), `workers: 1`, without `globalSetup`, `storageState` and `webServer` |

### Documents

- `docs/BACKEND_TESTS.md`, 171 lines.
- `docs/TEST_CASES.md`, 235 lines.
- CI: `.github/workflows/ci-cd.yml:58` runs `manage.py test` on PostgreSQL. `:106-163` brings up the stack via `docker compose up` and runs `npx playwright test` from `frontend/`.

## Functions (test coverage)

### Django: module → coverage

| Module | Tests | What is covered | What is not covered |
|---|---:|---|---|
| `users` | 38 | The service of the dealer request and the API: 201/409/401/400, status of the request. The B2B board for anonymous/user/dealer/admin. Wholesale in the catalogue. JWT logout and blacklist. Consent at registration. Escalation through `role`/`is_staff` (`users/tests.py:280-359`). Consent to the processing of personal data (`:364-397`) | `me/calculations`, `me/shipments`, `me/trusted-shops` (+`<pk>`): not a single test. `dealers/application/`: no test for an anonymous user and for isolation from someone else's. Password change, reset, login attempt limit, account deletion, data export are not checked: these functions do not exist |
| `local_listings` | 87 | Submission → pending, moderation and re-moderation, limit of active ads, owner's rights PATCH/DELETE (403), «my ads», filters, VIN-prefill (NHTSA mocked), regions, upload/deletion/primary photo (401/403, type, limit 15), validity term and Celery tasks, promotion and LiqPay callback, TOP sorting, contact (401, pending → 404), anti-spam, ban, visibility by statuses, N+1 | The photo size limit (`local_listings/views.py:280-295`) without a test. No substitution of content (a non-image with `image/jpeg`) and no EXIF. `images/<img_id>` of someone else's listing is not checked. No anonymous test for PATCH/DELETE/promote. Throttling of `contact` is not checked. A false-green `test_phone_not_in_list_response` (13-Q5) |
| `pricing` | 64 | Age coefficient, excise petrol/diesel/EV/PHEV, duty, VAT, total, only `Decimal`, auction fees on stub tiers, IAAI boundaries by seed (`:570-607`), serializer defaults, end-to-end calculation on the seed (via internal functions), cache invalidation, NBU task with a mock of `urlopen` | «Tier boundaries» in `TestAuctionFeeBoundary` are in fact not checked (13-Q6). The pension fee by brackets is not checked separately. It is not verified that `Calculation` stores a snapshot of the inputs/rates (CLAUDE.md item 3). It is not verified that with empty tariffs an honest «не настроено» (not configured) is returned. The endpoint `pricing/rates/` has no tests |
| `integrations` | 46 | Opendatabot without a key → demo, with a key → a mock of `httpx.get`, cache of RegistryReport, import of lots (Manual/Apify without a token, service, API 401/403/400), throttling (mock of `allow_request`), idempotency of `import_lot_task`, VIN report 401 | The parsing of the response of `VinDecodeView`/NHTSA is not checked: there is only 429. Apify with a token is not checked. Two tests without a mock of an external API (13-S9). Real throttling limits are not checked (13-Q11) |
| `telegram_bot` | 41 | The model of the link token, `link-token` 401/200, the bot runtime through a real webhook+Dispatcher (`Bot.__call__` mocked), `/start`, `/help`, `/latest`, the deep-link of linking (repeat, expired, garbage), middleware, `run_bot`, `send_notification`, `post_listing_to_channel`, the auto-posting signal, the webhook secret, the empty token in tests | `DELETE /api/v1/telegram/link/` (unlinking) without tests. There is no notification to the broker about a request: the function does not exist. No sending to the channel with a successful outcome (mocked) |
| `tests/test_e2e.py` | 38 | The chain registration → JWT → profile. Calculator through the API on the seed (`:150-257`). LiqPay: checkout, valid/invalid callback, idempotency. B2B gating. The dealer flow. Throttling of registry | The checkout sum comes from the client, and the tests treat this as normal (13-S6). `test_rates_date_in_response` checks `warning` (13-Q9). `test_within_limit_responds_normally` works without a mock of the provider (13-S9) |
| `deals` | 31 | Service: propose/confirm/cancel/review, rating and badge. API: list (401), propose, confirm, cancel, review, public rating | **`listing-buyers/<id>/` returns the buyers' emails and has not a single test** (13-S1). An outsider on confirm/cancel/review through the API is not checked (only at the service level). `assertRaises(msg=)` does not check the error text (13-Q7) |
| `tests/test_favorites…` | 28 | Notifications: service, API (401, isolation), mark-read, notifications from moderation and messages. Favourites: 401, isolation, duplicate, status. Saved searches: 401, isolation, deletion of someone else's (404), task | `mark-read` with a foreign `id`, `unread-count` 401, `favorites/status` 401, GET/PATCH of someone else's saved search — without tests. The test «does not duplicate» is green even with zero notifications (13-Q8) |
| `messaging` | 23 | Service of correspondence, unread, API: start (401/201/200/400), list (401, isolation), detail (403 to a stranger on GET and POST), mark read, unread-count 401 | The anonymous user on `conversations/<pk>/` is not checked. Correspondence on import listings (`listing_type='import'`) is not checked. Throttling of `messages` is not checked |
| `listings` | 12 | Wholesale detail → 404, N+1 of the catalogue, CHECK constraints of status/channel/currency | `listings/create/`: who can create an import listing is not checked (13-S12) |
| `shipments` | 10 | 401 for an anonymous user, a stranger → empty list / 404, VIN does not leak through shipments, watcher and staff | VIN leaks through `/api/v1/vehicles/`: this path is not covered (13-S5) |
| `payments` | 8 | Validation of checkout: sum (non-numeric, 0, negative), currency, purpose, non-existent listing | No test «the server calculates the sum itself» (issue #24). No test for someone else's listing/purpose. The callback is checked only in `local_listings` and `tests/test_e2e.py` |
| `reports` | 7 | Report on a listing/user, 401, duplicate, without a target, both targets, on oneself | Admin actions `hide_listing`/`ban_reported_user` (admitted in `BACKEND_TESTS.md:169`) |
| `vehicles` | 0 | — | `VehicleListView`/`VehicleDetailView` (AllowAny, they return VIN) — `vehicles/views.py:11-23` |
| `cars` (legacy) | 0 | — | Known: legacy, `/api/calculate/` on hardcoded rates. No tests |
| `favorites`/`notifications`/`saved_searches`/`core` | — | through `tests/` | no own `tests.py` |

### Playwright: spec → scenarios → can it really fail

| Spec file | Tests | Scenarios | Can it really fail |
|---|---:|---|---|
| `catalog.spec.ts` | 5 | `/listings` 200 + h1. There is no demo banner in the catalogue. The calculator form with labelled fields + banner. The calculation gives a full breakdown and the total. 404 on an unknown route | **Yes**, all 5. The check of the absence of the banner (`:28`) is instant, but the banner is SSR, so it is acceptable. The calculation depends on the seed tariffs of the stack (`docker/entrypoint.sh:20-22`); this is data, not network |
| `home.spec.ts` | 5 | Hero → `/calculator`. «Два напрямки» (two directions) → `/listings` and `/ua`. 4 steps. The cost block → calculator. Footer | **Yes**. The checks of visible texts and `href`, the transitions are real |
| `negative.spec.ts` | 9 | Registration: invalid email, different passwords, repeated email, simple password. Calculator: negative price, letters, volume > max, year < 1990, empty form | **Partly.** «Different passwords» fails honestly. «Repeated email» and «simple password» check only `.text-red-600` (13-Q4). Four calculator tests fail only when `min`/`max`/`type` are removed: the absence of a result is checked instantly, they will not notice submission with `noValidate` (13-Q3). **«Empty form» (`:136-143`) is false-green** (13-Q2) |
| `register.spec.ts` | 5 | Fields and checkbox. Without consent it is not submitted. Links to `/terms` and `/privacy` (new tab). Footer with 4 legal links | **4 of 5 yes.** **«Without consent» (`:22-34`) is false-green**: `toHaveURL(/register/)` runs instantly, `not.toBeChecked` is trivial, the email is fixed (13-Q1) |
| `ssr.spec.ts` | 4 | `/ua` and `/listings` without JS (no skeleton), home page without JS, sitemap | **Yes.** The sitemap is checked by the substring `'/ua'` (`:51`), which is weak (13-Q16) |
| `test-1.spec.ts` | 5 | Logo → `/`. Three navigation links. A guest sees login and registration. A guest does not see cabinet links. Transition to `/ua` | **Yes**. «The cabinet sections are not shown» is a check of absence, but together with «login/registration are shown» it is meaningful |

There is not a single authorised e2e scenario: `globalSetup`/`storageState` are absent (`playwright.config.ts:10-46`). There is no mobile project (`playwright.config.ts:40-45`). There is no `webServer`: the stack is brought up manually. Playwright must be run from `frontend/`: the root has neither `package.json` nor a config. The trap is described in `TEST_CASES.md:24-31` and in the header of `catalog.spec.ts:4-6`.

### 401/403 on endpoints with personal data (brief, section 3)

The list is compiled from `core/urls.py:12-38` and `*/urls.py`. «✓» means that the test exists.

| # | Endpoint | Personal data | 401 anonymous | 403/404 stranger |
|---|---|---|---|---|
| 1 | `GET/PATCH /api/v1/auth/profile/` | email, phone, role | ✓ `tests/test_e2e.py:134` | n/a (own object). Change of `role`/`is_staff`: ✓ `users/tests.py:310,352` |
| 2 | `GET /api/v1/auth/me/calculations/` | user's calculations | **no** | **no** |
| 3 | `GET /api/v1/auth/me/shipments/` | containers, VIN | **no** | **no** |
| 4 | `GET/POST /api/v1/auth/me/trusted-shops/` | list of shops | **no** | **no** |
| 5 | `GET/PATCH/DELETE /api/v1/auth/me/trusted-shops/<pk>/` | owner's record | **no** | **no** (IDOR not checked) |
| 6 | `POST /api/v1/dealers/apply/` | company, full name, phone | ✓ `users/tests.py:100` | n/a |
| 7 | `GET /api/v1/dealers/application/` | dealer's request | **no** | **no** |
| 8 | `GET/PATCH/DELETE /api/v1/local/listings/<pk>/` | inactive ad, reason for refusal | create ✓ `local_listings/tests.py:102`. PATCH/DELETE anonymous — **no** | ✓ `:285,293,160,990` |
| 9 | `GET /api/v1/local/listings/<pk>/contact/` | seller's phone | ✓ `:856` | pending → 404 ✓ `:1008` |
| 10 | `POST /api/v1/local/listings/<pk>/images/` | — (write) | ✓ `:502` | ✓ `:497` |
| 11 | `DELETE/PATCH …/images/<img_id>/` | — | **no** | ✓ `:556,583`. A photo of someone else's listing by one's own `pk` — **no** |
| 12 | `POST /api/v1/local/listings/<pk>/promote/` | payment | **no** | ✓ `:701` |
| 13 | `GET /api/v1/local/my-listings/` | all own ads | ✓ `:332` | ✓ `:336` |
| 14 | `POST /api/v1/messages/start/` | — | ✓ `messaging/tests.py:102` | n/a |
| 15 | `GET /api/v1/messages/conversations/` | correspondence | ✓ `:142` | ✓ `:135` |
| 16 | `GET/POST /api/v1/messages/conversations/<pk>/` | messages | **no** | ✓ `:164,187` |
| 17 | `GET /api/v1/messages/unread-count/` | — | ✓ `:211` | n/a |
| 18 | `GET/POST /api/v1/deals/` | deals | ✓ `deals/tests.py:256` | a stranger does not see others' — **no** |
| 19 | `POST /api/v1/deals/<pk>/confirm\|cancel\|review/` | deal | **no** | only the service (`deals/tests.py:114,141,170`). API — **no** |
| 20 | `GET /api/v1/deals/listing-buyers/<listing_id>/` | **buyers' email, first and last name** (`deals/views.py:101-106`) | **no** | **no** |
| 21 | `GET/POST/DELETE /api/v1/favorites/` | favourites | ✓ `tests/test_favorites…py:144` | ✓ `:174` |
| 22 | `GET /api/v1/favorites/status/` | — | **no** | n/a |
| 23 | `GET /api/v1/notifications/` | notifications | ✓ `:75` | ✓ `:86` |
| 24 | `POST /api/v1/notifications/mark-read/` | — | **no** | foreign `id` — **no** |
| 25 | `GET /api/v1/notifications/unread-count/` | — | **no** | n/a |
| 26 | `GET/POST /api/v1/saved-searches/` | search filters | ✓ `:203` | ✓ `:223` |
| 27 | `GET/PATCH/DELETE /api/v1/saved-searches/<pk>/` | — | **no** | DELETE ✓ `:236`. GET/PATCH — **no** |
| 28 | `POST /api/v1/payments/liqpay/checkout/` | payment | ✓ `tests/test_e2e.py:314` | n/a |
| 29 | `GET /api/v1/shipments/`, `/<pk>/` | VIN, container | ✓ `shipments/tests.py:210,213` | ✓ `:218,224,243` |
| 30 | `POST /api/v1/reports/` | — | ✓ `reports/tests.py:68` | n/a |
| 31 | `GET /api/v1/telegram/link-token/` | link token | ✓ `telegram_bot/tests.py:55` | n/a |
| 32 | `DELETE /api/v1/telegram/link/` | `telegram_id` | **no** | n/a |
| 33 | `GET /api/v1/vehicles/<vin>/report/`, `/registry/` | paid APIs | ✓ `integrations/tests.py:579,478` | n/a |
| 34 | `GET /api/v1/b2b/board/`, `/listings/<pk>/` (wholesale) | wholesale | ✓ | ✓ |
| 35 | `POST /api/v1/listings/create/` | — | **no** | the role restriction is not checked |
| 36 | `GET /api/v1/vehicles/`, `/<pk>/` | VIN of all cars, AllowAny | **no** | **no** (13-S5) |

Summary: of the 36 rows, 15 are fully covered (401 and isolation, where applicable). Not covered by a single test: 9 — №2, 3, 4, 5, 7, 20, 32, 35, 36. The brief's requirement «for each endpoint with personal data» is **not met**.

## Check against BRIEF.md

| Brief item | Status | Comment |
|---|---|---|
| §3 «for each endpoint with personal data — a test for 401/403 for someone else's» | **contradicts** | See the table above: 9 endpoints without tests, among them `listing-buyers` with the buyers' emails |
| §3 cookie httpOnly + CSRF, email confirmation, captcha, password reset/change, revocation of sessions, login attempt limit, account deletion/export, EXIF, broker role | **missing** | Not a single test. Most functions are absent from the code (in detail in package 01). grep `exif`, `password_reset`, `axes`/`ratelimit` in `.py` finds nothing |
| §3 «no leaks through lists, serializers» | partly | The phone in the list/detail and VIN in shipments are checked. `vehicles/` and `listing-buyers` — no |
| §5 item 1 «`manage.py test` is green» | not verified here | The run is done by the main agent |
| §5 item 3 «Playwright: success + error/bypass for each function» | **contradicts** | E2E covers only the public pages, registration and the calculator. For the C2C submission, messages, favourites, deals, cabinet, B2B, dealer request, VIN report, Telegram linking, payment there is not a single scenario. There is not a single bypass scenario (a guest on `/cabinet`, someone else's ad) |
| §5 item 3 «for functions without UI — Django tests with mocks of external APIs» | partly | Mocked: NBU, Opendatabot, NHTSA-prefill, Telegram, `.delay` of auto-posting. **Not mocked**: the VIN report and registry «within the limit» (13-S9). SMTP is not checked. carVertical and the source of lots (Apify) with a key are not checked (there is no real carVertical adapter, `integrations/providers.py:244-245` always returns Stub) |
| §1 main scenario «calculation → request to the broker → Telegram + admin» | **missing** | There is no request model (Lead) (grep over `models.py`). There is neither a Django nor an e2e test |
| §2 «honest status "not configured"» | partly | Demo without a key is checked (Opendatabot, Apify, Telegram 503). The calculator without tariffs is not checked |
| §2 «test data is marked» | matches | `is_estimate` is checked (`pricing/tests.py:276,746`, `tests/test_e2e.py:216`). The demo banner — e2e `catalog.spec.ts:50` |
| §4 stage 0 «basic Playwright tests, stable test environment» | partly | The basic ones exist, CI runs them on the Docker stack. But there are no authorised, mobile and data-isolated from the stack tests (registrations accumulate in the DB) |
| §4 stage 6 «mobile version» | **missing** | In `playwright.config.ts:40-45` there is only Desktop Chrome |

## Security and personal data

| ID | Level | Problem | File:line | How to fix |
|---|---|---|---|---|
| 13-S1 | critical | `GET /deals/listing-buyers/<id>/` returns the buyers' email/full name, and there is not a single test (neither 401, nor 403 for a stranger, nor staff) | `deals/views.py:91-107`, `deals/urls.py:18`, `deals/tests.py` | Add tests: anonymous → 401, stranger → 403, owner → own buyers, staff → 200 |
| 13-S2 | important | `me/calculations`, `me/shipments`, `me/trusted-shops`, `me/trusted-shops/<pk>`, `dealers/application` without tests of 401 and isolation | `users/urls.py:32-35,40`, `users/views.py:63-111,147-151` | A test for each: anonymous → 401, someone else's object → 404/empty list |
| 13-S3 | important | Confirm/cancel/review of deals by a stranger through the API are not checked (only the service). The list `/deals/` of a stranger is not checked | `deals/tests.py:236-321` | API tests: outsider → 403/404, others' deals are not visible in the list |
| 13-S4 | important | `notifications/mark-read` with a foreign `id`, GET/PATCH of someone else's saved-search, `DELETE telegram/link/`, `favorites/status` and `unread-count` without 401 | `tests/test_favorites…py:99-112,236-240`; `telegram_bot/views.py:47-60` | Tests for a foreign id (the status of someone else's notification does not change), 401 for each |
| 13-S5 | important | `/api/v1/vehicles/` (AllowAny) returns the VIN of all cars, including wholesale ones and those in containers. A VIN-leak test exists only for shipments, `vehicles/tests.py` is empty. The problem itself is in package 04 | `vehicles/views.py:11-23`, `core/settings.py:223-224`, `vehicles/tests.py:1-2` | Test: anonymous/buyer do not receive the VIN of wholesale/shipment cars |
| 13-S6 | important | The tests fix the behaviour of issue #24: the checkout sum from the client is considered correct. There is no test «the server ignores the client's `amount`» | `payments/tests.py:30-35`, `tests/test_e2e.py:291-298` | After fixing #24 — a test: the client sum is ignored, the server price is taken |
| 13-S7 | important | There is not a single test for the requirements of §3: cookie/CSRF, email confirmation, captcha, password reset/change, revocation of sessions, brute-force blocking, account deletion/export, EXIF, broker role. The functions are mostly absent (package 01) | — | Write tests together with the functions of stage 1 |
| 13-S8 | important | Photo upload: there are no tests of the size limit, of content substitution (text with `image/jpeg`), of EXIF removal, of a safe file name. The type is checked only for GIF by content-type | `local_listings/views.py:280-295`, `local_listings/tests.py:506-510` | Tests: > N MB → 400, non-image → 400, EXIF GPS is absent after upload |
| 13-S9 | important | Tests without a mock of a paid external API: `VinReportAccessTest.test_authenticated_allowed` (the real `get_opendatabot_provider`), `test_within_limit_responds_normally` (registry), `test_apify_no_token_returns_demo_true` (depends on the absence of `APIFY_TOKEN`). `.env` is loaded in tests (`core/settings.py:14`), only Telegram is zeroed (`:406-407`). If the local `.env` has a key, there will be real paid requests. The presence of keys in `.env` is not verified: reading `.env` is blocked | `integrations/tests.py:582-585,452-462`; `tests/test_e2e.py:555-567` | Mock the providers in these tests or zero `OPENDATABOT_API_KEY`/`APIFY_TOKEN`/`LIQPAY_*` under `_testing`, as for Telegram |
| 13-S10 | desirable | E2E registers real users in the stack's DB and does not clean them up. With `E2E_BASE_URL` on production these are junk accounts in the live DB | `frontend/e2e/negative.spec.ts:16,49-61`, `playwright.config.ts:21` | A separate test DB/stack or cleanup via the API in `globalTeardown`. Ban running on the production URL |
| 13-S11 | desirable | Admin actions `hide_listing`, `ban_reported_user` through the admin are not tested (admitted) | `docs/BACKEND_TESTS.md:169` | Tests through `Client` with the admin logged in |
| 13-S12 | desirable | `POST /listings/create/` (import listing): the right to create is not checked, `IsAuthenticated` is enough | `listings/views.py:84-86` | Test: an ordinary buyer → 403 (if so intended) |

## Readiness for configuration

| ID | What is hardcoded / depends on the environment | File:line | Where to move |
|---|---|---|---|
| 13-C1 | Tests inherit `.env` (`load_dotenv`, `override=False`). Apart from Telegram, the keys of external APIs are not zeroed, and the test result depends on the local `.env` | `core/settings.py:14,302,328,331,406-407` | Under `_testing` zero all provider keys. A separate `settings_test` |
| 13-C2 | With `REDIS_URL` and `DEBUG=false` (e.g. `docker compose exec backend python manage.py test`) the cache is a live Redis, and `cache.clear()` in the tests will wipe the production cache. Celery stops being eager, and `.delay` goes to the broker | `core/settings.py:145-156,358-365`; `cache.clear()`: `pricing/tests.py:768,856`, `integrations/tests.py:137,476,499`, `tests/test_e2e.py:536` | In tests force `LocMemCache`/`DummyCache` and `CELERY_TASK_ALWAYS_EAGER=True` |
| 13-C3 | The numbers of the tests are tied to placeholder seed values: us_land $500, eu_to_ua $350, Copart fees. Editing the seed by the owner will break the tests. This is normal, but it is nowhere described | `pricing/tests.py:711-758`, `tests/test_e2e.py:222-239`, `pricing/management/commands/seed_auction_fees.py:15` | Note in `LAUNCH_CHECKLIST.md`/`BACKEND_TESTS.md` that the tests use their own seed, not the admin data |
| 13-C4 | The E2E depend on the stack's data: the seed of tariffs for the calculation (`catalog.spec.ts:53-83`); lots for «Свежих авто» (fresh cars) are not checked. There are no fixtures — the tests work only on a «clean» stack with seed | `docker/entrypoint.sh:20-22`, `frontend/e2e/home.spec.ts:4-7` | Fixtures via the API in `globalSetup` (with marked test data) |
| 13-C5 | `baseURL` by default `http://localhost`, there is no `webServer` | `frontend/playwright.config.ts:21` | OK for CI. Add `webServer` or an explicit check of the stack's readiness |

## Code quality

| ID | Level | Problem | File:line |
|---|---|---|---|
| 13-Q1 | important | **False-green e2e «without consent the form is not submitted».** `toHaveURL(/register/)` runs instantly, before a possible navigation. `not.toBeChecked()` is trivial. The email is fixed `e2e-consent@example.com`: if `required` is removed, only the first run fails, after that the email is already taken, the form stays on `/register`, and the test is green again. It is necessary to check `validity.valueMissing` of the checkbox and the absence of a request to `/auth/register/` | `frontend/e2e/register.spec.ts:22-34` |
| 13-Q2 | important | **False-green e2e «empty form».** Only the consequence `toHaveCount(0)` is checked right after the click, while the result arrives asynchronously, so the check passes instantly. It contradicts the file's own rule (`negative.spec.ts:4-7`) and `TEST_CASES.md:205-212` | `frontend/e2e/negative.spec.ts:136-143` |
| 13-Q3 | desirable | The other negative calculator tests: «no result» is checked instantly, while `validity.*` proves the presence of the attribute `min`/`max`, but not the blocking of submission. They will not catch `noValidate` on the form. It is necessary to watch the absence of a request to `/pricing/calculate/` | `frontend/e2e/negative.spec.ts:91-134` |
| 13-Q4 | desirable | The server error is checked by the CSS class `.text-red-600`, the text is not compared | `frontend/e2e/negative.spec.ts:67,79` |
| 13-Q5 | important | **False-green Django test.** `test_phone_not_in_list_response`: the ad is in `pending`, the list is always empty, `if results:` — the check is never executed. In `TestContactEndpoint.test_phone_not_in_list` there is no check that the list is not empty | `local_listings/tests.py:112-119,847-850` |
| 13-Q6 | important | `TestAuctionFeeBoundary` is declared as a check of the tier boundaries, but passes a ready stub tier: the bid of choice has no effect, the test cannot fail due to a boundary error. `test_percent_fee_rounding` does not check ROUND_HALF_UP (8333×0.06 = 499.98 exactly). Only `TestIAAITierBoundaryDB` checks the real boundaries | `pricing/tests.py:523-543` |
| 13-Q7 | desirable | `assertRaises(ValueError, msg='…')`: `msg` is the text on failure, the text of the exception is not compared. The test is green for any `ValueError` | `deals/tests.py:77,86,91` |
| 13-Q8 | desirable | «Repeated run does not duplicate»: green also when `count_first == 0`, that is, when the task does not work at all | `tests/test_favorites_notifications_saved_searches.py:269-287` |
| 13-Q9 | desirable | `test_rates_date_in_response` checks the key `warning`, not the date of the rates | `tests/test_e2e.py:241-244` |
| 13-Q10 | desirable | Too wide asserts: `assertIn(status, (200, 201, 400))`, `assertNotEqual(…, 429)`, `assertIn(…, [400, 401])` | `integrations/tests.py:460`, `tests/test_e2e.py:563`, `local_listings/tests.py:941,954` |
| 13-Q11 | desirable | Throttling tests mock `allow_request=False`, that is, they check only the connection of the class. The real limit of `expensive` and the limits of `messages`/`contact` are not checked, although the header promises «>10 requests → 429» | `integrations/tests.py:501-516`, `tests/test_e2e.py:529-553`, `core/settings.py:233-239` |
| 13-Q12 | desirable | Duplication. B2B gating: `users/tests.py:129-153`, `tests/test_e2e.py:406-449`, `listings/tests.py:34-75`. Wholesale in the catalogue: `users/tests.py:158-198` and `tests/test_e2e.py:451-458`. Consent: `users/tests.py:252-261` and `tests/test_e2e.py:128-132`. 409 of the dealer: `users/tests.py:95-98` and `tests/test_e2e.py:516-525`. Registry 401/429: `integrations/tests.py:478-516` and `tests/test_e2e.py:540-572`. Helpers `_make_user`/`_make_listing`/`_auth` are copied into 9 files, there is no common `tests/factories.py` | see lines |
| 13-Q13 | important | A possible dependence on order. The tariff cache (LocMem) survives the rollback of the `TestCase` transaction, and `_lookup_tier` reads the tiers from the cache (`pricing/views.py:53`). Classes that seed tariffs in `setUpClass` leave objects of deleted rows in the cache. `cache.clear()` is only in some classes. Right now no test expects empty tariffs, so the risk is hidden (not verified by a run) | `pricing/tests.py:576-579,645-649`, `tests/test_e2e.py:157-161` |
| 13-Q14 | desirable | The tests call the private `pricing.views._lookup_tier/_lookup_fixed_fees/_active_on`. The business logic lives in views (CLAUDE.md item 1), the tests are bound to private names. The end-to-end «calculation» duplicates the assembly of the snapshot by hand instead of calling the service | `pricing/tests.py:584,602,669-709` |
| 13-Q15 | desirable | `setUpClass` + `call_command` instead of `setUpTestData` | `pricing/tests.py:576-579,645-649`, `tests/test_e2e.py:157-161` |
| 13-Q16 | desirable | The sitemap is checked by the substring `'/ua'`, not by `<loc>…/ua</loc>` | `frontend/e2e/ssr.spec.ts:51-53` |
| 13-Q17 | desirable | Empty `tests.py` stubs | `cars/tests.py:1-2`, `vehicles/tests.py:1-2` |
| 13-Q18 | important | No authorised e2e (`globalSetup`/`storageState`), no mobile project, no Firefox/WebKit | `frontend/playwright.config.ts:10-46` |
| 13-Q19 | desirable | The documentation diverges from the code. `TEST_CASES.md:5` — «394 шт.» (394 pcs.) and «Issue #7» (the fact is 433, the analysis is already in `BACKEND_TESTS.md`). `BACKEND_TESTS.md:65`: `TestLandedCostE2ECopartBroker` — «сквозной расчёт через API» (end-to-end calculation through the API), but in fact internal functions are called (`pricing/tests.py:651-709`), the calculation through the API is in `tests/test_e2e.py:150`. `BACKEND_TESTS.md:62,118` — «границы тиров» (tier boundaries) for `TestAuctionFeeBoundary` (see 13-Q6). `BACKEND_TESTS.md:120` — the class `TestTokenDisabledInTests` does not exist, there is `TelegramTokenDisabledInTestsTest` (`telegram_bot/tests.py:500`). `BACKEND_TESTS.md:15` — «переменных окружения не нужно» (no environment variables are needed), but `.env` is loaded (13-C1). `BACKEND_TESTS.md:75` — `TestAntispamListing` is not about the phone in the list. `BACKEND_TESTS.md:102` — «after the limit 429» (see 13-Q11). `tests/test_e2e.py:3` — «in-memory SQLite», but CI uses PostgreSQL. `TEST_CASES.md:221` — «кабинет покрыт backend-тестами» (the cabinet is covered by backend tests), but `me/*` is not covered. The number of tests by apps (`BACKEND_TESTS.md:29-43`) and e2e (`TEST_CASES.md:50-65`) **matches** the fact. Coverage 83% (`:137`) and time 4.5 min (`:23`) are not verified | `docs/BACKEND_TESTS.md`, `docs/TEST_CASES.md` (see lines) |

## Tests

**What exists.** 433 Django tests in 13 files and 33 Playwright tests in 6 files (section «Composition»). Strong points:

- the calculator: `Decimal`, excise, VAT, EV/PHEV, seed boundaries of IAAI;
- rights to local ads and visibility by statuses;
- the runtime of the Telegram bot through a real webhook;
- N+1 for two catalogues;
- CHECK constraints;
- idempotency of the LiqPay callback and of the import.

**Needed Django tests (priority).**
1. `deals/listing-buyers/<id>/`: 401, a stranger → 403, owner and staff → 200 (13-S1).
2. `auth/me/calculations|shipments|trusted-shops(<pk>)`, `dealers/application/`: 401 and isolation (13-S2).
3. API of deals: a stranger on confirm/cancel/review → 403/404, `/deals/` does not show others' (13-S3).
4. `notifications/mark-read` with a foreign id, `saved-searches/<pk>` GET/PATCH by a stranger, `DELETE telegram/link/`, 401 for `favorites/status` and `unread-count` (13-S4).
5. `vehicles/`: the VIN of wholesale/shipment cars is not given to strangers (13-S5).
6. Checkout: the server ignores the client's `amount` (after issue #24) (13-S6).
7. Photos: size, content substitution, EXIF GPS removed (13-S8).
8. Calculator: empty tariffs → an honest «не настроено» (not configured), not a 500 and not fake figures. `Calculation` stores a snapshot of the inputs and rates.
9. Real throttling limits (`override_settings` with `'expensive': '2/min'` → the third request gets 429). The login attempt limit — after the function appears.
10. All §3 functions of stage 1 as they are implemented: password reset (one-time link, term), password change with revocation of the refresh, account deletion and export, cookie-JWT + CSRF.
11. Mocks for the VIN report and the registry «within the limit» (13-S9). Zeroing of provider keys under the test runner (13-C1).
12. Fix the false-greens: 13-Q5, 13-Q6, 13-Q8.

**Needed Playwright scenarios.**
- `globalSetup`: login via the API and `storageState` for buyer, dealer and staff. Test data is marked and deleted in `globalTeardown`.
- Cabinet: a guest on `/cabinet` (and other closed pages) → redirect to `/login`; an authorised user sees his own ads.
- C2C: submission of an ad → pending → moderation through the API by the admin → appearance in `/ua`. Bypass: someone else's ad cannot be edited (no button, a direct URL → error).
- Messages: start a correspondence, a reply, the unread counter. Someone else's correspondence by URL → 403/404.
- Favourites and saved search: add/delete, empty states.
- B2B: an ordinary user → no access, a verified dealer → the board.
- Dealer request: without consent → error, with consent → pending.
- Calculator → request to the broker (after the function appears, brief §1).
- A mobile project (for example `devices['Pixel 7']`) for the home page, catalogues, calculator and header.
- Fix 13-Q1 and 13-Q2: check the absence of a network request, `validity.valueMissing` of the checkbox, a unique email.

## Summary (≤15 lines)

- The readiness of the package «Tests» is **about 55%**. The back end is covered widely (433 tests, the numbers in `BACKEND_TESTS.md` match the fact), the e2e is narrow: 33 tests, only public pages, without authorisation and without a mobile project.
- **13-S1 (critical):** `deals/listing-buyers/<id>/` returns the buyers' email/full name, there are no tests at all.
- The requirement of brief §3 «401/403 for each endpoint with personal data» is not met. Of the 36 endpoints, 9 have not a single test (`me/*`, `dealers/application`, `listing-buyers`, `telegram/link`, `listings/create`, `vehicles/`), 12 more are partly covered (13-S2…S5).
- The tests for §3 (cookie/CSRF, password reset, login limit, deletion/export, EXIF) are absent together with the functions (13-S7). The tests fix issue #24 (13-S6).
- False-greens: e2e `register.spec.ts:22-34` and `negative.spec.ts:136-143` (13-Q1, Q2), Django `local_listings/tests.py:112-119` (13-Q5). In addition, `TestAuctionFeeBoundary` does not check the boundaries (13-Q6).
- Network and environment: three tests without a mock of a paid API with a key in `.env` (13-S9, 13-C1). `cache.clear()` with `REDIS_URL` will wipe a live Redis (13-C2). The tariff cache survives the rollback of the transaction — a hidden dependence on order (13-Q13).
- Mocks of external APIs exist for NBU, Opendatabot, NHTSA-prefill and Telegram. For SMTP, Apify with a token, NHTSA decode — they do not.
- Documents: `TEST_CASES.md:5` is outdated (394 → 433). In `BACKEND_TESTS.md` there are four inaccuracies (13-Q19).
- The trap «run Playwright from `frontend/`» is documented (`TEST_CASES.md:24-31`). The name `test-1.spec.ts` is kept by the owner's decision.
