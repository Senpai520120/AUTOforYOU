# AUTOforYOU review brainstorm (2026-12-21)

Six independent read-only reviewers, each with its own angle:

- **Frontend:** UX and a11y, architecture and performance, e2e (Playwright).
- **Backend:** architecture and OOP, ORM and scale, quality of tests.

The code was not changed, tests and EXPLAIN were not run. Key facts were checked selectively: in `e2e/` 0 classes, `workers: 1`, `PASSWORD_HASHERS` is not set for tests, there is no `pg_trgm`, `price_usd` exists and is indexed.

> **Correction after the check against the code.** These are the raw conclusions of the reviewers. Part of the recommendations was rejected, part is already recorded in 9.11, 10.27, 10.31 and 10.33. What to do and what not to do — in [`2026-12-brainstorm-plan.md`](2026-12-brainstorm-plan.md); in case of a discrepancy the plan is right.

Effort: **S** — up to an hour, **M** — up to a day, **L** — several days. The frontend paths are given from `frontend/`.

---

## Group 1. Frontend (`frontend/`)

### Top-10

| # | Finding | Where | Why it matters | How to fix | Effort |
|---|---|---|---|---|---|
| 1 | There is no Page Object in e2e: 0 classes, locators right in the tests | `e2e/` (90 files) | The main remark of the interview (criteria 1, 2, 4). A layout change = editing dozens of specs | `e2e/pages/` with `BasePage` (`goto`, `expectLoaded`, `header`) plus 5–6 pages (Login, Register, Calculator, Catalog, ListingForm, Lead) and the components Header, Modal, RegisterForm. Do not do it for the whole set | M→L |
| 2 | Registration and cookie consent are copied across the specs: `input[type="password"]).nth(1)` occurs 13 times | `e2e/register.spec.ts:29`, `e2e/negative.spec.ts:40` and others | Copy-paste and a fragile index instead of the field's label | `getByLabel('Підтвердіть пароль')` inside `RegisterForm`. Cookie consent — a fixture with `{ auto: true }` | M |
| 3 | The sitemap check downloads all API pages and iterates over the id range | `e2e/seo.spec.ts:176-215` | At 100K+ records it is thousands of requests and a huge `Set` (criterion 3) | Check a sample: the last N and one pending record from the seed | M |
| 4 | "My ads" shows only the first page, `next` is ignored | `api/local.ts:85`, `app/me/local-listings/page.tsx:82` | A seller with more ads than `PAGE_SIZE` silently does not see part of their own | Parameter `page` and the common hook from item 6 | S |
| 5 | The calculator result does not get focus and is not announced to the screen reader | `app/calculator/page.tsx:281` | On mobile the result stays below the screen, the screen reader is silent | `ref` + `tabIndex={-1}` + `focus()`/`scrollIntoView`, `aria-busy` during the calculation | S |
| 6 | The "list + load more" logic is duplicated in three pages | `app/me/favorites/page.tsx:26-50`, `saved-searches/page.tsx:46-56`, `messages/page.tsx:64-82` | Three copies of the same code, the edits diverge | A hook `usePaginatedList<T>(fetchPage)` in `lib/` | M |
| 7 | Magic timeouts, `waitForTimeout` and `networkidle` in e2e | `e2e/landing.spec.ts` (`toPass({timeout: 90_000, intervals:[5_000]})` about 10 times); `a11y.spec.ts:282`, `lead.spec.ts:434`, `ssr.spec.ts:104`; `networkidle` 8 times | Criteria 1 and 6: slow and flaky tests, numbers without meaning | `e2e/helpers/timeouts.ts` (`SEED_WARMUP_MS`…), a wrapper `eventually()`, wait for a sign of readiness, not for network silence | S |
| 8 | `expect(await x.textContent())` instead of web-first assertions | `e2e/landing.spec.ts:51,55`, `seo.spec.ts:81,541`, `texts.spec.ts` (5 places) | No auto-retry, the text is not normalized (criteria 6–7) | `await expect(loc).toHaveText(/…/)` / `not.toHaveText` | S |
| 9 | Extra and sequential SSR requests | `app/me/page.tsx:10-16` (the profile is requested and thrown away), `app/ua/page.tsx:74-75`, `app/listings/[id]/page.tsx:64-65` | Extra round trips increase TTFB on every page | Remove the extra call, run independent requests through `Promise.all` | S |
| 10 | The photo management buttons are visible only on hover, labels via `title` | `components/local/PhotoUploadBlock.tsx:133,147` | A keyboard user reaches invisible buttons, deletion without confirmation | `sm:group-focus-within:opacity-100`, `aria-label`, `ConfirmDialog` | S |

### Quick improvements (S)
- Skip-link «Перейти до змісту» and `id="main"` — `app/layout.tsx:56`.
- Chat: `role="log" aria-live="polite"`, `scrollIntoView` taking `prefers-reduced-motion` into account — `app/me/messages/page.tsx:154,309`.
- The button for submitting an ad is blocked without explaining the reason — `components/local/LocalListingForm.tsx:643`.
- `reportError` instead of empty `catch` — `components/content/CalculatorFaq.tsx:18`, `components/layout/Header.tsx:29`, `components/local/LocalListingFilters.tsx:90,101`.
- `HeartButton`: `aria-pressed`, a 44 px touch zone — `components/favorites/HeartButton.tsx:67,70`.
- `MobileNav`: return focus to the burger on Esc — `components/layout/MobileNav.tsx:52`.
- Timers without cleanup — `components/local/SaveSearchButton.tsx:59`, `CityAutocomplete.tsx:156`.
- Common `PLACEHOLDER_IMAGE` and `formatPrice` instead of copies and `toLocaleString('uk-UA')` (more than 10 places) — `lib/format.ts`.
- Named constants instead of numbers (`86400000`, `15000`, `10000`) and clear names instead of `l/c/v`.
- One helper for parsing money instead of three in e2e; `[\u00a0\u202f ]` instead of invisible spaces inside the regex — `e2e/calculator-config.spec.ts:277`.

### Large refactorings (M/L)
- Calculator: load the reference data on the server, now a chain HTML→JS→fetch — `app/calculator/page.tsx:297-307` (M).
- Split pages of 350–460 lines (`me/local-listings`, `me/messages`, `calculator`) into components, wrap list rows in `memo` (M).
- `LocalListingDetail` is entirely client-side for the sake of the gallery: make a server frame and client "islands" (M).
- Check access to `/me/*` on the server (`proxy.ts`/layout), not through a redirect in `useEffect` (M).
- `error.tsx` for the segments `app/me/` and `app/ua/`, `useTransition` for the filters (M). Do not add `loading.tsx` for `/ua`: removed on purpose (10.2).
- A request layer with a cache (TanStack Query or SWR) for the cabinet (L).
- Generate TS types from `openapi.yaml`, check critical responses at runtime (zod) (L).
- e2e: `test.step` in long scenarios, `expect.soft` in loops, a parallel read-only project instead of `workers: 1` (M).

---

## Group 2. Backend (Django / DRF, without `cars/`)

### Top-10

| # | Finding | Where | Why it matters | How to fix | Effort |
|---|---|---|---|---|---|
| 1 | The cost calculation is duplicated in two places | `pricing/views.py:152-260` (`_calculate`), `landings/services.py:105-160` | Money: the sums on a landing and in the calculator can diverge | `pricing/services.py: run_calculation(params, calc_date)`, both places call it | M |
| 2 | The catalog sorting TOP → bump → date is not covered by an index | `local_listings/filters.py:162-180`, indexes — `models.py:328-337` | The hottest endpoint. At 1M rows — sorting all ACTIVE on every request | Stored `is_top`/`rank_at` and a composite index, or TOP as a separate small query | M |
| 3 | `icontains` on make/model/description without trigram | `local_listings/filters.py:111-131` | `LIKE '%x%'` is a seq scan; at 1M rows the search takes seconds | `TrigramExtension` + `GinIndex(opclasses=['gin_trgm_ops'])`; for description — FTS or remove it from the search | M |
| 4 | The filter and sorting by price go through the computed `price_uah`, although the indexed `price_usd` already exists | `local_listings/filters.py:91-151`, `models.py:246` | The price index is not used: a full scan and sorting | Convert the bounds to USD once and filter by `price_usd` | M |
| 5 | The creation of a payment is assembled in a view, a duplicate next to it | `local_listings/views.py:778-860`, `payments/views.py:81-110` | Money in two places; a new service = editing two views | `payments.services.start_checkout(...)` (security-reviewer review is mandatory) | M |
| 6 | The effects of payment are chains of `if purpose == …` | `payments/services.py:88,99,173,236` | A new paid service requires edits in 4–5 places (OCP violation) | A registry `PaymentEffect` with `apply`/`revert` by purpose | L |
| 7 | `anonymize_user` manually walks through 10 apps | `users/services.py:294-400` | A new app with personal data is easy to forget; this is a legal risk | A registry `register_anonymizer` in `AppConfig.ready()` and a test "each model with an FK to user has a handler" | M |
| 8 | The state machine of an ad lives in `serializer.update` (~120 lines) | `local_listings/serializers.py:487-600` | The serializer is responsible for both the format and the business rules; the rules are duplicated in services | `local_listings/services.apply_owner_update(...)`, the transition table — one constant | L |
| 9 | No fast `PASSWORD_HASHERS` is set for tests | `core/settings.py` (block `if _TESTING:`), `tests/factories.py:30` | `make_*` is called 939 times, and each call is PBKDF2: the cheapest way to speed up CI and mutations | `PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']` in `if _TESTING:` | S |
| 10 | `check_saved_searches` — O(searches × ads) in one task, the `Coalesce` predicate is not indexed | `saved_searches/tasks.py:32-111` | At 10–50K subscriptions the task will not fit in 900 s, and notifications will be lost | The predicate via `Q(...) \| Q(...)` with an index, fan-out `.delay(ss_id)`, early exit | M–L |

### Quick improvements (S)
- Indexes: `Notification(user, -created_at)` and remove the single `is_read`/`type`; `Message(conversation, -created_at)` + a partial index on unread; `Deal(seller, status)`.
- `LocalListingAdmin`: `show_full_result_count = False`, `list_select_related`, prefix `search_fields`.
- `search_fields=['=vin', '^make', '^model']` in `listings/views.py:59,105` and `vehicles/views.py:38`.
- `.iterator(chunk_size=500)` + `.only(...)` and a batch `update` in `local_listings/tasks.py:36-110`.
- The anti-spam mode is copied into 3 places with the default `'soft'` (`local_listings/serializers.py:405,580`, `messaging/services.py:189`) — make one `antispam.check_text`, keep the default only in settings.
- A mixin of localized throttling (`core/throttles.py`) instead of copies in `local_listings/views.py:188,652,691`, `reports/views.py:20`.
- `calculate_landed_cost` mutates the input `rates` (`pricing/calculator.py` ~296-300) — return a new snapshot.
- Roles `CustomUser.Role.*` instead of strings `'dealer'`/`'buyer'` in `users/services.py`.
- Tests: replace `assertIn(..., (401, 403))` with one code (`tests/test_authz_matrix.py:741`); replace `assertTrue(results)` + `.get('results', [])` with `assertEqual(len(...), 1)` (`local_listings/tests.py:117`); move 13 calls of `create_user(password='pass')` in `telegram_bot/tests.py` to `make_user`.
- Throttling limits in tests should be taken from settings, not `range(21)` (`leads/tests_api.py:452`).

### Large refactorings (M/L)
- The service layer of `local_listings` — the thickest app (views 890, serializers 655 lines): photo upload (`views.py:492-556`), the public profile of the seller, status transitions (L).
- Notification channels: an interface `Channel` (InApp/Telegram/Email). `_notify_owner` (`local_listings/services.py:394-431`) bypasses `notify()` and keeps the texts in the code (M).
- The login view as an orchestrator of policies (`users/views.py:97-157`): move into `attempt_login() -> LoginOutcome` (M, security-review).
- Catalog pagination: cache `COUNT(*)` and limit the deep OFFSET, or switch to `CursorPagination` (M).
- In the catalog list remove the seller's subqueries, keep only `deals_count`; denormalize the counters (`local_listings/views.py:84-126`) (M).
- `record_metric` — a hot line: `INSERT … ON CONFLICT DO UPDATE` or Redis `INCR` (M).
- Tests: `setUp` → `setUpTestData` (250 against 36), a common helper `assert_flat_queries` for N+1 on ~8 lists (now `assertNumQueries` occurs 13 times), move the local `_make_listing/_make_region` into `tests/factories.py` (M).
- `time.sleep(1)` in the racing test → `threading.Barrier`/`pg_locks` (`local_listings/tests_photo_races.py:125`) (M).

### What is already good
N+1 in the main lists is closed: the catalog, dialogs, favorites, leads, payments; there is a sample guard test `local_listings/tests.py:1405-1436`. The rates are not hardcoded, there is no `float` in money. The payment provider and integrations are done as adapters and a registry. The testing rules are almost everywhere observed: 0 local `_make_user`, 0 `if results:`, there is a rights matrix `tests/test_authz_matrix.py` and a network safeguard.

---

## Interview criteria → this repository

| # | Criterion | What we found in AUTOforYOU | What to do |
|---|---|---|---|
| 1 | OOP: separation of classes and methods, without magic numbers and one-letter names | **e2e:** 0 classes, 87 inline functions in the specs (`money`, `digits`, `register`…); `timeout: 90_000` about 10 times, `44`, `3500`; names `n/d/m/y/x/u`. **Backend:** business logic in the view and the serializer (payment, status transitions, photo upload, login); `timedelta(hours=1)`, limits in the code; `r`/`c` in tests. **FE:** `86400000`, `15000`, `l/c/v` | `helpers/timeouts.ts`, `helpers/format.ts`; services `start_checkout`, `run_calculation`, `apply_owner_update`; `<app>/constants.py` |
| 2 | Think globally: reuse (an element of one page on another page), but with balance | Header, Modal and RegisterForm are copied across the e2e specs; cookie consent — in dozens of `beforeEach`. Backend: the calculation in two places, `if purpose` instead of a registry, `anonymize_user` knows 10 apps. FE: three copies of load-more | Components Header/Modal/RegisterForm for e2e and the `auto` fixture. **Balance:** do not make a POM for all 90 files — 5–6 pages and 3–4 components are enough. Registries `PaymentEffect`/anonymizer |
| 3 | Efficiency at 100K / 1M records; rewrite redundant checks | e2e: `seo.spec.ts:176-215` downloads the whole API; 101 `.first()` on lists rely on the order of the seed. Backend: catalog sorting and search without indexes, `price_uah` instead of `price_usd`, `check_saved_searches`, `COUNT(*)` + OFFSET, Celery without `.iterator()` | Check a sample, not the whole set; take a specific `[E2E]` object by id. Indexes, trigram and chunking — see the backend top items 2–4 and 10 |
| 4 | Page Object: inheritance, where the locators are declared, which methods are used to find | There is no POM. Locators are inline in the tests. At the same time the search methods are good: `getByRole` 700, `getByLabel` 268, `getByTestId` 292, almost no XPath. Weak spots: `.nth(1)` for the password, `.text-2xl`, `locator('..')`, the table column index | `BasePage` → heirs; locators as `readonly` fields in the constructor; priority `getByRole` > `getByLabel` > `getByTestId` > CSS |
| 5 | Organization of tests by the Playwright documentation | A strong side: projects + setup project, `storageState` by roles, `grep` by `@smoke`/`@mobile`, `forbidOnly`, protection from production. Weak: 0 `test.step`, tags as a string in the name instead of `{ tag }`, a mix of languages in the names, almost no teardown, `workers: 1`, 158 skip/fixme | `test.step` in long scenarios, `{ tag: '@smoke' }`, one naming convention, a report on skipped in CI, a parallel read-only project |
| 6 | Correct assertions and fixtures of Playwright | Mostly web-first (`toHaveCount` 231, `expect.poll` 23). But: `expect(await textContent())` (about 12 places), `toBeTruthy` 17 times, `waitForTimeout` 3 times outside the helper, `networkidle` 8 times, 0 `expect.soft`, the `asRole` fixture is almost dead, no fixtures `buyerPage`/`sellerPage` | `toHaveText`/`toContainText`, `expect.soft` in loops, fixtures by roles and the `auto` consent fixture |
| 7 | Comparison of values: strings in the test and in the app (spaces, case, locale, currency) | Plus: knowledge of uk-UA (NBSP/NNBSP in `calculator-config.spec.ts:277`, `Intl.DateTimeFormat` in calc-audit). Minuses: invisible characters right in the source of the regex; `digits()` breaks on kopecks; `toContainText('$300')` will break on `$1 000`; the date is assembled by hand `${d}.${m}.${y}`; `toHaveText` normalizes spaces, while `innerText()` does not, and both approaches occur in the set | One `helpers/format.ts` on `Intl.NumberFormat('uk-UA', …)`, as in the app; explicit `\u00a0`; regex with `/i` for case. It is important to understand where Playwright normalizes the text and where it does not |
| 8 | Codegen is allowed, but its locators must be reviewed | `test-1.spec.ts` is already cleaned (the name is kept by the owner's decision). Remnants in the codegen style: `.nth(0..3)` by steps with exact copies of the text, `.nth(1)` of the column «РАЗОМ», `.text-2xl`, `'Пригон авто з США'` 14 times | `toHaveText([...])` with an array, `data-testid="total"` or the method `CalcBreakdown.rowValue(label)`, interface texts — into constants |

---

## What to understand here
- **«Thin view — thick service» and «a registry instead of if/elif»** close most of the backend remarks about OOP and extensibility.
- **Scale is determined by the query plan and the indexes, not by N+1.** N+1 is already caught by tests in the project; the next step is to look whether `ORDER BY`/`WHERE` can use an index (`EXPLAIN`).
- **Page Object is about where the locators live.** The project's locators are already good (`getByRole`); what is missing is the structure around them.
