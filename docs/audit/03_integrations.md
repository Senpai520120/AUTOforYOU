# Audit: 03 «Интеграции» (`integrations/`)

Branch `finish-site` @ `d4cbfab`. Tests were not run (test runs are tracked separately in STATUS.md). One check of httpx behaviour was done locally with the `.venv` interpreter, without network (see 03-S1).

## Composition

| File | Lines | Purpose |
|---|---|---|
| `integrations/providers.py` | 374 | Interfaces (ABC) and implementations: VIN report (stub), NHTSA vPIC, auction history (BidFax stub), Opendatabot (stub + real), lots (Manual + Apify), factories `get_*_provider` |
| `integrations/views.py` | 241 | 4 API views: VIN report, VIN decode NHTSA, UA registry (Opendatabot), lot import |
| `integrations/tasks.py` | 104 | Celery: `import_lot_task`, `send_notification` (Telegram) |
| `integrations/importer.py` | 77 | Service `import_lot`: upsert Vehicle + VehicleImage + Listing |
| `integrations/models.py` | 40 | `RegistryReport`, `VinReport` (cache of provider responses) |
| `integrations/admin.py` | 19 | Admin of the caches (read only) |
| `integrations/serializers.py` | 21 | `LotImportRequestSerializer` |
| `integrations/tests.py` | 590 | 46 tests |
| `integrations/management/commands/import_lot.py` | 111 | CLI lot import (manual/apify) |
| `integrations/management/commands/upload_lot_photos.py` | 74 | Re-download of lot photos from `source_url` into storage |
| `integrations/apps.py` | 5 | AppConfig |
| `migrations/0001_initial.py` | 31 | Creation of `VinReport` |
| `migrations/0002_registryreport.py` | 28 | Creation of `RegistryReport` |

**Models:** `RegistryReport` (`integrations/models.py:4`): vin, plate, provider, payload JSON, demo, created_at, without indexes and uniqueness. `VinReport` (`integrations/models.py:24`): vin, provider, report_data JSON, demo, `unique_together (vin, provider)` (`:35`).

**Endpoints** (`core/urls.py:15-18`):
| Path | View | Access | Throttle |
|---|---|---|---|
| `GET /api/v1/vehicles/<vin>/report/` | `VinReportView` (`views.py:34`) | IsAuthenticated | `expensive` |
| `GET /api/v1/vehicles/<vin>/decode/` | `VinDecodeView` (`views.py:91`) | AllowAny (default, `core/settings.py:222`) | `expensive` |
| `GET /api/v1/vehicles/<vin>/registry/?plate=` | `RegistryReportView` (`views.py:140`) | IsAuthenticated | `expensive` |
| `POST /api/v1/lots/import/` | `LotImportView` (`views.py:206`) | IsAdminUser | none |

The frontend does not call any of these four endpoints (grep over `frontend/` — no matches). In practice only `NHTSAVinDecodeProvider` is used, via `local_listings/views.py:217` (`/api/v1/local/vin-prefill/<vin>/`, `frontend/api/local.ts:46`), and `send_notification` from `deals/services.py:16`, `local_listings/services.py:75`, `local_listings/tasks.py:10,47`, `messaging/services.py:127`, `saved_searches/tasks.py:48`.

## Functions

| Function | State | file:lines | Comment |
|---|---|---|---|
| VIN decode NHTSA vPIC | done | `providers.py:70-117`, `views.py:91-117` | Real free API, timeout 10 s, cache in `VinReport`. No demo implementation and no error logs |
| VIN report (accidents, mileage, owners — carVertical etc.) | stub | `providers.py:23-50`, `:244-245` | The factory always returns `StubVinProvider`; there is no real carVertical client at all |
| Auction history (BidFax) | stub | `providers.py:128-144`, `:248-249` | Stub only, no implementation |
| UA registries (Opendatabot) | partial | `providers.py:175-239`, `views.py:140-183` | A real client exists, URLs not checked against the documentation (`:149-152`), the key leaks into the response (03-S1), errors are cached forever (03-Q1) |
| Aggregated VIN report | stub | `views.py:44-73` | Always `demo: True`, cache with a hard-coded `provider='stub'` (`:50`, `:71`); Opendatabot data goes into it without its flag/error |
| Manual lot import (API/CLI) | done | `providers.py:313-322`, `views.py:209-241`, `commands/import_lot.py` | Works; normalization may raise an exception (03-Q3) |
| Lot import via Apify | stub | `providers.py:325-366` | Actor ID hard-coded as `YOUR_ACTOR_ID` (`:351`); without a token it returns a response without VIN → misleading 400 «VIN обязателен» [VIN is required] (03-Q6) |
| Service `import_lot` | partial | `importer.py:16-77` | Duplicate Listing when the status changes (03-Q2), no `transaction.atomic`, price = auction bid |
| Celery `import_lot_task` | dead code | `tasks.py:10-42` | Called nowhere, not in `CELERY_BEAT_SCHEDULE` |
| Celery `send_notification` (Telegram) | done | `tasks.py:47-104` | Without a token it silently skips; autoretry in practice does not fire (03-Q5); log with telegram_id (03-S4) |
| Moving lot photos to storage | partial | `commands/upload_lot_photos.py` | No size limit, no type check, no EXIF removal (03-S5); photo rights — issue #11 |
| Integration status in admin | missing | `admin.py:6-19` | Admin shows only report caches; no model/page «provider → configured/demo/error» |
| Demo/real switch with one variable | missing | `providers.py:244-257`, `:369-374` | The mode is determined only by the presence of a key; there is no explicit `*_PROVIDER=demo|real` |

### Summary table of providers (brief, section 2)

| Provider | Where | Interface | Real | Demo/sandbox | `.env` switch | Without key | Status in admin | Timeout/retries/errors | Cache | Tests |
|---|---|---|---|---|---|---|---|---|---|---|
| NBU rate | `pricing/nbu.py:14-68`, `pricing/tasks.py:23` | no | yes (urllib, `nbu.py:35`, timeout 10) | no | no (no key needed) | n/a; on failure raises URLError, task logs it | no (only table `ExchangeRate`) | timeout present, retries — not checked | table `ExchangeRate` by date | not checked (package 02) |
| VIN / NHTSA | `integrations/providers.py:70` | no (class without ABC) | yes | no | no (no key needed) | n/a; error → `{'error': str(exc)}` | no | timeout 10 s, no retries, no logs | `VinReport` without TTL | via `local_listings/tests.py` (vin-prefill); `integrations/tests.py` only throttle (`:509`) |
| carVertical (VIN history) | `integrations/providers.py:17-50` | yes (`VinProvider`) | **no** | yes (stub, `demo: True`) | no, factory hard-wired to stub (`:244`) | returns fake «Toyota Camry salvage» for any VIN with `demo: True` | no | n/a | `VinReport(provider='stub')` forever | only 401/access (`tests.py:570-590`) |
| BidFax (auction history) | `integrations/providers.py:122-144` | yes | **no** | yes (stub) | no (`:248`) | fake lot with `demo: True` | no | n/a | as part of the VIN report | no |
| Opendatabot | `integrations/providers.py:155-239` | yes | yes (httpx) | yes (stub `:161` — dead; demo branch inside real `:190`) | `OPENDATABOT_API_KEY` (`core/settings.py:328`) — presence of the key | `demo: True`, does not crash | no | timeout 10 s, no retries, no logs, key in error text (03-S1) | `RegistryReport` without TTL, errors are cached too | 16 tests (`tests.py:32-240`, `:471-509`) |
| Copart/IAAI lots (Apify) | `integrations/providers.py:304-374` | yes (`AuctionLotProvider`) | skeleton (actor `YOUR_ACTOR_ID`) | Manual provider (not demo, a working manual input) | `APIFY_TOKEN` (`core/settings.py:331`) — presence of the key | `demo: True` without VIN → 400 «VIN обязателен» | no | timeout 60 s, no retries | no | 2 tests without token (`tests.py:315-330`, `:452`) |
| LiqPay | `payments/liqpay_client.py:27-40` | no (one class) | yes | sandbox `LIQPAY_SANDBOX` (`core/settings.py:303`, default `true`) | `LIQPAY_SANDBOX` | not checked (no check for empty keys in `from_settings`) | not checked | not audited | n/a | not audited (payments package) |
| SMTP | `core/settings.py:335-344` | yes (Django EMAIL_BACKEND) | smtp-backend | console-backend (default) | `EMAIL_BACKEND` | letters go to the console; `send_mail(..., fail_silently=True)` (`users/services.py:74`, `local_listings/services.py:62`) — errors are swallowed | no | not checked | n/a | not audited |
| Telegram | `integrations/tasks.py:47-104`, `telegram_bot/` | no | aiogram | no (without token — «пропуск» [skip]) | `TELEGRAM_BOT_TOKEN` (`core/settings.py:399`) | silently skips (`tasks.py:68-71`) | no | autoretry on OSError/ConnectionError (`tasks.py:50`) | n/a | `telegram_bot/tests.py:342-363` (4 tests) |

## Check against BRIEF.md

| Brief item | Assessment | Details |
|---|---|---|
| §2 «External APIs — via adapters: interface + real + demo» | partly contradicts | ABC interfaces exist for VIN, BidFax, Opendatabot, lots (`providers.py:17,122,155,304`). NHTSA, NBU, LiqPay, Telegram have no interface. A real implementation of carVertical and BidFax does not exist at all; Apify is a skeleton with a placeholder |
| §2 «Switching — one variable in `.env`» | not enough | No explicit `VIN_PROVIDER` / `LOTS_PROVIDER` / `INTEGRATIONS_DEMO`. For Opendatabot/Apify the mode = «key is set»; for VIN/BidFax it cannot be switched (factories are hard-wired to stub) |
| §2 «If there is no key — does not crash» | matches | Opendatabot, Apify, Telegram without a key do not crash (tests `tests.py:32-50`, `:315-330`) |
| §2 «Does not show a fake as real» | partly | Demo is marked `demo: True`, but: (a) `.env.example` contains non-empty placeholders `OPENDATABOT_API_KEY=your_opendatabot_api_key`, `APIFY_TOKEN=your_apify_token`, which switches on real mode with errors instead of an honest «not configured» (03-C1); (b) the VIN report returns plausible fake make/model/accidents for any VIN (`providers.py:34-47`) — there is no UI for it, but the API is public to any logged-in user |
| §2 «Admin sees the integration status» | not enough | Nothing. `admin.py` shows only caches |
| §2 «Single list for the owner (LAUNCH_CHECKLIST)» | not enough | `docs/LAUNCH_CHECKLIST.md` is missing; `APIFY_ACTOR_ID` requires a code change |
| §2 «Test data is marked and the marks disappear by themselves» | partly | For Opendatabot the flag depends on the key, but the `RegistryReport` cache is not invalidated → after the key is entered, old demo responses stay forever (03-Q1) |
| §3 «Secrets only in `.env`, logging without personal data» | contradicts | The Opendatabot key gets into the JSON response and the DB (03-S1); telegram_id in info logs (03-S4) |
| §3 «Uploads: type, size, EXIF» | contradicts | `upload_lot_photos` does none of this (03-S5) |
| §4 stage 3 «Adapters + demo + status for all providers» | not enough | See the summary table: none of the 8 providers has the full set |
| §6 «No silent stubs» | contradicts | `import_lot_task` is dead code; `StubOpendatabotProvider` is not used (`providers.py:161`); `send_notification` without a token silently returns `sent: False` with no status for the admin |

## Security and personal data

| ID | Level | Problem | file:line | How to fix |
|---|---|---|---|---|
| 03-S1 | critical | The Opendatabot API key is passed in the query (`params={'apikey': ...}`). On an HTTP error `str(exc)` from httpx contains the full URL with `?apikey=<KEY>` (verified: `"Client error '401 Unauthorized' for url '...?apikey=SECRET123'"`). This text is returned to any logged-in user in the `error` field and is saved in `RegistryReport.payload` (visible in admin and served from the cache to everyone) | `providers.py:209`, `:212-219`; `views.py:173-183` | Return a generic error text, details — to the log with masking; pass the key in a header, if the API allows it |
| 03-S2 | important | The `raw` field (full Opendatabot response) and `owners` are given to any logged-in user and stored indefinitely. If they contain owner data — it is personal data of third parties (the response format is not verified) | `providers.py:236-238`; `views.py:183` | Return only a whitelist of fields, do not return `raw`; TTL/cache cleanup |
| 03-S3 | important | VIN/number is validated only by length. Django decodes `%3F`/`%23` in the path parameter, and the value is substituted into the external API URL via `.format()` without escaping → the path/query of the request to Opendatabot/NHTSA can be changed; a plate longer than 20 characters fails on Postgres (500) | `views.py:45-47`, `:96-101`, `:146-158`; `providers.py:80`, `:203-205` | Regex `^[A-HJ-NPR-Z0-9]{17}$` for VIN, `^[A-ZА-ЯІЇЄ0-9]{4,10}$` for the number [Cyrillic letters kept as in the original pattern]; `httpx.URL` with escaping |
| 03-S4 | desirable | `telegram_id` and user pk (identifier of a person) are written to the info log | `tasks.py:103` | Log only the pk or nothing |
| 03-S5 | important | `upload_lot_photos` downloads from any `source_url` with `follow_redirects=True`, without a size limit (the whole response into memory), without checking that it is an image (extension from Content-Type, otherwise `.jpg`), without removing EXIF; photo rights — issue #11 | `commands/upload_lot_photos.py:59-71` | Stream with a limit, check via Pillow, re-save without EXIF, whitelist domains |
| 03-S6 | desirable | `VinDecodeView` is open to anonymous users (AllowAny by default) and returns the text of the httpx exception; there are no internal secrets, but details are exposed | `views.py:91-117`; `providers.py:85-86` | Generic error text + log |
| 03-S7 | desirable | `VinReportView` gives a logged-in user a plausible fake report (accidents, salvage, 2 owners) for any VIN; the `demo: True` flag exists, but there is a risk of showing it as real once the UI is connected | `providers.py:29-50`, `views.py:59-69` | If the provider is absent, return `{'configured': false}`, without fake fields |

## Readiness for configuration

| ID | What is hard-coded / stub / placeholder | file:line | Where to move it |
|---|---|---|---|
| 03-C1 | `.env.example` contains non-empty placeholders `OPENDATABOT_API_KEY=your_opendatabot_api_key`, `APIFY_TOKEN=your_apify_token` (also `LIQPAY_*`). Copying `.env.example` → `.env` enables real mode with a knowingly wrong key | `.env.example` (section External APIs / LiqPay) | Leave empty or comment out; factories should treat a placeholder as «not configured» |
| 03-C2 | Apify actor ID `YOUR_ACTOR_ID` directly in the code | `providers.py:351` | `.env`: `APIFY_ACTOR_ID` |
| 03-C3 | Base URLs of providers (NHTSA, Opendatabot) in the code; Opendatabot is marked «check» | `providers.py:56`, `:149-152` | `.env` (optional) + check against the documentation |
| 03-C4 | Factories for VIN and BidFax hard-wire stub, no switch | `providers.py:244-249` | `.env`: `VIN_REPORT_PROVIDER=demo|carvertical`, `AUCTION_HISTORY_PROVIDER=demo|bidfax` |
| 03-C5 | No single «integration mode» and status: no admin model/page `IntegrationStatus` (provider, configured, mode, last error, time of last success) | `admin.py:1-19` | An admin model or dashboard page reading settings + error log |
| 03-C6 | No TTL for the report cache (forever) | `views.py:50`, `:103`, `:165-167` | `.env`/admin: `VIN_REPORT_CACHE_DAYS`, `REGISTRY_CACHE_DAYS` |
| 03-C7 | Demo response strings (`'Toyota'`, `'Copart Dallas'`, `sale_price_usd: 8500`) and notification texts in a mix of RU/UA | `providers.py:34-49`, `:136-141`, `:171`, `:196` | Remove fake fields; texts — into i18n |
| 03-C8 | Import defaults `year=2000`, `make='Unknown'`, `fuel_type='petrol'` — invented data gets into the catalog as real | `providers.py:281-283`, `:293`; `importer.py:38-42` | Require the fields or mark the lot as incomplete |
| 03-C9 | Timeouts (10 s, 60 s, 15 s) are hard-coded | `providers.py:82`, `:209`, `:358`; `upload_lot_photos.py:59` | `.env` (desirable) |
| 03-C10 | The sender of the letter `'noreply@autoforyou.ua'` is hard-coded instead of `DEFAULT_FROM_EMAIL` (outside the package, noted) | `users/services.py:74`, `local_listings/services.py:62` | `settings.DEFAULT_FROM_EMAIL` |

## Code quality

| ID | Level | Problem | file:line |
|---|---|---|---|
| 03-Q1 | important | `RegistryReportView` saves to the cache any response, including `error` and `demo: True`, and always returns it (`.first()` without TTL). One network failure or a request before the key is entered «freezes» the response for this VIN/number forever; after the key is entered, the «demo» mark does not disappear by itself | `views.py:163-181` |
| 03-Q2 | important | `import_lot` looks up Listing by `(vehicle, status=IN_TRANSIT)`: if the listing has changed status (active/sold), a repeated import creates a second listing for the same Vehicle | `importer.py:62-70` |
| 03-Q3 | important | `_normalize_lot` is declared as «does not raise exceptions», but `int(raw.get('year'))`, `int(engine_cc)`, `int(mileage_km)` raise ValueError on a non-numeric value → unhandled 500 in `LotImportView` (the exception is outside `try`) | `providers.py:293-297`; `views.py:218` |
| 03-Q4 | important | `VinReportView`: cache by hard-coded `provider='stub'`; Opendatabot data (including real data when a key is present) is embedded in the report with a common `demo: True`, the Opendatabot error is lost; `RegistryReport` is not written in this case — repeated paid calls for different VINs | `views.py:50-71` |
| 03-Q5 | important | `autoretry_for=(OSError, ConnectionError)`: httpx exceptions do not inherit from OSError (verified: `issubclass(httpx.ConnectError, OSError) == False`); for aiogram network errors are mostly not OSError either (not fully verified) → retries in practice do not work. The providers themselves have no retries | `tasks.py:12`, `:50` |
| 03-Q6 | important | Apify without a token returns `demo: True, vin: None` without `error` → `LotImportView` answers 400 «VIN обязателен» [VIN is required], not «Apify не настроен» [Apify is not configured]; the test accepts any of 200/201/400 | `providers.py:338-344`; `views.py:223-229`; `tests.py:452-463` |
| 03-Q7 | desirable | Dead code: `import_lot_task` is called nowhere; `StubOpendatabotProvider` is not used (both branches of the factory create Real); `get_lot_provider` has two identical branches | `tasks.py:10-42`; `providers.py:161-172`, `:252-257`, `:369-374` |
| 03-Q8 | desirable | Race condition: `VinDecodeView` does `create()` with `unique_together` → IntegrityError (500) on parallel requests; the neighbouring `VinPrefillView` uses `get_or_create` — the NHTSA cache logic is duplicated in two places | `views.py:103-115`; `local_listings/views.py:213-227` |
| 03-Q9 | desirable | For an invalid VIN NHTSA answers 200 with `ErrorCode`, `make=None` — the condition `'error' not in data` lets it through, and the «empty» response is cached forever | `views.py:109-115`; `providers.py:115-116` |
| 03-Q10 | desirable | `RegistryReport` has no indexes on `vin`/`plate` and no uniqueness → duplicates on a race, full scan on cache lookup | `models.py:4-21` |
| 03-Q11 | desirable | `import_lot` without `transaction.atomic`: partly created Vehicle/photos remain if the Listing fails | `importer.py:35-77` |
| 03-Q12 | desirable | Providers log nothing (`except Exception` → dict); the admin does not learn about failures. Broad `except Exception` | `providers.py:85`, `:212`, `:365` |
| 03-Q13 | desirable | Listing price = auction `final_bid` in USD; when 0 — a listing with price 0 | `importer.py:60-75` |
| 03-Q14 | desirable | `send_notification` is in `integrations`, although it is Telegram — duplicates the responsibility of `telegram_bot/`; `asyncio.run` + a new `Bot` for each message | `tasks.py:47-104` |
| 03-Q15 | desirable | `LotImportView` has no throttle; the `import_lot` CLI takes «the first superuser» as the seller by default | `views.py:206-207`; `commands/import_lot.py:101-111` |

## Tests

**Covered** (`integrations/tests.py`, 46 tests):
- Opendatabot provider without key/with key, mock httpx (8 tests, `:32-127`);
- registry endpoint: fields, cache, repeated request, 400, search by number, DB record (8, `:130-240`);
- ManualLotProvider (7, `:271-312`), Apify without token (2, `:315-330`);
- service `import_lot` (7, `:333-395`), import endpoint: admin/403/401/400/repeat/apify (6, `:398-463`);
- registry auth (2, `:471-491`), throttle 429 (2, `:494-518`), idempotency of the Celery task (2, `:521-567`), access to the VIN report (3, `:570-590`).
- Outside the package: `send_notification` — `telegram_bot/tests.py:342-363`; NHTSA via vin-prefill — `local_listings/tests.py`.

**Not covered:**
- `NHTSAVinDecodeProvider` and `VinDecodeView` directly (parsing the response, network error, caching, invalid VIN with ErrorCode);
- content of `VinReportView` (demo flag, no fake when «not configured»);
- key leak in the error message (03-S1) — a test «error does not contain apikey» is needed;
- «error is not cached» / TTL (03-Q1);
- non-numeric year/mileage in a lot (03-Q3); repeated import after a Listing status change (03-Q2);
- ApifyLotProvider with a token (mock httpx), empty result, error;
- `upload_lot_photos`, `import_lot` management commands — no tests;
- Celery retries;
- integration status in admin (no such function).

**Required scenarios:**
- Django: for each provider — «key empty → `configured: false`, without fake fields», «placeholder from .env.example → not configured», «real with mock → `demo: false`», «network error → clear text, secret not leaked, not cached», «the .env switch changes the implementation»; admin page of integration status (200 for admin, 403 for others).
- Playwright (after the UI appears): VIN report in demo mode shows a banner «Демо / не настроено» [Demo / not configured]; a provider error shows a clear message; admin sees the integration status; an anonymous attempt to open `/report/` and `/registry/` → 401.

## Summary (≤15 lines)

Readiness of the package ~40%. The adapter framework (ABC + stub/real) exists for 4 providers, Opendatabot and NHTSA really work, without keys the site does not crash, 46 tests.
But the brief §2 requirement is not met for any of the 8 providers: there is no real carVertical/BidFax, Apify is a skeleton with `YOUR_ACTOR_ID`, there is no one-variable `.env` switch, no integration status in admin, no LAUNCH_CHECKLIST.
Critical: **03-S1** — the Opendatabot key leaks into the JSON response to the user and into the DB cache via the httpx exception text (verified).
Important: 03-S2 (raw registry data and owners are given to all logged-in users), 03-S3 (VIN/number without regex → changing the external API URL), 03-S5 (upload_lot_photos without limit/type/EXIF), 03-Q1 (errors and demo responses are cached forever), 03-Q2 (duplicate Listing on repeated import), 03-Q3 (500 on a non-numeric year), 03-Q4 (VIN report mixes real and stub data), 03-Q5 (autoretry does not catch httpx errors), 03-Q6 (Apify without a token gives a false error), 03-C1 (placeholders in .env.example enable real mode).
The frontend does not use `/report/`, `/registry/`, `/decode/`, `/lots/import/`; only NHTSA (vin-prefill) and `send_notification` are actually used.
NBU (`pricing/nbu.py`), LiqPay (`payments/liqpay_client.py`), SMTP (`core/settings.py:335`), Telegram (`telegram_bot/`) are implemented outside the package, without a common interface and status.

Count (S+Q): critical 1 / important 9 / desirable 12; plus 10 configuration findings 03-C1…C10.
