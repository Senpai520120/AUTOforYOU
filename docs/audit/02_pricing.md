# Audit: 02 «Calculator» (`pricing/`)

## Composition

**Files (lines):**

| File | Lines | Purpose |
|---|---|---|
| `pricing/models.py` | 231 | 8 tariff models + `Calculation` |
| `pricing/calculator.py` | 309 | pure calculation «turnkey» and of the auction fee |
| `pricing/views.py` | 419 | `CalculateView`, `ActiveRatesView`, selection of tariffs |
| `pricing/serializers.py` | 62 | input serializer, `CalculationSerializer`, dead `ActiveRatesSerializer` |
| `pricing/cache.py` | 121 | cache of the reference data as a whole, TTL, invalidation |
| `pricing/signals.py` | 54 | post_save/post_delete → cache invalidation |
| `pricing/nbu.py` | 68 | loading of the NBU rate (USD/UAH, EUR/UAH, cross USD/EUR) |
| `pricing/tasks.py` | 28 | Celery task for the NBU rate (beat 09:00, `core/settings.py:375-378`) |
| `pricing/admin.py` | 75 | admin of all models |
| `pricing/urls.py` | 8 | 2 routes |
| `pricing/apps.py` | 8 | connection of the signals |
| `pricing/management/commands/seed_rates.py` | 145 | seed of logistics, rates, excise, pension fee |
| `pricing/management/commands/seed_auction_fees.py` | 206 | seed of the baseline grids of Copart/IAAI |
| `pricing/management/commands/fetch_nbu_rates.py` | 49 | manual loading of the NBU rate `--date` |
| `pricing/tests.py` | 917 | 64 tests |

**Migrations:**
- `0001_initial.py` — the first tariff models and `Calculation` (old scheme `AuctionFeeTier`).
- `0002_initial.py` — FK `Calculation.user`, unique `ExchangeRate(from,to,date)`.
- `0003_excise_rate_real_values.py` — age coefficients removed from the excise, volume ranges and `ev_excise_eur_per_kwh` added.
- `0004_auction_fee_v2.py` — recreation of `AuctionFeeTier` (member/payment/title), new `AuctionFixedFee`.

**Models:** `AuctionFeeTier`, `AuctionFixedFee`, `UsLandRoute`, `OceanFreightRate`, `EuToUaDeliveryRate`, `CustomsExciseRate`, `PensionFundBracket` (all with `valid_from/valid_to` through `DateRangeModel`, `pricing/models.py:6-11`), `ExchangeRate` (by date, `pricing/models.py:144-157`), `Calculation` (`pricing/models.py:209-231`).

**Endpoints** (`core/urls.py:19`, `pricing/urls.py:5-8`):
- `POST /api/v1/pricing/calculate/` — `CalculateView`, AllowAny (globally, `core/settings.py:223-225`), creates `Calculation`.
- `GET /api/v1/pricing/rates/` — `ActiveRatesView`, AllowAny, returns all active tariffs.
- Related: `GET /api/v1/users/me/calculations/` — `users/views.py:63-72`, IsAuthenticated, filter by `user=request.user`.

**Pages (frontend, related):** `/calculator` — `frontend/app/calculator/page.tsx` (141 lines), `frontend/components/calculator/CalcBreakdown.tsx`, `frontend/components/ui/DemoBanner.tsx`.

## Functions

| Function | State | File:lines | Comment |
|---|---|---|---|
| Auction fee (tiers + gate/env/virtual bid) | done | `pricing/calculator.py:34-72`, `pricing/views.py:48-87` | Decimal, ROUND_HALF_UP; tiers from the DB |
| Logistics USA → port | done | `pricing/views.py:180-186` | when periods overlap, the **oldest** record is taken (see 02-Q4) |
| Ocean freight | done | `pricing/views.py:188-194` | no sorting — when periods overlap the order is arbitrary |
| Delivery EU → Ukraine | partial | `pricing/models.py:128-141`, `pricing/views.py:196-200` | one sum «port → UA», **no delivery within Ukraine to a city/region** |
| Customs: excise on ICE (petrol/diesel) | done | `pricing/calculator.py:189-192` | rate × cc/100 × age coefficient |
| Excise EV/PHEV (EUR/kWh) | partial | `pricing/calculator.py:189-190`, `pricing/serializers.py:19` | there is no battery capacity field in the UI → EV excise is always 0 (02-Q3) |
| Import duty, VAT | done | `pricing/calculator.py:198-205` | rates from `CustomsExciseRate` |
| Pension fund fee | partial | `pricing/views.py:239-251`, `pricing/calculator.py:211-214` | the bracket is chosen by the auction price, but applied to the full cost (02-Q2) |
| Age coefficient | done (formula hard-coded) | `pricing/calculator.py:148-155` | min 1, max 15 — in the code, not in the data |
| Currency rate: snapshot at the moment of calculation | done | `pricing/views.py:202-224`, `pricing/calculator.py:289-309` | the rate is in `rates_snapshot`; the fallback takes the newest rate, not «the nearest previous» (02-Q5) |
| Loading of the NBU rate (Celery + command) | done | `pricing/nbu.py:14-68`, `pricing/tasks.py:12-28` | no demo adapter / «not configured» status |
| Snapshot in `Calculation` (inputs, rates, breakdown) | done | `pricing/views.py:328-336` | the date of the actual rate is not written into the snapshot (only the id in meta) |
| `is_estimate` | done (constant) | `pricing/views.py:335,341`, `pricing/calculator.py:140` | always True, does not depend on whether the tariffs are verified |
| Response 422 when there are no tariffs | done | `pricing/views.py:253-277` | an honest list of the missing tariffs |
| Tariff cache | done | `pricing/cache.py:93-196`, `pricing/signals.py` | Redis 24 h + invalidation by signals; LocMem 30 s |
| Public list of tariffs | done | `pricing/views.py:375-419` | gives the whole broker grid anonymously (02-S3) |
| User calculation history | done | `users/views.py:63-72` | filter by owner is correct |
| Broker commission/services (service, certification, registration, paperwork) | missing | — | the tariff models contain no broker service items at all |
| **Request after the calculation** (name, phone, contact method, calculation parameters) | **missing** | — | no model, endpoint, form; a search of the project for `Lead/Request/contact_method` is empty |
| Instant notification to the broker (Telegram + admin) | missing | `telegram_bot/` | there are no mentions of a broker/requests in `telegram_bot`, `notifications` |
| Request statuses for the broker | missing | — | no request model; there is no broker role (`users/models.py:25-28`) |
| Demo banner / label of test tariffs | partial | `frontend/components/ui/DemoBanner.tsx:4-7` | controlled by the build flag `NEXT_PUBLIC_DEMO_MODE`, not by data; does not disappear automatically |
| `ActiveRatesSerializer` | broken (dead code) | `pricing/serializers.py:41-62` | the fields `min_price_usd`, `fee_fixed_usd`, `fee_pct` do not exist after migration 0004 |

## Check against BRIEF.md

**Matches:**
- The calculator «auction + delivery + customs» (Brief §1 item 1) — present, figures from the DB (`pricing/views.py:160-251`).
- Tariffs are data, edited in the admin (Brief §2) — all 8 reference data models are registered (`pricing/admin.py:16-75`), with `valid_from/valid_to`.
- `is_estimate` is always returned (Brief §2 «test data is marked») — `pricing/views.py:341`.
- No tariff → a clear error 422, not invented figures (Brief §2 «honest status») — `pricing/views.py:273-277`.

**Contradicts:**
- Brief §2: «After the data is filled in, the labels disappear automatically». Now `is_estimate=True` is hard-coded (`pricing/views.py:335,341`, `pricing/calculator.py:140`), and the demo banner depends on the frontend build variable `NEXT_PUBLIC_DEMO_MODE` (enabled by default, `frontend/components/ui/DemoBanner.tsx:4`). The tariff models have no sign of «verified/demo», so the system cannot tell by itself that the owner has entered real rates.
- Brief §2 «external APIs through adapters with real + demo»: the NBU rate is a direct `urlopen` (`pricing/nbu.py:28-33`), there is no demo implementation and no integration status. The seeds put in a fixed rate 41.50 / 0.92 (`pricing/management/commands/seed_rates.py:82-89`), on the screen it looks like a real rate.
- CLAUDE.md «Business logic in calculator.py, not in views»: the selection of tariffs, the choice of the pension fee bracket, the currency fallback (~100 lines) are in the view (`pricing/views.py:160-251`).

**Missing:**
- **The main business scenario (Brief §1):** there is no request after the calculation at all: no model, no API, no form on `/calculator` (`frontend/components/calculator/CalcBreakdown.tsx:51-53` ends with the calculation number and a warning). The broker receives nothing either in Telegram or in the admin, there are no statuses.
- The broker role (Brief §3) is missing (`users/models.py:25-28`: buyer/dealer/admin), so there is no broker cabinet with statuses either.
- The broker's tariffs (commission, services) as items of the calculation are missing (Brief §2 «broker tariffs»).
- Delivery within Ukraine to a city/region is not implemented: there is only «EU port → UA» as one sum.
- `docs/LAUNCH_CHECKLIST.md` is missing; the subsistence minimum, grids and logistics are not described as items for the owner.

## Security and personal data

| ID | Level | Problem | File:line | How to fix (1 line) |
|---|---|---|---|---|
| 02-S1 | important | On any exception the client gets a 500 with the text `str(exc)`, which are internal details (ORM, field names) | `pricing/views.py:279-280` | log the exception, give the client a general message |
| 02-S2 | important | An anonymous `POST /calculate/` writes a `Calculation` row on each call; only the general anon throttle 60/hour per IP applies, without the scope `expensive`, without cleanup of anonymous calculations | `pricing/views.py:144,328-336`, `core/settings.py:214,229-235` | a separate throttle scope for the calculator and periodic cleanup of anonymous `Calculation` |
| 02-S3 | desirable | `GET /rates/` anonymously gives the whole broker tariff grid (buyer fee, logistics). Whether it is a commercial secret is decided by the owner | `pricing/views.py:375-419` | a question to the owner; if needed IsAdminUser or a flag in the settings |
| 02-S4 | desirable | In the admin `Calculation` the fields `total_usd`, `total_uah`, `user`, `is_estimate` are editable: a «frozen» snapshot can be substituted | `pricing/admin.py:70-75` | all fields readonly, `has_add/change_permission=False` |
| 02-S5 | desirable | `Listing.calculation` on creation accepts any pk of `Calculation`, including someone else's (the adjacent module `listings`) | `listings/serializers.py:34-41` | validate `calculation.user == request.user` |
| 02-S6 | important | When a request appears, there will be nobody to see it by role: there is no broker role, requests/calculations are available only to the superuser in the admin | `users/models.py:25-28` | the broker role and rights for requests (package users/requests) |

Access to `Calculation`: someone else's calculations are not visible through the API. The only read endpoint (`users/views.py:63-68`) filters by `request.user` and requires authorization. There are no tests for 401 and isolation for `/me/calculations/` (see «Tests»). There is no personal data in the calculator inputs.

## Readiness for configuration

| ID | What is hard-coded / stub / placeholder / demo | File:line | Where to move it |
|---|---|---|---|
| 02-C1 | The warning text with the date «актуальні на янв–чер 2026» (current as of Jan–Jun 2026) | `pricing/views.py:344-348` | a model of calculator settings in the admin |
| 02-C2 | `is_estimate=True` as a constant, there is no sign «tariff verified» | `pricing/views.py:335,341`, `pricing/calculator.py:140` | a field `is_verified`/`source` on the tariff models; compute `is_estimate` from the applied tariffs |
| 02-C3 | Demo banner through a frontend build variable, enabled by default | `frontend/components/ui/DemoBanner.tsx:4` | a flag `is_demo` in the API response (from 02-C2) |
| 02-C4 | EU ports only `klaipeda/gdansk` in the choices of the model and serializer: a new port cannot be added from the admin | `pricing/models.py:112-114,129-131`, `pricing/serializers.py:27` | a reference of ports in the admin, validation against the DB |
| 02-C5 | US ports, auction locations and fuel types are hard-coded in the UI (no PHEV, no battery field) | `frontend/app/calculator/page.tsx:71-74,94-96,111-112` | serve the lists from the API (`/rates/` or a separate reference) |
| 02-C6 | The formula of the age coefficient (min 1, max 15, «−1 for some brokers») | `pricing/calculator.py:148-155` | parameters in `CustomsExciseRate` or in the customs settings |
| 02-C7 | The subsistence minimum `LIVING_WAGE_UAH = 3028` and thresholds 165×/290× in the code of the seed | `pricing/management/commands/seed_rates.py:31,134-140` | a model of the parameter (subsistence minimum by dates) in the admin |
| 02-C8 | Demo rate 41.50 / 0.92 in the seed without a «demo» mark | `pricing/management/commands/seed_rates.py:82-89` | a demo adapter of the NBU with an explicit flag, `NBU_MODE` in `.env` |
| 02-C9 | Logistics and freight are placeholders in the seed | `pricing/management/commands/seed_rates.py:46-78` | the admin + an item of LAUNCH_CHECKLIST |
| 02-C10 | Baseline grids of Copart/IAAI, date `2026-01-01` | `pricing/management/commands/seed_auction_fees.py:15,53-171` | the admin + LAUNCH_CHECKLIST |
| 02-C11 | Defaults `payment_type='secured'`, `title_type='salvage'`, `member_type='broker'` in the serializer; `AUCTION_DEFAULT_MEMBER_TYPE` from settings is in fact not used | `pricing/serializers.py:22-24`, `pricing/views.py:32,155` | one source of defaults (settings/admin) |
| 02-C12 | NBU URL in the code | `pricing/nbu.py:29-32` | `.env` (`NBU_API_URL`) inside the adapter |
| 02-C13 | The label «Пошлина 10%» (Import duty 10%) in the UI (for EV the duty is 0%) | `frontend/components/calculator/CalcBreakdown.tsx:35` | take the rate from `rates_snapshot` |
| 02-C14 | The excise rates of HEV/PHEV are marked «уточнить у брокера» (check with the broker): HEV without division by volume | `pricing/management/commands/seed_rates.py:110-111` | the admin + a question to the owner (not checked legally) |

## Code quality

| ID | Level | Problem | File:line |
|---|---|---|---|
| 02-Q1 | critical | There is no request after the calculation, no broker notification and no request statuses: the main business scenario of the brief is not implemented | — (missing; `frontend/components/calculator/CalcBreakdown.tsx:51-53`) |
| 02-Q2 | important | The pension fee bracket is chosen by `auction price × rate`, but the rate is applied to the full cost `pre_pension_uah`: at the bracket boundaries the wrong rate is chosen | `pricing/views.py:239-251`, `pricing/calculator.py:213-214` |
| 02-Q3 | important | For EV/PHEV the excise = `ev_rate × battery_kwh`, `battery_capacity_kwh` defaults to 0 and is not required; there is no field in the UI → the excise on an electric car is always 0 | `pricing/serializers.py:19`, `pricing/calculator.py:189-190`, `frontend/app/calculator/page.tsx:71-74` |
| 02-Q4 | important | When tariff periods overlap, a random or the oldest record wins: US land is sorted by `valid_from` ascending, ocean/eu_to_ua/fixed fees are not sorted. There is no validation of period overlap nor of `valid_to >= valid_from` | `pricing/views.py:180-200,76-87`, `pricing/models.py:6-11` |
| 02-Q5 | important | The rate fallback «nearest previous» in fact takes the newest rate, including one later than `calculation_date` | `pricing/views.py:202-224` |
| 02-Q6 | important | The business logic of selecting tariffs is in the view, not in the service (violation of CLAUDE.md §1) | `pricing/views.py:160-251` |
| 02-Q7 | important | Customs value = auction + US land + freight to the EU port, without delivery to the UA border. Not checked legally, a question to the owner/broker is needed | `pricing/calculator.py:182-183` |
| 02-Q8 | desirable | `ActiveRatesSerializer` — dead and broken code (non-existent fields) | `pricing/serializers.py:41-62` |
| 02-Q9 | desirable | `inputs_dict`: `hasattr(v, '__str__')` is always True; `calculation_date=None` is saved as the string `'None'` | `pricing/views.py:326` |
| 02-Q10 | desirable | The actual date of the applied rate is not written into the snapshot (only `rates_date = calc_date` and the id in meta) | `pricing/views.py:300,309`, `pricing/calculator.py:289-309` |
| 02-Q11 | desirable | `ExchangeRate` grows daily (3 rows/day), is cached as a whole and sorted on each request | `pricing/cache.py:161-163`, `pricing/views.py:203-224` |
| 02-Q12 | desirable | `QuerySet.update()` and `bulk_create` do not send signals → the Redis cache (TTL 24 h) is not invalidated on mass edits outside the admin | `pricing/cache.py:105`, `pricing/signals.py` |
| 02-Q13 | desirable | NBU: an empty response is silently skipped, JSON errors are not retried; with an outdated rate in the response there is no warning about its age | `pricing/nbu.py:35-36`, `pricing/tasks.py:9-11`, `pricing/views.py:343` |
| 02-Q14 | desirable | `calculation_date` is not limited: one can calculate for any date in the past/future | `pricing/serializers.py:30` |
| 02-Q15 | desirable | `float` in the `__str__` of the model (display only) | `pricing/models.py:59` |

Compliance with CLAUDE.md (brief):
- A pure calculator without DB: **yes**, `calculator.py` imports only `dataclasses` and `decimal` (`pricing/calculator.py:11-12`). `build_rate_snapshot_from_db` takes ready objects and makes no queries.
- Decimal: **yes**, everywhere `_d()` through `str` (`pricing/calculator.py:18-19`), test `TestCalculateLandedCostDecimalPrecision`.
- Currency of an amount: **by the naming convention** (suffixes `_usd/_uah/_eur`, `pricing/models.py:220-221`); there is no separate `currency` field, which is acceptable for the current scheme.
- Rate snapshot: **yes**, `usd_to_uah/usd_to_eur` in `rates_snapshot` (`pricing/calculator.py:297-298`).
- Tariffs as data with `valid_from/valid_to`: **yes**, but without validation of overlaps (02-Q4).
- JSON snapshot in `Calculation`: **yes** (`pricing/views.py:328-336`).
- `is_estimate`: **yes**, but as a constant (02-C2).
- Hard-coded rates in views/calculator: **there are no rates**. In the code there remain the age coefficient formula (02-C6) and the warning text (02-C1).

## Tests

**Covered:**
- `pricing/tests.py` — 64 tests: the age coefficient (6), excise petrol/diesel/EV/PHEV, duty, VAT, totals, Decimal precision, zero price, auction fees (flat/%/boundaries/IAAI), the tier boundary of IAAI with the DB, serializer defaults, the E2E calculation with the DB (Copart broker $5000), cache invalidation (4), Celery task of the NBU (2).
- `tests/test_e2e.py:145-256` — 9 tests of the API `POST /calculate/` on seed tariffs (201, fields, sums, `is_estimate`, saving `Calculation`, 400).
- Playwright: `frontend/e2e/catalog.spec.ts:24-54` (demo banner on `/calculator`), `negative.spec.ts:86`, `test-1.spec.ts:28`.

**Not covered:**
- Response 422 when there are no tariffs; response 500 (and the absence of a leak of the exception text).
- Selection of a tariff by `valid_from/valid_to` (an expired/future tariff, overlap of periods).
- Fallback of the rate by date and the choice of the pension fee bracket at the boundaries.
- `GET /rates/`.
- `/me/calculations/`: 401 for anonymous and isolation (user A does not see the calculations of B).
- Throttle of the calculator.
- EV through the API without `battery_capacity_kwh`.

**Needed scenarios:**
- Django: 422 with the list `missing`; a tariff with `valid_to` in the past is not applied; with two active records the newest is applied; the rate is taken ≤ `calculation_date`; the pension bracket at the threshold 165×; `/me/calculations/` 401/isolation; after a request appears — creation of a request (phone validation, consent), Telegram notification to the broker (mock), access to the requests by roles 401/403, a status change by the broker.
- Playwright: calculation → request form → successful sending; phone validation error; EV with battery capacity; the demo banner is hidden when all tariffs are marked as verified; 422 shows a clear message «tariffs are not configured».

## Summary (≤15 lines)

Readiness of the package is about 55%. The core of the calculator is ready about 85%: a pure function, Decimal, tariffs in the admin with periods, JSON snapshot, `is_estimate`, cache with invalidation. The main scenario of the brief is missing.
- **02-Q1 (critical):** there is no request after the calculation (name/phone/contact method/parameters), no instant notification of the broker in Telegram and the admin, no request statuses. There is no broker role either (02-S6).
- Important calculation errors: the pension bracket is chosen by the auction price (02-Q2); the EV excise is always 0 from the UI (02-Q3); when periods overlap the old or random tariff wins (02-Q4); the rate fallback takes the newest rate, not the previous one (02-Q5).
- Security: `str(exc)` in the 500 response (02-S1); the anonymous calculator writes to the DB without a separate throttle (02-S2).
- Brief §2: the «demo» labels do not disappear automatically (the constant `is_estimate`, the banner build flag, 02-C2/C3); the NBU rate has no demo adapter (02-C8).
- The business logic of selecting tariffs is in the view, not in the service (02-Q6).
- There is no delivery within Ukraine to a city, and the broker's commissions and services are not in the calculation.
- Someone else's `Calculation` objects are not visible through the API, but there are no 401 and isolation tests.
