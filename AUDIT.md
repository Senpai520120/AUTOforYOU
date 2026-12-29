# AUDIT.md — repository audit of AUTOforYOU

**Date:** 2026-09-03  •  **Branch:** `main` @ `a47169c`  •  **Working tree:** clean, the code was not changed
**Check environment:** Python 3.12.10 (`.venv`), Node v24.14.1 / npm 11.11.0, Docker 29.5.3 / Compose v5.1.4

All statements below are the result of real command runs. Where a check was not done, this is stated explicitly.

---

## ⚠ Status

**This is a snapshot of the state on 2026-09-03, before the work started.** The document is deliberately not rewritten: it records where we started, and shows what has been done.

### Closed

| Finding | Where |
|---|---|
| B-01 `DEBUG=true` in Docker, CORS open to everyone | PR #17 |
| B-02 Privilege escalation via `role` | PR #17 |
| B-03 Hidden ads readable by an anonymous user | PR #25 |
| B-04 LiqPay: input validation (amount from the client — in #24) | PR #25 |
| B-05 Invalidation of the tariff cache between processes | PR #33 |
| B-06 README left the calculator non-working | PR #34 |
| B-07 Tests were hitting the live Telegram | PR #33 |
| B-08 `seed_rates` failed when Redis was unavailable | PR #33 |
| B-09 N+1 on the catalogue: 23 queries became 3 | PR #32 |
| B-10 Celery in eager mode in Docker | PR #17 |
| B-11 CI did not run the tests, `\|\| true` | PR #21 |
| B-12 Telegram webhook without secret check | PR #33 |
| B-13 Public `shipments` with VIN | PR #25 |
| B-14 `VinReportView` without auth and throttle | PR #33 |
| False-green tests, `label` not linked to the field | PR #15 |
| Catalogues were not rendered on the server | PR #28 |
| Empty home page | PR #19 |
| Legal block: consent, refund, indexing | PR #12 |
| `openapi.yaml` described 13 paths out of 60 | PR #34 |
| README described 7 apps out of 16 | PR #34 |
| `Listing.status` accepted values outside `choices` | PR #30 |
| The dealer's consent was not recorded on the server | PR #31 |

### Still open

| Finding | Why |
|---|---|
| B-15 The legacy calculator `cars/` diverges from the real one by 25% | The owner decided not to touch it |
| The amount in the LiqPay checkout comes from the client | No server-side price list — needs a product decision, #24 |
| Company details | Need the owner's data, #10 |
| Copyright of Copart/IAAI photos | A question for the lawyer, #11 |

Of the 26 tracked findings, 22 are closed. Three of the four remaining ones depend on the owner's decisions, not on the code.

---

## 1. Brief summary

1. The project is **alive and fully working**: 365 tests are green, both Docker builds pass, the whole stack of 8 services starts and responds.
2. There are **no** build or launch blockers at all. `ruff check .`, `tsc --noEmit`, `npm run build` — clean.
3. **Security is on fire**: the backend in Docker starts with `DEBUG=True` → `Access-Control-Allow-Origin: <any>` + `Allow-Credentials: true` and debug tracebacks are exposed outside. Verified with a live curl.
4. **Privilege escalation is on fire**: any anonymous user registers with `role:"admin"` and gets the B2B board (200 instead of 403). The second vector is `PATCH /auth/profile/ {"role":"admin"}`. Both were reproduced.
5. **Moderation is on fire**: an ad in status `hidden` (banned by the admin after a report) is served to an anonymous user by a direct link with HTTP 200.
6. Production data exists **only** in `local_listings` (2 rows). `cars`, `vehicles`, `listings`, `shipments`, `deals`, `favorites`, `payments` — 0 rows in the production dump. The live product is the C2C catalogue of Ukraine, not the import from the USA.
7. `cars` is a dead draft: 0 external imports, 0 tests, 0 rows in the DB, hard-coded rates, but the endpoints are publicly reachable and return figures that diverge from the real calculator by 25%.
8. CI **does not run the tests at all**, and `manage.py check` in it is ended with `|| true` — the pipeline is green by construction.
9. The tests make **real network calls to the Telegram Bot API with the live token** — this is 80% of the test run time (22.5 s → 4.5 s with an empty token).
10. `openapi.yaml` describes 13 paths out of 60 and version 1.0.0 instead of 2.0.0; the «Структура проєкту» (project structure) block in the README lists 7 apps out of 16.

---

## 2. Blockers

**There are no launch and build blockers.** Below is the actual output of all checks.

| Check | Result |
|---|---|
| `python manage.py check --deploy` | 39 issues, all of W level (`.env` contains `DEBUG=true`, so SECURE_* are not enabled). No errors. |
| `python manage.py makemigrations --check --dry-run` | `No changes detected`, exit 0. No uncommitted model changes. |
| `python manage.py migrate` on a clean DB | Passes from scratch, 90 migrations, no errors. |
| `python manage.py seed_rates` | Exists, runs, exit 0 (when the cache is available — see bug B-08). |
| `python manage.py test` | **Ran 365 tests in 265.073s — OK**. No failures. |
| coverage | **80%** (4374 stmts, 896 miss). |
| `ruff check .` | `All checks passed!` |
| `ruff format --check .` | 144 of 171 files would be reformatted (the formatter was never applied). |
| `npm ci` | OK, 364 packages. |
| `npm run lint` | 26 warnings, **0 errors**. |
| `npx tsc --noEmit` | 0 errors. |
| `npm run build` | Successful, 29 routes. |
| `docker compose config` | Valid, exit 0. |
| `docker compose build backend / frontend` | Both builds successful. |
| `docker compose up` (isolated project) | 8/8 services up, `backend` and `db` — healthy. |

Smoke tests through the stack's nginx (port 18080):

```
/                             -> 200      /api/docs/                    -> 200
/ua                           -> 200      /api/v1/local/listings/       -> 200
/listings                     -> 200      /api/v1/pricing/rates/        -> 200
/calculator                   -> 200      /admin/                       -> 302
/static/admin/css/base.css    -> 200
POST /api/v1/pricing/calculate/ -> 201, breakdown complete, total_usd=14134.00
```

Smoke tests of access rights (dev server, clean DB):

```
POST /api/v1/auth/register/  -> 201     GET /api/v1/b2b/board/ (anonymous) -> 401
POST /api/v1/auth/token/     -> 200     GET /api/v1/b2b/board/ (buyer)     -> 403
GET  /api/v1/auth/profile/   -> 200     GET /api/v1/favorites/ (anonymous) -> 401
```

**The only thing that breaks «a clean install by the README»** — see bug B-06: the README does not mention `seed_auction_fees`, and without it the calculator returns 422. In Docker this is already fixed in `docker/entrypoint.sh`.

---

## 3. Junk to delete

### 3.1 Files and directories in git

| Path | Why it is a candidate | Evidence | Deletion risk |
|---|---|---|---|
| `cars/` (11 files, 210 lines) | Dead draft, fully replaced by `vehicles` + `pricing` | 0 external imports (`grep -rn "from cars"` → empty); `cars/tests.py` — a 2-line stub; `cars_car`=0 and `cars_carimage`=0 rows both in the dev DB and in production; the frontend does not call `/api/calculate/` and `/api/list/`; the last meaningful commit is 2026-06-17 | **Medium** — the endpoints `/api/calculate/` and `/api/list/` are publicly alive (200), external consumers are unknown. Deletion is required together with a migration that drops the tables. |
| `Dockerfile` (root, 138 bytes) | An outdated duplicate of `Dockerfile.frontend` | `docker-compose.yml` builds only `Dockerfile.backend` and `Dockerfile.frontend`; the root one contains `CMD ["node","server.js"]`, but `output: 'standalone'` is **not set** in `next.config.ts` — the image is non-working | **Low** |
| `liqpay==1.0` in `requirements.txt` | The package is not imported anywhere | `grep` over all `.py`: 0 occurrences of `import liqpay`; the protocol is implemented by hand in `payments/liqpay_client.py:1-12` («Official SDK — Python 2 only») | **Low** |
| `cars/tests.py`, `shipments/tests.py`, `vehicles/tests.py` | Identical empty stubs `# Create your tests here.` (2 lines) | Match by content hash; 0 tests in each | **Low** (for `shipments`/`vehicles` — replace with real tests, do not delete the file) |
| `api/client.ts:58 apiPut` | An unused export | `ts-prune`: the only real finding among 60+ (the rest are Next.js conventions) | **Low** |

### 3.2 Not in git, but takes up disk space

| Path | Size | Why it is a candidate | Risk |
|---|---|---|---|
| `venv/` | 110 MB | An outdated duplicate. `venv/pyvenv.cfg` shows it was created **from** `.venv`; it has 79 packages versus 184 in `.venv`. The working one is `.venv` | Low |
| `pgdata/` | 51 MB | An orphaned local PG data directory. `grep pgdata` over `docker-compose.yml`, `deploy.sh`, `docker/`, `.github/` → 0 matches; Compose uses the named volume `postgres_data` | Low (check that the data was moved — PROGRESS.md records the move on 2026-07-23) |
| `.claude/worktrees/agent-a0e9aa80/` | ~2 MB | An abandoned git worktree at the old commit `4ef27f4`; a full copy of the repository, clutters `grep` | Low (`git worktree remove`) |
| `media/cars_photos/` | empty | An empty directory left by the dead `cars` app | Low |
| `dump.sql` | 352 KB | A production dump in UTF-16 in the root; already in `.gitignore` | Low (move to `backups/`) |

### 3.3 What is **not** junk (checked, false alarms removed)

- **There are no secrets in the git history.** `git log --all --diff-filter=A` by sensitive names finds only `.env.example` and `.env.docker.example`. A search by values gives only test passwords (`password='pass'`) and CI stubs (`autoforyou_ci`). `.env` was never committed.
- **There are no artifacts in git**: no `*.log`, no `db.sqlite3`, no `*.bak`, no `.DS_Store`, no screenshots, no dumps among the tracked files.
- **There are no unused npm dependencies.** `depcheck` flags 4 devDependencies, all false positives (`tailwindcss`/`@tailwindcss/postcss` are connected through `postcss.config.mjs`, `@types/*` are used by the compiler).
- **`reports`, `favorites`, `saved_searches`, `notifications`, `messaging`, `deals` are alive.** All have urls wired up, all are called by the frontend (`frontend/api/reports.ts`, `favorites.ts`, `saved-searches.ts`, `notifications.ts`, `messages.ts`, `deals.ts`) and are covered by tests.
- **There is no duplication of logic where it was suspected:**
  - `favorites` vs `saved_searches` — **not duplicates**. The first stores favourite ads, the second stores saved search filters with a daily alert. Different models, different cabinet pages.
  - `listings` vs `local_listings` vs `deals` — **not duplicates**. `listings` = import from the USA (Vehicle + Calculation), `local_listings` = C2C ads of Ukraine, `deals` = deals/reviews on top of `local_listings`. There are no overlaps in the models.
  - `cars` vs `vehicles` — **a duplicate, and `cars` is abandoned**. The signs are listed in table 3.1.
- **There is no dead code, variables or functions**: `ruff check --select F` — clean.
- **There is almost no commented-out code**: `ERA001` finds 4 places — `pricing/management/commands/seed_auction_fees.py:54,151`, `pricing/management/commands/seed_rates.py:100`, `tests/test_e2e.py:387`.
- **TODO/FIXME/HACK/XXX in the code — zero.** There are 4 deliberate markers `# ПРОВЕРИТЬ по действующему законодательству` (`pricing/calculator.py:212`, `pricing/models.py:197`, `pricing/management/commands/seed_rates.py:25,127`) — these are the project's documented policy ("check against current legislation"), not debt.
- **There are no empty packages and no folders without `__init__.py`.**

---

## 4. Bugs and errors

### B-01. The backend in Docker runs with `DEBUG=True` — CORS is open to everyone, HTTPS headers are off

**Symptom.** The `docker compose` backend that is up sends CORS headers to any origin with `Allow-Credentials: true` and prints Django tracebacks with the full URLconf.

**Reproduction.**
```bash
docker compose up -d
curl -i -X OPTIONS http://127.0.0.1/api/v1/local/listings/ \
     -H "Origin: https://evil.example.com" -H "Access-Control-Request-Method: GET"
```
Actual response:
```
HTTP/1.1 200 OK
access-control-allow-origin: https://evil.example.com
access-control-allow-credentials: true
access-control-allow-methods: DELETE, GET, OPTIONS, PATCH, POST, PUT
```
```bash
curl http://127.0.0.1/api/v1/nonexistent-xyz/   # → Django Debug page with "Using the URLconf", "Django tried these URL patterns"
docker compose exec backend python -c "from django.conf import settings; print(settings.DEBUG)"   # → True
```

**Cause.** `.env:8` contains `DEBUG=true`; `docker-compose.yml:38` loads it as `env_file: .env` without an override. Next, `core/settings.py:130` (`CORS_ALLOW_ALL_ORIGINS = DEBUG`) and `core/settings.py:390` (`if not DEBUG and not _TESTING:` — the whole block with `SECURE_SSL_REDIRECT`, `SECURE_HSTS_SECONDS`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`) do not take effect. The same `DEBUG=true` is hard-coded in the committed `.env.docker.example:22`. `deploy.sh:16-18` checks `SECRET_KEY`, `POSTGRES_PASSWORD` and `DATABASE_URL`, but **does not check `DEBUG`**.

The services `celery_worker` and `celery_beat` in `docker-compose.yml:87,109` explicitly force `DEBUG=false` — so the problem was already known, but `backend` was missed.

**Fix.** (1) Add a preflight `[[ "$DEBUG" == "false" ]] || exit 1` to `deploy.sh`. (2) In `.env.docker.example` change the default to `DEBUG=false` and describe the local dev mode separately. (3) Decouple `CORS_ALLOW_ALL_ORIGINS` and `DEBUG` — make it a separate variable `CORS_ALLOW_ALL_ORIGINS=false` by default.

---

### B-02. Privilege escalation: any user sets `role="admin"` for themselves

**Symptom.** An anonymous user registers with the `admin` role and gets access to the B2B board of wholesale lots.

**Reproduction** (dev server, clean DB):
```bash
curl -X POST /api/v1/auth/register/ -d '{"email":"e@t.com","password":"AuditPass123!","password2":"AuditPass123!","agreed_to_terms":true,"role":"admin"}'
# → 201 {"email":"e@t.com",...,"role":"admin"}
curl /api/v1/b2b/board/ -H "Authorization: Bearer <token>"   # → 200
# for an ordinary buyer the same request → 403
```
The second vector is changing the role after registration:
```bash
curl -X PATCH /api/v1/auth/profile/ -H "Authorization: Bearer <buyer token>" -d '{"role":"admin"}'
# → 200 {"role":"admin"}   → then /api/v1/b2b/board/ → 200
```

**Cause.**
- `users/serializers.py:15` — `RegisterSerializer.Meta.fields` includes `'role'` with no choices restriction and without `read_only`.
- `users/serializers.py:35-37` — `UserProfileSerializer` includes `'role'` in `fields`, but **not** in `read_only_fields` (there only `id, email, is_verified_dealer, created_at, telegram_id`); `users/views.py:52` — `ProfileView(generics.RetrieveUpdateAPIView)` allows PATCH.
- Consumers of the role: `listings/permissions.py:9-13`, `listings/views.py:62,75`, `messaging/views.py:27-29`, `messaging/services.py:98-100,158`.

At the same time `is_staff`/`is_superuser` stay `0` — there is no access to the Django admin. Verified with a DB query.

**An additional consequence.** `messaging/views.py:27-29` (`_can_access`) gives `role=='admin'` read access to any correspondence on an imported listing, and `messaging/services.py:156-161` sends copies of all such messages to every `role='admin'`. In production this is not yet exploitable: `listings_listing` = 0 rows, and there are no correspondences on imported listings. The vulnerability is latent, but real.

**Fix.** (1) Remove `role` from `RegisterSerializer.fields` (or set `choices=['buyer','dealer']`) — the registration form on the frontend already offers only these two (`frontend/app/register/page.tsx:61-62`). (2) Add `role` to `read_only_fields` of `UserProfileSerializer`. (3) Replace the checks `user.role == 'admin'` with `user.is_staff` — the role is by meaning a user attribute, not a privilege. (4) Write a test «buyer cannot become admin».

---

### B-03. Moderation bypass: hidden and rejected ads are readable by direct link

**Symptom.** An ad hidden by the admin after a report (`status='hidden'`), as well as `pending` and `rejected` ones, are served to an anonymous user in full with HTTP 200, although they are not in the catalogue.

**Reproduction.**
```bash
# create an ad → it goes to pending, the catalogue does not show it
curl /api/v1/local/listings/          # → {"count":0,...}
curl -o /dev/null -w "%{http_code}" /api/v1/local/listings/1/   # → 200, full body
# move it to hidden (as the admin action after a report does)
curl -o /dev/null -w "%{http_code}" /api/v1/local/listings/1/   # → 200, still visible
curl /api/v1/local/listings/1/contact/ -H "Authorization: ..."   # → 404 (this view filters correctly)
```

**Cause.** `local_listings/views.py:107-108` — `LocalListingDetailView.get_queryset()` returns `_base_queryset()` **without a status filter**, whereas the list (`local_listings/views.py:81-82`) filters `status=ACTIVE`, and `LocalListingContactView` (`local_listings/views.py:302-306`) — `status__in=[ACTIVE, PENDING]`. Three views for one entity use three different visibility rules.

Practical consequence: the admin action `reports/admin.py:10-17` (`hide_listing`) sets `status=HIDDEN`, and this **does not hide the ad** from anyone who has the URL. The same goes for `ban_reported_user` (`reports/admin.py:35-38`), which moves all ads of a banned user to `hidden`.

**Fix.** In `LocalListingDetailView.get_queryset()` filter `status=ACTIVE` for everyone except the owner and `is_staff`. A test for each of the statuses `pending/rejected/hidden/expired`.

---

### B-04. The LiqPay checkout accepts the amount and a foreign `listing_id` from the client

**Symptom.** An authorised user can create a payment for an arbitrary amount and attach it to **someone else's** listing; after payment the callback switches that listing to `in_stock`.

**Cause.** `payments/views.py:69-101` — `LiqPayCheckoutView.post` reads `order_id`, `amount`, `currency`, `description`, `listing_id`, `purpose` directly from `request.data` without a serializer, without validation and **without checking the owner** of `listing_id`. Next, `payments/views.py:181` calls `payment.unlock_listing()`, and `payments/models.py:76-79` changes the listing status to `in_stock` without any checks.

Compare with the correct implementation next to it: `local_listings/views.py:346-358` (`LocalListingPromoteView`) takes the amount from `PromotionTariff` in the DB and checks `listing.owner != request.user`.

**Current exploitability — low:** `listings_listing` = 0 rows in production, `LIQPAY_PUBLIC_KEY`/`LIQPAY_PRIVATE_KEY` are empty in `.env`, the frontend does not call this endpoint (the only payment path in the frontend is `frontend/api/local.ts:66` → `/local/listings/<id>/promote/`). But the code works and is reachable.

Incidentally: `amount` goes into a `DecimalField` without validation — a non-numeric value gives 500 instead of 400.

**Fix.** Introduce `LiqPayCheckoutSerializer`, determine `amount` on the server by `purpose` + price list, check ownership of `listing_id`, or (simpler) remove the public generic checkout and keep only the specialised `promote`.

---

### B-05. Invalidation of the tariff cache does not work between processes without Redis

**Symptom.** After a rate is changed (in the admin, by a `seed_*` command, from another process) the calculator returns old tariffs for up to 24 hours, or `422 Отсутствуют активные тарифы` (no active tariffs).

**Reproduction** (actually happened during the audit):
```bash
# the server is started without REDIS_URL, the first request cached an empty list of tiers
curl -X POST /api/v1/pricing/calculate/ -d '{...}'   # → 422 "AuctionFeeTier for copart / broker/secured/salvage / $10000.00"
python manage.py seed_auction_fees                    # a separate process, tiers written to the DB
curl -X POST /api/v1/pricing/calculate/ -d '{...}'   # → still 422
# restart the server
curl -X POST /api/v1/pricing/calculate/ -d '{...}'   # → 201, total_usd=14134.00
```
That the data in the DB is correct was confirmed separately: `_lookup_tier('copart', 10000, 'broker','secured','salvage', today)` in a fresh process returns `tier pk=17 title_type=any fee_percent=0.0600`.

**Cause.** `core/settings.py:145-157` — without `REDIS_URL` `LocMemCache` is used, which lives in the memory of a single process. `pricing/signals.py` calls `pricing/cache.py:74-75 invalidate()` only in the process where `post_save` happened. TTL — `pricing/cache.py:12` `_TTL = 60*60*24`.

**Consequence for production:** with `GUNICORN_WORKERS=3` and **unset** `REDIS_URL`, a rate change in the admin invalidates the cache of only one of the three workers — the other two keep calculating by the old rates for a day, without any sign of an error. With `REDIS_URL` set (the current configuration) the cache is shared and there is no problem.

**Fix.** Either make `REDIS_URL` mandatory when `DEBUG=false` (fail with `ImproperlyConfigured`), or for `LocMemCache` lower `_TTL` to tens of seconds.

---

### B-06. The README instruction leaves the calculator non-working

**Symptom.** A developer who follows the «Швидкий старт» (quick start) from the README word for word gets a 422 from the calculator.

**Reproduction.** `migrate` → `seed_rates` → `runserver` → `POST /api/v1/pricing/calculate/` →
```json
{"error":"Отсутствуют активные тарифы в БД","missing":["AuctionFeeTier for copart / broker/secured/salvage / $10000.00"]}
```

**Cause.** `README.md:33` lists only `python manage.py seed_rates`. The auction fee tiers are seeded by a **different** command — `pricing/management/commands/seed_auction_fees.py`, and the region directories by `local_listings/management/commands/seed_regions.py`. In Docker this is already fixed (`docker/entrypoint.sh:7-9` calls all three), but the manual path remains broken.

**Fix.** Add `seed_regions` and `seed_auction_fees` to the README; better — make one command `seed_all`, which both the README and the entrypoint call.

---

### B-07. The tests hit the live Telegram Bot API

**Symptom.** A test run makes authenticated HTTP requests to `api.telegram.org` with the live token from `.env` and spends most of its time on this.

**Reproduction.**
```bash
python manage.py test listings          # Ran 7 tests in 22.545s
# in the output — a response that came FROM the Telegram servers:
#   post_listing_to_channel: Telegram error for listing 2: Telegram server says -
#   Bad Request: inline keyboard button URL 'http://localhost/listings/2' is invalid: Wrong HTTP URL

TELEGRAM_BOT_TOKEN="" python manage.py test listings    # Ran 7 tests in 4.500s
```
The difference 22.5 s → 4.5 s is the network round-trips.

**Cause.** `telegram_bot/signals.py:5-13` — `post_save` on `listings.Listing` calls `post_listing_to_channel.delay()`. In tests `core/settings.py:352-355` enables `CELERY_TASK_ALWAYS_EAGER = True`, so the task runs synchronously and makes a real `bot.send_message` (`telegram_bot/tasks.py:206-216`). The token comes from `.env` via `load_dotenv` in `core/settings.py:14`. The project's own `telegram_bot/tests.py` is mocked correctly — it is **other** apps' tests that create a `Listing` and «break through» to Telegram (`listings/tests.py`, `tests/test_e2e.py`, `users/tests.py`, `integrations/tests.py`).

On a successful send, an extra `time.sleep(_CHANNEL_THROTTLE_SECONDS)` = 3 s is added (`telegram_bot/tasks.py:249`).

**Fix.** Add a `conftest.py` / base `TestCase` with `@override_settings(TELEGRAM_BOT_TOKEN='')`, or an early exit from the task when `settings.TESTING`. `ARCHITECTURE.md:44-48` already documents the workaround `TELEGRAM_BOT_TOKEN="" python manage.py test` — so the problem was known, but was handled by an instruction, not by code.

---

### B-08. `seed_rates` fails with a traceback if Redis is unavailable

**Symptom.**
```bash
python manage.py seed_rates
# redis.exceptions.ConnectionError: Error 11001 connecting to redis:6379. getaddrinfo failed.
```

**Cause.** `pricing/cache.py:75` — `invalidate()` calls `cache.delete()` without exception handling; `django_redis` lets the `ConnectionError` through. It always happens when `.env` points to the Docker host `redis:6379` and the command is run outside Docker. In `docker/entrypoint.sh:8` the consequence is hidden by `|| true` — that is, when Redis is unavailable the seeds are silently not applied, and nobody learns about it.

**Fix.** Wrap `invalidate`/`invalidate_all` in `try/except` with `logger.warning` — cache invalidation must not break seeding.

---

### B-09. N+1 on the main live catalogue: 23 queries for 20 ads

**Symptom.** `GET /api/v1/local/listings/` runs one extra `COUNT(*)` for each ad in the result.

**Reproduction** (measured with `connection.queries` on 20 ads):
```
GET /api/v1/local/listings/ (20 items) -> 200 | 23 SQL queries
  x20: SELECT COUNT(*) AS "__count" FROM "deals_deal" WHERE ("deals_deal"."se…
   x1: SELECT COUNT(*) FROM "local_listings_locallisting" …
   x1: SELECT "local_listings_locallisting"…
   x1: SELECT "local_listings_locallistingimage"…
For comparison: GET /api/v1/listings/ -> 200 | 1 query
```

**Cause.** `local_listings/serializers.py:69-75` — `get_seller_has_badge()` runs `Deal.objects.filter(seller=obj.owner, status='confirmed').count()` for each object. `_base_queryset()` (`local_listings/views.py:32`) sets `select_related`/`prefetch_related` correctly, but does not cover the aggregate over `deals`.

Worse in the cabinet: `MyListingsView` uses `LocalListingOwnerSerializer`, which inherits from `LocalListingDetailSerializer` with two more queries per object (`local_listings/serializers.py:88-99` — `Review.aggregate(Avg)` and `Deal.count()`), a total of **3 extra queries per ad**.

**Fix.** Annotate the queryset: `.annotate(confirmed_deals=Count('owner__deals_as_seller', filter=Q(...)), seller_rating=Avg(...))` and read from the annotation.

---

### B-10. In Docker `backend` does not send tasks to Celery — they run inside the HTTP request

**Symptom.** Checked in the running stack:
```bash
docker compose exec backend python -c "…"
# CELERY_TASK_ALWAYS_EAGER = True
# CELERY_BROKER_URL = memory://
```

**Cause.** `core/settings.py:352` — `if _REDIS_URL and not DEBUG:` uses the Redis broker, **otherwise** eager. Since `backend` inherits `DEBUG=true` from `.env` (see B-01), the condition is false. The containers `celery_worker` and `celery_beat` force `DEBUG=false` and the Redis broker, but the web process sends nothing to them — every `.delay()` called from a view is executed synchronously in the Gunicorn worker.

In practice this means: creating a listing is blocked by a network call to Telegram, and on a successful send — also by `time.sleep(3)` (`telegram_bot/tasks.py:249`). Scheduled tasks (`CELERY_BEAT_SCHEDULE`) work meanwhile, since beat/worker are configured correctly.

**Fix.** The same as B-01 — `DEBUG=false` for `backend`. Additionally decouple the eager mode from `DEBUG`: a separate variable `CELERY_TASK_ALWAYS_EAGER`.

---

### B-11. CI does not run the tests and cannot fail on Django checks

**Cause.** `.github/workflows/ci-cd.yml`:
- The `backend` job (lines 32-48) runs `ruff check`, `manage.py check` and `migrate`. **There is no test step at all** — the 365 tests are never run.
- Line 44: `python manage.py check --deploy --fail-level WARNING 2>&1 | grep -v "^System check" || true` — `|| true` guarantees a zero exit code whatever the result.
- The `deploy` job (line 91) calls `/opt/autoforyou/redeploy.sh` on the server. This script is **not in the repository** (`git ls-files | grep redeploy` → empty). The repository has `deploy.sh` with the preflight checks of secrets (added by commit `accb207 fix(security): fail loudly on missing secrets, add deploy preflight check`), but CI does not call it — that is, these checks do not work in automatic deployment.

**Fix.** (1) Add a `python manage.py test` step (with `TELEGRAM_BOT_TOKEN: ""` in env, see B-07). (2) Remove `|| true`. (3) Put `redeploy.sh` into the repository and make it call `deploy.sh`, or move the preflight checks into CI.

---

### B-12. The Telegram webhook is not authenticated when the secret is empty

**Cause.** `telegram_bot/views.py:71-75`:
```python
secret = getattr(settings, 'TELEGRAM_WEBHOOK_SECRET', '')
if secret:                       # ← with an empty secret the check is SKIPPED entirely
    incoming = request.META.get('HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN', '')
    if incoming != secret:
        return HttpResponse('Forbidden', status=403)
```
In `.env` `TELEGRAM_WEBHOOK_SECRET=` is empty, `TELEGRAM_BOT_TOKEN` is set. So `POST /api/v1/telegram/webhook/` from anyone reaches `dp.feed_update()` and is processed by the bot's router as a real message from Telegram.

The practical exploitability is limited: in the current configuration the bot works in polling mode (`docker/bot_entrypoint.sh` → `manage.py run_bot`), and binding an account requires knowing the UUID token (`telegram_bot/handlers.py:110`). But the endpoint is open and executes the bot's code.

**Fix.** Require a non-empty `TELEGRAM_WEBHOOK_SECRET` if `TELEGRAM_BOT_TOKEN` is set; otherwise return 503.

---

### B-13. The public `shipments` endpoints expose the VIN

**Cause.** `shipments/views.py:11,27` — `ShipmentListView` and `ShipmentDetailView` have no `permission_classes`, so the default `AllowAny` applies (`core/settings.py:216`). `ShipmentSerializer` (`shipments/serializers.py:21`) nests `VehicleSerializer(many=True)`, which includes `vin`. Verified: `GET /api/v1/shipments/` → 200 for an anonymous user.

At the same time there is a private view of the same content nearby: `users/views.py:76-84` — `MyShipmentsView` with `IsAuthenticated` and a filter `watchers=request.user`. That is, the `watchers` model (`shipments/models.py:47-50`) was meant as access control, but the public view ignores it.

**Current exploitability — zero:** `shipments_shipment` = 0 rows both in the production dump and in the dev DB.

**Fix.** Restrict the public views to `IsAuthenticated` + a filter by `watchers`, or remove `vin` from the public representation.

---

### B-14. `VinReportView` — a paid external API without authentication and without an «expensive» throttle

**Cause.** `integrations/views.py:34` — `VinReportView` has neither `permission_classes` nor `throttle_scope='expensive'`. Inside (`integrations/views.py:47`) it calls `get_opendatabot_provider().get_vehicle_info(vin)` — the paid Opendatabot. The neighbouring `RegistryReportView` (`integrations/views.py:132-135`) protects the same data with `IsAuthenticated` + `expensive` (10/hour), and `VinDecodeView` (`integrations/views.py:84-85`) — `expensive`.

Without `OPENDATABOT_API_KEY` the provider returns demo data (zero spend). With the key, an anonymous user can burn the quota at the default anon limit of 60/hour per IP. Each unknown VIN additionally writes a row to `integrations_vinreport` (`integrations/views.py:64`).

**Fix.** Bring it to the same level of protection as `RegistryReportView`.

---

### B-15. The legacy calculator is publicly available and diverges from the real one by 25%

**Reproduction** (the same car, $10,000, 2.0 l, 2018):
```
GET  /api/calculate/?price=10000&engine=2000&age=8
     → {"auction_fee":1000.0,"delivery_to_ukraine":2200.0,"customs_total":4456.0,"total_cost":17656.0}
POST /api/v1/pricing/calculate/ {"auction_price_usd":"10000","engine_cc":2000,"fuel_type":"petrol","vehicle_year":2018}
     → total_usd = 14134.00
```
The difference is $3,522 (~25%).

**Cause.** `cars/views.py:41-52` calculates with hard-coded constants: `auction_fee = price * 0.10`, `delivery = 2200.0`, `base_rate = 75.0/50.0`, `duty = price * 0.10`, `vat = ... * 0.20`. This is a direct violation of `CLAUDE.md` §3 («No hard-coding of rates in views»). The route is connected in `core/urls.py:34` (`path('api/', include('cars.urls'))`), available without authentication, the response contains no `is_estimate` and no warning. `@extend_schema(deprecated=True)` is set in Swagger, but this does not stop the calls.

**Fix.** Delete the `cars` app entirely (see §3.1), or at least disable `path('api/', include('cars.urls'))`.

---

## 5. Code quality

### 5.1 Linters and format

- `ruff check .` with the current config (`ruff.toml`: `select = ["E","F","I"]`, `ignore = ["E501"]`) — **clean**.
- `ruff format --check .` — **144 of 171 files** would be reformatted. The formatter was never applied to the project; this is a one-off mechanical change.
- With an extended set of rules (`F,ARG,ERA,B,SIM,N,UP,C4,DJ,S`) — 168 findings:

| Rule | Count | Assessment |
|---|---|---|
| `S106`/`S105` hardcoded-password | 33 | False positives: test passwords and the dev fallback `SECRET_KEY` |
| `ARG002`/`ARG001` unused-argument | 48 | Noise from Django/DRF signatures (`sender`, `**kwargs`) |
| `C408` unnecessary-collection-call | 13 | Cosmetic |
| `N806` non-lowercase-variable | 11 | Local `NotifModel`, `Model` — acceptable |
| `B008` function-call-in-default | 10 | Noise from DRF fields |
| `SIM105` + `S110` exception suppression | 18 | **Needs attention** — see 5.2 |
| `B904` raise-without-from | 8 | Worth fixing |
| `DJ001` null=True on string fields | 4 | All 4 — in the dead `cars/models.py:19-20` |
| `ERA001` commented-out code | 4 | Point fixes |
| `S324` sha1 | 3 | False positive: SHA1 is required by the LiqPay v3 protocol |
| `S310` url-open | 1 | False positive: `pricing/nbu.py:35`, the URL is hard-coded to `bank.gov.ua`, `timeout=10` |

### 5.2 Swallowed errors

8 places with `try/except Exception: pass` and no logging:
`deals/services.py:13,18` • `local_listings/services.py:70,77` • `messaging/services.py:171,176` • `saved_searches/tasks.py:51` • `telegram_bot/tasks.py:90`

All of them are around sending notifications (in-app + Telegram). The intent is clear (a notification must not break a business operation), but in its current form a complete failure of the notification subsystem leaves no trace in the logs. At minimum — `logger.warning(..., exc_info=True)`.

### 5.3 Uniformity of the views

**36 `APIView` vs 22 `generics.*`, `ViewSet` — 0.** The split runs by app, not by task:

| `generics.*` style | `APIView` style |
|---|---|
| `vehicles`, `listings`, `shipments`, `reports` (entirely) | `pricing`, `integrations`, `payments`, `telegram_bot`, `messaging`, `notifications`, `favorites`, `saved_searches`, `deals` (entirely) |
| `users` (6/3), `local_listings` (6/5) — mixed | |

The consequences are concrete, not stylistic:

1. **Pagination does not work on `APIView`.** `PAGE_SIZE: 20` in `core/settings.py:229` applies only to `generics.*`. List `APIView`s return everything at once: `deals/views.py:22-26`, `favorites/views.py:15-24`, `saved_searches/views.py:15-17`, `messaging/views.py:60-73`, `deals/views.py:97-107`. The only one with an explicit limit is `notifications/views.py:16` (`[:50]`).
2. **drf-spectacular cannot derive the schema** for 28 views — `manage.py check` prints 28 warnings `W002: unable to guess serializer`. These endpoints are described in Swagger without a response body.
3. Error handling differs: somewhere `raise_exception=True`, somewhere a manual `Response({'detail': ...}, status=400)`, somewhere `try/except ValueError`.

### 5.4 Business logic in views

Compliance with `CLAUDE.md` §1 is uneven.

**Good.** `pricing/calculator.py` is a pure function, not a single DB access (checked by grep for `objects.`/`models.`), all rates arrive from outside as a snapshot. `deals/views.py` fully delegates to `deals/services.py`. `local_listings/services.py`, `messaging/services.py`, `users/services.py`, `notifications/services.py` — exist and are used.

**Bad.**
- `local_listings/views.py:330-395` — `LocalListingPromoteView` creates a `Payment`, generates an `order_id`, calls the LiqPay client right in the view. There is no service.
- `payments/views.py:65-118` — the same logic is duplicated in a second variant, without validation (see B-04).
- `pricing/views.py:145-260` — `CalculateView.post` contains ~115 lines of tariff selection (`_lookup_tier`, lookup of `us_land`, `ocean`, `eu_to_ua`, rates, excise, the pension bracket). The calculation itself is moved out correctly, but assembling the rates snapshot is in the view.
- `saved_searches/tasks.py:66-96` — `_apply_filters()` duplicates the filtering logic of `LocalListing`, which is already implemented in `local_listings/filters.py`.

### 5.5 Magic numbers

`pricing` — **clean**. The duty and VAT rates are taken from the DB: `pricing/calculator.py:273-274` reads `excise_rate.duty_rate` / `excise_rate.vat_rate` from the model `CustomsExciseRate`. The only literals in `calculator.py` are `Decimal('0')`, `Decimal('0.01')` (rounding) and `Decimal('100')` (conversion of cm³ to «per 100 cm³» by the excise formula). The frozen rates snapshot in `Calculation` is implemented (`rates_snapshot`, `inputs_snapshot`).

There is exactly one violation, and it is in `cars/views.py:41-52` — see B-15.

### 5.6 Language

Russian and Ukrainian are mixed within one file — in 13 Python files. The worst: `core/settings.py` (53 Russian / 21 Ukrainian marker characters), `integrations/views.py` (23/44), `integrations/providers.py` (43/6), `pricing/views.py` (28/10). The texts visible to users are also mixed: `local_listings` and `deals` answer in Ukrainian, `pricing` and `payments` — in Russian. The frontend is consistently Ukrainian-language, while `LANGUAGE_CODE = 'ru-ru'` (`core/settings.py:124`).

### 5.7 Frontend

**Strong sides.** `any` — **0 occurrences** in all of `app/`, `components/`, `lib/`, `api/`. `tsc --noEmit` — 0 errors. The fetch logic is not duplicated: a single wrapper `api/client.ts` with automatic token refresh, all 12 files in `api/` go through it; the only direct `fetch()` calls outside `api/` are in `app/sitemap.ts` (SSR, justified). All API responses are typed via `lib/types.ts`. There are no unused dependencies.

**Weak sides.**
1. **The catalogues are not rendered on the server.** `app/ua/page.tsx` and `app/listings/page.tsx` are server components, but the data is loaded by the client `LocalCatalogGrid`/`ListingsGrid` in `useEffect` (`app/ua/LocalCatalogGrid.tsx:15-24`). Search robots get an empty grid, the user gets a flash of the skeleton. At the same time `app/sitemap.ts` requests the same ads on the server, and the detail pages (`app/local/[id]/page.tsx`, `app/listings/[id]/page.tsx`) are rendered on the server. The catalogue data is public — no authorisation is needed, nothing prevents SSR.
2. 26 ESLint warnings: `react-hooks/set-state-in-effect` ×10, `react/no-unescaped-entities` ×8, `react-hooks/exhaustive-deps` ×3, `@typescript-eslint/no-unused-vars` ×3, `@next/next/no-html-link-for-pages` ×2 (the last — `<a href>` instead of `<Link>`, which breaks client-side navigation).
3. `npm audit`: **8 vulnerabilities (7 high, 1 moderate)**, including 9 advisories on `next@16.2.9` (SSRF in Server Actions, middleware bypass, DoS in Image Optimization, exposure of internal Server Function endpoints). Fixed by upgrading to `next@16.3.4`.
4. `api/client.ts:58` — the export `apiPut` is not used anywhere.

### 5.8 Tests

**365 tests, all green, coverage 80%** (4374 statements, 896 uncovered).

Fully uncovered modules (0%):

| Module | Lines |
|---|---|
| `telegram_bot/handlers.py` | 66 |
| `integrations/management/commands/import_lot.py` | 64 |
| `integrations/management/commands/upload_lot_photos.py` | 43 |
| `telegram_bot/management/commands/run_bot.py` | 27 |
| `telegram_bot/management/commands/set_webhook.py` | 27 |
| `pricing/management/commands/fetch_nbu_rates.py` | 25 |
| `telegram_bot/management/commands/unset_webhook.py` | 24 |
| `telegram_bot/middleware.py` | 18 |
| `core/asgi.py`, `core/wsgi.py` | 8 |

That is, **the whole runtime of the Telegram bot is not covered at all** — even though the bot runs in production and is confirmed (`ARCHITECTURE.md:31-40`).

Weakly covered: `cars/views.py` 36% (dead), `telegram_bot/tasks.py` 39%, `reports/admin.py` 43%, `telegram_bot/views.py` 48%, `users/admin.py` 63%.

There are no `tests.py` files for `favorites`, `notifications`, `payments`, `saved_searches` — but they are covered by the `tests/` package. Empty 2-line stubs — in `cars`, `shipments`, `vehicles`; for `shipments` and `vehicles` this means **0 own tests for live code** (indirect coverage goes through `listings`/`integrations`).

None of the confirmed security defects B-02, B-03, B-04, B-13 is covered by a test — otherwise it would have failed.

Distribution: `local_listings` 77 tests, `pricing` 64, `integrations` 43, `tests/test_e2e.py` 38, `deals` 31, `tests/test_favorites…` 28, `users` 27, `messaging` 23, `telegram_bot` 20, `listings` 7, `reports` 7.

`pytest` is **not used and not installed** in the project: there is no `pytest.ini`, `pyproject.toml`, `conftest.py`, `setup.cfg`; it is not in `requirements.txt`. The standard Django runner is used. `coverage` was also missing from the environment — for this audit it was installed manually in `.venv`.

---

## 6. Security

### Summary by importance

| # | Finding | Severity | Exploitable now |
|---|---|---|---|
| B-01 | `DEBUG=True` in Docker → CORS `*` + credentials, no SECURE_*, debug tracebacks | **Critical** | Yes, verified with curl |
| B-02 | Self-assignment of `role="admin"` at registration and via PATCH of the profile | **Critical** | Yes, verified (403 → 200) |
| B-03 | `hidden`/`rejected`/`pending` ads are readable by an anonymous user by direct link | **High** | Yes, verified (HTTP 200) |
| B-04 | LiqPay checkout: the amount and a foreign `listing_id` come from the client | **High** | Latent (0 listings, keys empty) |
| — | Any authenticated user publishes to the Telegram channel via `POST /api/v1/listings/create/` | **Medium** | Yes (the gate is only `IsAuthenticated`) |
| B-12 | Telegram webhook without a check when `TELEGRAM_WEBHOOK_SECRET` is empty | **Medium** | Yes (the endpoint is open) |
| B-07 | Tests send requests to Telegram with the live token | **Medium** | Yes |
| B-13 | `shipments` are public, expose the VIN | **Medium** | Latent (0 rows) |
| B-15 | The legacy calculator is public, rates are hard-coded, 25% divergence | **Medium** | Yes |
| B-14 | `VinReportView` without auth and without an «expensive» throttle on a paid API | Low | Only with `OPENDATABOT_API_KEY` |
| — | `npm audit`: 7 high, including 9 advisories on `next@16.2.9` | Medium | Depends on the vector |
| — | An anonymous user creates rows in `pricing_calculation` | Low | Yes (60/hour per IP) |
| — | `/local/listings/<id>/contact/` returns the phone for `pending` ads | Low | Yes, verified |

### Separately: publication to the Telegram channel by any user

`POST /api/v1/listings/create/` is protected only by `permissions.IsAuthenticated` (`listings/views.py:86`). `ListingCreateSerializer` (`listings/serializers.py:34-46`) accepts `channel` and `is_express_buyout` from the client. The signal `telegram_bot/signals.py:5-13` posts to the public channel `@AUTO_F_Y` any new `retail` listing and any `is_express_buyout`. There is no moderation, unlike `local_listings` (there `pending` → manual approval). Any registered account can send arbitrary text to the project's public channel.

### Secrets

**No leaks detected.**
- No file with secrets was ever committed in the git history: `git log --all --diff-filter=A --name-only` by the mask `\.env|secret|\.pem|\.key|credential|\.sqlite3|dump\.sql` gives only `.env.example` and `.env.docker.example`.
- A search by values (`git log -p --all | grep -iE "^\+.*(SECRET_KEY|PASSWORD|TOKEN|API_KEY)"`) finds only test passwords (`password='pass'`, `'testpassword123'`), CI stubs (`autoforyou_ci`) and mock tokens (`'fake-token'`).
- `.env` with the live `TELEGRAM_BOT_TOKEN` is on disk, but it is not tracked and is covered by `.gitignore`.
- The dev-fallback `SECRET_KEY` in `core/settings.py:27` is in the history, but applies only when `DEBUG=true`; with `DEBUG=false` and no variable, `ImproperlyConfigured` is raised (`core/settings.py:29-32`). This is correct.

### Access rights on endpoints

The inventory was done for all 16 apps. The default is `AllowAny` (`core/settings.py:216`), so views without an explicit `permission_classes` are open.

**Correctly closed (verified live):** the B2B board (`IsVerifiedDealerOrAdmin`, anonymous 401 / buyer 403), `favorites`, `saved-searches`, `notifications`, `messages`, `deals`, `me/calculations`, `me/shipments`, `me/trusted-shops`, `dealers/*`, `local/my-listings`, upload and deletion of ad photos, `lots/import` (`IsAdminUser`), `registry` (`IsAuthenticated` + throttle `expensive`), `contact` (`IsAuthenticated` + throttle `contact` 20/hour).

**Other people's calculations are protected:** `Calculation` is available only through `MyCalculationsView` with the filter `user=request.user` (`users/views.py:68`); there is no public read endpoint for `Calculation`.

**Object ownership is checked** in `local_listings` (`IsOwnerOrAdmin` + an explicit `check_object_permissions`, `_get_owned_listing`), in `deals` (the service layer), in `TrustedShop` (filter by `owner`). It is not checked in `payments` (B-04).

**Open by default without an explicit intent:** `shipments` (B-13), `VinReportView` (B-14), `cars` (B-15), `pricing.CalculateView`/`ActiveRatesView`. The last two were probably meant to be public — but `CalculateView` writes to the DB (`pricing/views.py:326`, `user=None` for an anonymous user).

**User ban works** via `is_active=False`: `rest_framework_simplejwt/authentication.py:138` rejects the token of an inactive user. The field `is_banned`, however, is **read nowhere in the code** — it is only set by admin actions (`users/admin.py:12-15`, `reports/admin.py:30-33`) and displayed. There are tests for the ban: `local_listings/tests.py:935-946`.

### Configuration: `.env.example` / `.env.docker.example` vs the code

The comparison was done automatically (53 variables read from the code in `.py`/`.ts`/`.sh`/`.yml`).

**There are no extra variables.** The only candidate — `COMPOSE_PROJECT_NAME`, but it is consumed by Docker Compose itself, not by the code. This is correct.

**Missing from `.env.example`** (all have a default in the code, nothing breaks — but the settings are undocumented):
`CORS_ALLOWED_ORIGINS` ← **important, affects security**, `THROTTLE_ANON_RATE`, `THROTTLE_USER_RATE`, `THROTTLE_EXPENSIVE_RATE`, `THROTTLE_MESSAGES_RATE`, `THROTTLE_CONTACT_RATE`, `ANTISPAM_MODE`, `SELLER_BADGE_THRESHOLD`, `AUCTION_DEFAULT_MEMBER_TYPE`, `LOCAL_LISTING_MAX_PHOTOS`, `LOCAL_LISTING_PHOTO_MAX_SIZE_MB`, `LOCAL_LISTING_EXPIRY_DAYS`, `NEXT_PUBLIC_DEMO_MODE`, `INTERNAL_API_URL`, `PORT`, `E2E_BASE_URL`.

**Missing from `.env.docker.example`** — the same plus `LOCAL_LISTING_MAX_ACTIVE` and `S3_REGION`.

### `.gitignore`

Covers everything essential: `__pycache__`, `venv/`, `.venv/`, `*.sqlite3`, `media/`, `staticfiles/`, `*.log`, `.idea/`, `.env`, `backups/`, `pgdata/`, `dump.sql`, `.claude/`. Checked with `git status --ignored`: there are no untracked artifacts that should have ended up in git.

Details:
- `.ruff_cache/` is missing from the root `.gitignore`. In practice it is ignored — ruff puts its own `.ruff_cache/.gitignore` there. It is worth adding explicitly.
- `.claude/settings.local.json` **is tracked** by git, although `.gitignore` contains `.claude/`. The rule does not apply to files already added (the file got into the index before the rule appeared). It contains a long list of local Claude Code permissions with references to the non-existent `venv/` — it is worth removing it from the index (`git rm --cached`).

---

## 7. Discrepancies between code and documentation

| Document | Discrepancy | Fact |
|---|---|---|
| `README.md:83-100` «Структура проєкту» (project structure) | **7** apps are listed: `users`, `vehicles`, `pricing`, `listings`, `shipments`, `integrations`, `core` | There are **16** local apps in `INSTALLED_APPS`. Missing from the README: `local_listings`, `cars`, `telegram_bot`, `messaging`, `notifications`, `favorites`, `saved_searches`, `reports`, `deals`, `payments`. **The README is outdated, the extra folders are not junk** (except `cars`) |
| `README.md:66-74` «Функціонал» (features) | The C2C catalogue of Ukraine is not mentioned | This is the **only part with production data** (`local_listings_locallisting` = 2 rows in the dump; `listings_listing`, `vehicles_vehicle`, `cars_car`, `shipments_shipment` = 0) |
| `README.md` as a whole | Not a word about Docker, Celery, Redis, the Telegram bot, LiqPay, the report system, deals and reviews, favourites, saved searches, messages | All of this is implemented and works |
| `README.md:53-64` «URL-карта» (URL map) | No `/ua`, `/local/*`, `/me/messages`, `/me/deals`, `/me/favorites`, `/me/notifications`, `/me/saved-searches`, `/me/telegram`, `/rules`, `/privacy`, `/terms`, `/cookies` | 29 routes in the production build |
| `README.md:33` «Швидкий старт» (quick start) | Only `seed_rates` | `seed_regions` and `seed_auction_fees` are also needed, otherwise the calculator returns 422 (see B-06) |
| `openapi.yaml` | **13 paths** out of 60, `version: 1.0.0` | `manage.py spectacular` generates 60 paths, `version: 2.0.0` (`core/settings.py:271`). Entirely missing: `local`, `deals`, `messages`, `notifications`, `favorites`, `saved-searches`, `reports`, `payments`, `b2b`, `dealers`, `telegram`, `shipments`, `me/*`, `lots/import`, the VIN endpoints. The file has not been regenerated since 2026-06-17 |
| `openapi.yaml` | — | `POST /api/v1/telegram/webhook/` is in the schema neither in the old nor in the new version: it is a plain Django `View`, not a DRF view |
| `ARCHITECTURE.md` (622 lines) | Not an architecture journal, but a chronological changelog by «промпты» (prompts); it duplicates `PROGRESS.md` (1339 lines) | The `cars` app is mentioned **nowhere** (0 occurrences). There is no architectural description of the layers, the data schema and the app boundaries |
| `docs/PRODUCTION_ROADMAP.md:9` | «199 tests → all green» | In fact **365** tests |
| `CLAUDE.md` §3 «No hard-coding of rates in views» | — | Observed in `pricing`. **Violated** in `cars/views.py:41-52` — and this is a publicly reachable endpoint (B-15) |
| `CLAUDE.md` §1 «Business logic — in the service layer» | — | Observed in `deals`, `local_listings` (moderation), `users`, `messaging`, `notifications`. Violated in `local_listings/views.py:330-395`, `payments/views.py:65-118`, `pricing/views.py:145-260` |
| `CLAUDE.md` app table | 5 apps are listed, `cars` is marked «legacy, kept temporarily» | «Temporarily» has lasted since 2026-06-17. 11 other apps are missing from the table |
| `.github/workflows/ci-cd.yml:91` | The deploy calls `/opt/autoforyou/redeploy.sh` | This file is not in the repository. The `deploy.sh` in the repository, with preflight checks of secrets, does **not take part** in the automatic deployment |
| `ARCHITECTURE.md:44-48` | Documents the workaround `TELEGRAM_BOT_TOKEN="" python manage.py test` | The problem (B-07) is treated with an instruction instead of code |

---

## 8. Work plan

Order — by the benefit / risk ratio. Estimate in steps = separate atomic commits.

### Stage A — security (5 steps, high benefit, low risk)

| # | Task | Steps | Risk |
|---|---|---|---|
| A1 | **B-02**: remove `role` from `RegisterSerializer.fields`, add it to the profile's `read_only_fields`, replace the checks `role=='admin'` with `is_staff`. First a test that fixes the current behaviour | 2 | Low. Affects `IsVerifiedDealerOrAdmin`, `messaging._can_access` — to be agreed |
| A2 | **B-01/B-10**: `DEBUG=false` in `.env.docker.example`; decouple `CORS_ALLOW_ALL_ORIGINS` and `CELERY_TASK_ALWAYS_EAGER` from `DEBUG`; add a preflight on `DEBUG` to `deploy.sh` | 1 | Low. Requires a check that the stack starts with `DEBUG=false` (`ALLOWED_HOSTS` and `CORS_ALLOWED_ORIGINS` are needed) |
| A3 | **B-03**: a status filter in `LocalListingDetailView.get_queryset()`; tests for `pending/rejected/hidden/expired` | 1 | Low |
| A4 | **B-04**: a serializer for `LiqPayCheckoutView`, the amount from the server, an owner check of `listing_id` | 1 | Medium — touches payments. The tests in `tests/test_e2e.py` already cover the callback |
| A5 | **B-12/B-14/B-13**: a mandatory webhook secret; `IsAuthenticated`+`expensive` on `VinReportView`; close `shipments` with a filter by `watchers` | 2 | Low (0 rows in `shipments`) |

### Stage B — blocking for the process (3 steps, high benefit, low risk)

| # | Task | Steps | Risk |
|---|---|---|---|
| B1 | **B-11**: add a `manage.py test` step to CI with `TELEGRAM_BOT_TOKEN: ""`; remove `|| true` from `manage.py check` | 1 | Low. The tests are already green |
| B2 | **B-07**: stub Telegram in the tests at the code level (not by instruction) | 1 | Low. The run will get about 5 times faster |
| B3 | **B-11**: put `redeploy.sh` into the repository or make CI call `deploy.sh` | 1 | Medium — touches the live deploy, needs server access. **Not verified:** the contents of `/opt/autoforyou/redeploy.sh` are not available to me |

### Stage C — junk and dead code (4 steps, medium benefit, varying risk)

| # | Task | Steps | Risk |
|---|---|---|---|
| C1 | Delete `cars/` (**B-15**): remove from `INSTALLED_APPS`, drop `path('api/', include('cars.urls'))`, add a migration that drops the tables, delete the folder and `media/cars_photos/` | 3 (a separate commit for disabling the route, for deleting the code, for the migration) | **Medium** — the public endpoints are switched off. Requires explicit confirmation |
| C2 | Delete the root `Dockerfile`; remove `liqpay==1.0` from `requirements.txt`; delete `apiPut` | 1 | Low |
| C3 | Free up disk: `git worktree remove .claude/worktrees/agent-a0e9aa80`, delete `venv/` and `pgdata/`, move `dump.sql` to `backups/` | 1 | Low (all of it is outside git). For `pgdata/` — check that the data has been moved |
| C4 | `git rm --cached .claude/settings.local.json`; add `.ruff_cache/` to `.gitignore` | 1 | Low |

### Stage D — linters and format (2 steps, medium benefit, low risk)

| # | Task | Steps | Risk |
|---|---|---|---|
| D1 | Run `ruff format .` (144 files), add `ruff format --check` to CI | 1 | Low, but a huge diff — as a separate commit so that it does not disturb `git blame` |
| D2 | Add logging to the 8 places with `except: pass`; fix the 8 `B904`; remove the 4 `ERA001`; extend `select` in `ruff.toml` to `E,F,I,B,SIM,UP,C4` | 2 | Low |

### Stage E — refactoring (5 steps, medium benefit, medium risk)

| # | Task | Steps | Risk |
|---|---|---|---|
| E1 | **B-09**: remove the N+1 with `annotate()` in `local_listings`; a test that counts the queries | 1 | Low |
| E2 | **B-05/B-08**: wrap `pricing/cache.invalidate` in try/except; require `REDIS_URL` when `DEBUG=false` | 1 | Low |
| E3 | Introduce pagination on the list `APIView`s (or move them to `generics.ListAPIView`) — 5 endpoints | 2 | **Medium** — changes the shape of the API response, the frontend needs fixing. Requires agreement |
| E4 | Move `LocalListingPromoteView` and the rate selection out of `CalculateView` into the service layer (`CLAUDE.md` §1) | 2 | Medium |
| E5 | Tests for the uncovered parts: `telegram_bot/handlers.py`, `middleware.py`, `fetch_nbu_rates`; own tests for `vehicles` and `shipments` | 2 | Low |

### Stage F — frontend (3 steps)

| # | Task | Steps | Risk |
|---|---|---|---|
| F1 | `npm audit fix --force` → `next@16.3.4`; check `build` + `lint` + `tsc` | 1 | **Medium** — a major Next.js patch. `npm run build` and e2e must be run |
| F2 | Move `/ua` and `/listings` to server-side rendering of the catalogue | 2 | Medium — changes the structure of the pages, important for SEO |
| F3 | Remove the 26 ESLint warnings, including the 2 `no-html-link-for-pages` | 1 | Low |

### Stage G — documentation (4 steps, high benefit, zero risk)

| # | Task | Steps |
|---|---|---|
| G1 | Regenerate `openapi.yaml` (`manage.py spectacular`), add a check of its currency to CI | 1 |
| G2 | Rewrite `README.md`: 16 apps, the C2C catalogue, Docker/Celery/Redis/bot/payments, the full URL map, a correct «Швидкий старт» (quick start) with the three seed commands | 1 |
| G3 | Turn `ARCHITECTURE.md` into an architecture description (layers, app boundaries, data schema, calculation flow), and keep the chronology in `PROGRESS.md` | 1 |
| G4 | Update `CLAUDE.md` (app table) and `docs/PRODUCTION_ROADMAP.md` (365 tests); add the 16 missing variables to `.env.example`/`.env.docker.example` | 1 |

---

## What was not checked and why

- **`/opt/autoforyou/redeploy.sh`** — the file exists only on the live server, there is no access to it.
- **A real LiqPay run** — `LIQPAY_PUBLIC_KEY`/`LIQPAY_PRIVATE_KEY` are empty, there is no public HTTPS address for the callback.
- **Opendatabot and Apify with real keys** — `OPENDATABOT_API_KEY` and `APIFY_TOKEN` are empty, the providers return demo data.
- **Playwright e2e (`frontend/e2e/`)** — not run: it requires the backend and the frontend running at the same time plus installed Playwright browsers.
- **`vulture`** — not run: `ruff --select F` already gave 0 findings for dead imports/variables, and `ts-prune` and `depcheck` covered the frontend.
- **`knip`** — not run; `ts-prune` was used instead (lighter, the same class of findings).
- **Behaviour under load, indexes, query plans** — outside the scope of the audit.

## What was done with the environment

- The package `coverage==7.16.0` was installed in `.venv` (it was not there; it is not added to `requirements.txt`).
- `npm ci` was run in `frontend/` — `node_modules` reinstalled from `package-lock.json`.
- The Docker images `autoforyou-backend` and `autoforyou-frontend` were built.
- The stack was started under a **separate** project name `autoforyouaudit` on port 18080 and torn down together with its volumes (`down -v`). The volumes `autoforyou_postgres_data`, `autoforyou_media`, `autoforyou_static` were not touched — verified after the removal.
- All checks ran on a temporary DB in a scratch directory. `db.sqlite3` in the root was not changed.
- **The git working tree is clean, no repository file was changed** (`git status --porcelain` — empty).
