# AUTOforYOU 🚗

> Car marketplace: turnkey import of cars from US auctions and a catalog of local ads across Ukraine.

---

## Three directions

The project consists of three parts with different logic — this is visible in the site navigation too.

| Direction | What it is | Sections |
|---|---|---|
| **Import from the USA** | Copart and IAAI lots, "turnkey" cost calculation, container tracking | `/listings`, `/calculator`, `/b2b`, `/me/shipments` |
| **Catalog Ukraine** | Ads from owners and dealers with moderation, messages, deals and reviews; a dealer moves their cars by file or by link | `/ua`, `/local/*`, `/me/*` |
| **Masters and car services** | Catalog of masters and a request for all masters: masters respond with a price, the client sorts the responses and chooses one | `/services/*`, `/me/master`, `/me/master-requests` |

Sections are switched on by flags in `.env` (`C2C_ENABLED`, `SERVICES_ENABLED`, `DEALER_FEED_ENABLED`, `LINK_IMPORT_ENABLED` and others); by default they are disabled. An enabled section can be temporarily paused in the admin. Full list: [`core/modules.py`](core/modules.py) and `.env.example`.

## Screenshots

A local site with demo data. Prices and rates are test values, car photos are replaced with a placeholder.

**Home: the "turnkey" calculation before the rate**

![Home page: a short form for the import calculation and approximate prices of three models](docs/screenshots/home.webp)

**Calculator: breakdown by items**

![Calculator result: total "turnkey", auction fee, delivery, excise and duty, "Approximate" mark](docs/screenshots/calculator.webp)

**Cars in Ukraine: catalog with filters**

![Ad catalog: filters by make, year, price and region, and car cards](docs/screenshots/catalog.webp)

**Masters and car services**

![Catalog of masters: car electricians with filters by city and price, and a demo master card](docs/screenshots/masters.webp)

**Dealer cabinet: uploading cars from CSV**

![Check of the dealer's CSV file: a row without errors, a row with errors and a row that already exists](docs/screenshots/dealer-csv.webp)

## Stack

| Layer | Technology |
|-----|-----------|
| Backend | Python 3.12, Django 6, DRF, SimpleJWT |
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS |
| DB | PostgreSQL (SQLite for local development without setup) |
| Task queue | Celery + Redis, django-celery-beat for the schedule |
| Payments | LiqPay (protocol v3, own client) |
| Notifications | Telegram bot on aiogram 3 |
| Deployment | Docker Compose: nginx, backend, frontend, celery worker and beat, bot, db, redis |
| API documentation | drf-spectacular (Swagger / ReDoc) |
| Tests | Django test runner (over 7800) + Playwright (about 1000 checks) |

---

## Quick start

### Via Docker — the recommended way

Brings up the whole stack at once, together with the DB, Redis, Celery and the bot.

```bash
cp .env.docker.example .env
# in .env set SECRET_KEY and POSTGRES_PASSWORD
docker compose up -d
docker compose ps
```

Wait until `backend` and `db` show `(healthy)`. Site: **http://localhost** (port 80, via nginx).

`docker/entrypoint.sh` applies migrations and fills the reference data itself — no separate commands need to be run.

### Locally, without Docker

The Python working environment is `.venv` (there are no other venvs in the root).

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/Mac

pip install -r requirements.txt
python manage.py migrate

# All three are mandatory: without seed_auction_fees the calculator returns 422
python manage.py seed_regions
python manage.py seed_rates
python manage.py seed_auction_fees

python manage.py createsuperuser
python manage.py runserver
```

Frontend in a separate terminal:

```bash
cd frontend
npm ci
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local
npm run dev
```

Site: http://localhost:3000, API: http://localhost:8000.

---

## Tests

### Backend — over 7800 tests

The Python working environment is `.venv` (in PyCharm choose the interpreter `.venv\Scripts\python.exe`).

```powershell
scripts/test-backend.ps1              # Windows
scripts/test-backend.sh               # Linux/Mac/Git Bash
scripts/test-backend.ps1 pricing      # one app
```

The scripts clear `DATABASE_URL` and `REDIS_URL` themselves: the local `.env` is a template for Docker with the hosts `db`/`redis`, and `core/settings.py` loads it. Without clearing, the tests go to Postgres/Redis from `.env` or fail. The Telegram token is cleared automatically in tests.

### Infrastructure — `scripts/check-infra.sh`

The same checks as the `infra-lint` job and the `nginx -t` step in CI: LF in `*.sh`, shellcheck, `docker compose config`, `nginx -t` for all `TLS_MODE` and CSP, shell script tests, Cloudflare echo test. Requires a running Docker (~1 min). In Git Bash on Windows the shell script tests run in the `ubuntu:24.04` container.

```bash
./scripts/check-infra.sh                # all sections
./scripts/check-infra.sh nginx lf       # only selected: lf shellcheck compose nginx shell-tests cloudflare
```

### E2E — about 1000 checks, Playwright

Requires a running Docker and the file `.env.e2e` (once: `cp .env.e2e.example .env.e2e`, enter `SECRET_KEY`). The production `.env` is not used.

```powershell
scripts\e2e-run.ps1 e2e/lead.spec.ts --project=chromium     # PowerShell (requires Git Bash)
./scripts/e2e-run.sh --grep @smoke                             # Git Bash / Linux
```

The script checks the keys of `.env.e2e` against `.env.e2e.example` (it prints only the names of missing keys, not the values), stops the dev stack with `docker compose down` **without `-v`**, brings up the e2e stack, runs `FLUSHALL` and `e2e_seed`, runs Playwright with your arguments (`E2E_PASSWORD` is taken from `.env.e2e`, not printed), and then always (even after a failure) runs `scripts/e2e-cleanup.sh` and `docker compose up -d --scale bot=0`. The return code is the Playwright code (`2` — keys are missing in `.env.e2e`).

When the stack is already up, useful commands from `frontend/` (not from the repository root):

| Command | What it does |
|---|---|
| `npm run test:e2e:ui` | UI mode: test tree, watch, trace on the fly |
| `npm run test:e2e:headed` | With a visible browser |
| `npm run test:e2e:debug` | Inspector with step-by-step execution and Pick locator |
| `npm run test:e2e:report` | HTML report of the last run |
| `npm run test:e2e:codegen` | Record actions into code |

The DRF limits in the e2e stack are relaxed by one flag `E2E_RELAX_THROTTLES=true` in `.env.e2e.example` (it works only together with `E2E_SEED_ALLOWED=true`; it does not relax the login block `LOGIN_*` nor the `client_errors` limit). Do not enable it on the server: `launch_check` will report an error.

The key for SSR requests (task 12.4): the Next server goes to the backend directly, so without a key all visitors share one anonymous limit. Generate `INTERNAL_SSR_KEY` (at least 32 characters): `python -c "import secrets;print(secrets.token_urlsafe(48))"` and put it in `.env` (on production it is mandatory, see `docs/LAUNCH_CHECKLIST.md`). In the e2e stack the key is a test one in `.env.e2e.example`.

The config refuses to work with an `E2E_BASE_URL` that is not on the allow-list (localhost, 127.0.0.1, nginx, frontend), unless `E2E_ALLOW_REMOTE=1` is set.

A detailed breakdown of all test cases — [`docs/TEST_CASES.md`](docs/TEST_CASES.md).

---

## Sign-in via SSO (Keycloak + AD)

The button «Увійти через SSO» on `/login` (task SSO-1). Keycloak answers only "who you are"; roles, bans and deletion stay in AUTOforYOU. Disabled by default (`OIDC_ENABLED=false`): then the `oidc/` routes do not exist (404) and there is no button.

**Start for development.** First the Users & Roles stack (it creates the `sso-shared` network and Keycloak in it), then AUTOforYOU with the overlay:

```powershell
cd D:\Django-application-e2e   # branch feature/active-directory
docker compose -f docker-compose.yml -f docker-compose.sso.yml -f docker-compose.ad.yml up -d --build --wait
cd D:\pyCharm\AUTOforYOU
# in .env: OIDC_CLIENT_SECRET=dev-only-autoforyou-secret (for dev only)
docker compose -f docker-compose.yml -f docker-compose.sso.yml up -d --build
```

The browser goes to Keycloak at `http://localhost:8080`, the backend — at `http://keycloak:8080` (token, certs); `iss` in tokens is always `http://localhost:8080/realms/myapp`. Keycloak console: `http://localhost:8080/admin` (`admin` / `admin`).

**Test accounts** (the password for all is `demo-password-123`): from AD — `ad_alice`, `ad_bob`, disabled `ad_disabled`; own Keycloak accounts — `demo_user`, `demo_admin`. On the Keycloak form you can enter a login or an email.

**Binding rules** (`users/oidc.py`):
- First by `sub` (model `OidcIdentity`), then by email — only if Keycloak confirmed the address (`email_verified: true`), case-insensitive, exactly one user.
- SSO does not create new users: if there is no account with this email — `/login?sso_error=no_account` ("register first"), because consent to the terms is recorded only at registration.
- Privileged users (`is_staff`, `is_superuser`, role `broker`/`moderator`/`admin`) are not bound by email. They are linked manually: `python manage.py link_oidc_user <email>=<sub>` (`sub` — the user ID in the Keycloak console; `--replace` replaces the existing binding).
- `is_active=False`, banned, deleted or scheduled-for-deletion accounts are not let in. Sign-in via SSO does not change the role or groups.
- A user who signed in via SSO and logs out also ends the Keycloak session (label cookie `afy_sso`); Keycloak will ask for confirmation of the logout.

**Cookie trap.** Cookies do not distinguish ports: Users & Roles on `localhost:8000` and AUTOforYOU on `localhost` share `csrftoken`. For manual checks open Users & Roles at `http://127.0.0.1:8000`.

**E2E.** The `@sso` scenario (`frontend/e2e/sso.spec.ts`) is skipped without `E2E_SSO=1`. It needs the user `ad_alice@corp.example.test` (created by `e2e_seed` when `OIDC_ENABLED=true`): `cd frontend && E2E_SSO=1 npx playwright test e2e/sso.spec.ts --project=chromium --no-deps`.

---

## Checks before commit and push

The hooks (pre-commit) repeat the fast CI checks. One-time setup:

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
git config --unset core.hooksPath   # if set: otherwise pre-commit will not install
pre-commit install                  # installs the pre-commit and pre-push hooks
```

- Commit (only changed files): `ruff check`, merge conflicts, YAML, large files (>1000 KB), `*.sh` LF only, eslint for `frontend/**/*.{ts,tsx}`.
- Push (`scripts/hooks/pre-push.sh`): `ruff check .`, `manage.py check`, `makemigrations --check`, LF in `*.sh`, `npm run lint` and `tsc --noEmit` (frontend steps only if `frontend/` changed). Tests, build and e2e — separately (`scripts/test-backend.ps1`) and in CI.
- gitleaks (secrets) — also before commit; on the first run pre-commit downloads Go itself, it takes several minutes.
- Emergency skip: `git commit --no-verify` / `git push --no-verify` — only deliberately.

## Protection against secret leaks

gitleaks runs before commit (config `.gitleaks.toml`, the same one in CI):

```bash
pip install pre-commit
pre-commit install
pre-commit run --all-files   # check the whole tree
```

Keys and tokens — only in `.env` (it is in `.gitignore`), they do not get into the repository.

## URL map

| Address | Description |
|--------|------|
| `/` | Home: directions, work stages, composition of the calculation, fresh lots |
| `/ua` | Catalog Ukraine — local ads |
| `/local/new` | Submit an ad |
| `/me/local-listings/import` | A dealer moves ads: by link, CSV file or file by address |
| `/dealers/<назва>`, `/sellers/<id>` | Dealer page, seller profile |
| `/services`, `/services/request` | Catalog of masters, request for all masters |
| `/listings` | Catalog of import from the USA |
| `/calculator`, `/customs` | "Turnkey" cost calculator, customs clearance |
| `/prigon`, `/prices`, `/how-it-works` | Model pages, prices, import stages |
| `/b2b` | B2B wholesale board (verified dealers only) |
| `/dealers/apply` | Application for B2B access |
| `/me` | Personal cabinet |
| `/me/messages`, `/me/deals`, `/me/favorites`, `/me/saved-searches`, `/me/notifications` | Cabinet sections |
| `/broker/leads` | Broker cabinet: import requests |
| `/me/data`, `/me/security` | My data, sign-ins and security |
| `/me/shipments`, `/me/trusted-shops`, `/me/telegram`, `/me/calculations` | Logistics, partners, bot, calculation history |
| `/terms`, `/rules`, `/refund`, `/privacy`, `/cookies` | Legal documents |
| `/api/docs/` | Swagger UI (admin role only; `API_DOCS_PUBLIC=true` opens it to everyone) |
| `/api/redoc/` | ReDoc |
| `/admin/` | Django Admin |

---

## Features

**Catalogs.** Import from the USA and local ads, both with filters and server-side rendering — the content is visible to search robots without executing JavaScript.

**Calculator.** Full breakdown: auction fee (buyer fee, gate, environmental, virtual bid), US logistics, sea freight, delivery EU→UA, excise, duty, VAT, pension contribution. Each calculation stores a frozen snapshot of the applied rates and the NBU rate, so it can be returned to later.

**C2C part.** Moderation of ads with re-moderation when essential fields are edited, anti-spam with phone protection, reports with actions in the admin, confirmed deals and reviews, a verified seller badge, phone confirmation via Telegram. Paid promotion via LiqPay is written but disabled.

**For dealers.** A dealer page, packages with a larger ad limit, uploading cars from CSV and daily updates from a file by address. A link to your own post in a Telegram channel or to your website's page opens a pre-filled form; the import itself stores and publishes nothing.

**Communications.** Internal messages, notifications in the cabinet, saved searches with daily alerts, Telegram bot with account binding. You can send or forward a post about a car to the bot, and it will collect an ad from it.

**Logistics.** Containers with a seven-step status from the US warehouse to delivery, available to those who track them.

**Masters.** A profile with moderation, services with prices, direct requests, a feed of requests and confirmed completed work. The client's phone is received only by the selected master.

**Import requests.** A broker cabinet with statuses, notes and reminders. Contacts are passed to the partner only with a separate consent from the client.

**Admin.** Tariffs, texts, a site-wide banner, pausing sections, action log. Once a week auction fees are checked against an independent service; a discrepancy is only shown, the system itself does not change the rates.

**Roles.** The `role` field is the user's category: registration always gives `buyer`. A dealer — only after the application is approved (`is_verified_dealer`), moderation — by the `moderate_locallisting` right, the broker and moderator are assigned by the administrator. `is_staff` gives access only to the Django Admin.

---

## Coordinates of localities (search "city + radius")

`local_listings/data/city_coordinates.csv` — coordinates of the localities from the `seed_regions` list. Source: [GeoNames](https://www.geonames.org/)
(UA dump), license [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the source is named on the site under the radius field.
Only empty coordinates are filled (migration and `seed_regions`), own values are set in the admin («Міста»).
A locality without coordinates in a radius search finds only itself — this applies also to localities from the KATOTTG import outside the list.

## Customs clearance rates

Excise, duty and VAT rates correspond to the current Ukrainian legislation (laws No. 8487 and No. 8488):

| Item | Rate |
|---|---|
| Petrol ≤3000 cm³ | 50 €/l |
| Petrol >3000 cm³ | 100 €/l |
| Diesel ≤3500 cm³ | 75 €/l |
| Diesel >3500 cm³ | 150 €/l |
| Electric | 1 €/kWh, duty 0%, pension contribution not paid |
| Hybrid, including plug-in | as petrol or diesel (by engine), duty 10% |
| Duty (USA) | 10% |
| VAT | 20% |

Excise formula: `base rate × (volume ÷ 1000) × age`, where age = calculation year − year of manufacture − 1 (from 1 to 15).

Pension contribution 3/4/5%: thresholds — 165 and 290 subsistence minimums on 1 January (2026: 549 120 and 965 120 UAH; 2027: 609 015 and 1 070 390 UAH). Checked against the customs calculator on 24.12.2026. It is calculated from the customs value of the car, not from the full "turnkey" price.

**What is truly approximate** — logistics and auction fees: they depend on the broker and the route. The calculator's answer always contains `is_estimate: true` and a warning.

All rates are stored in editable admin models with `valid_from`/`valid_to` fields — they are not in the code.

---

## Structure

```
AUTOforYOU/
├── core/              # settings, urls, celery
├── users/             # CustomUser, JWT, dealer applications, TrustedShop
├── vehicles/          # Vehicle, VehicleImage — canonical car model
├── pricing/           # Tariff reference data, calculator, Calculation
├── listings/          # Import ads: retail and wholesale
├── local_listings/    # C2C ads for Ukraine, moderation, anti-spam, promotion
├── shipments/         # Containers, TrackingEvent
├── deals/             # Deals and reviews, seller rating
├── messaging/         # Messages between users
├── notifications/     # Notifications in the cabinet
├── favorites/         # Favorites
├── saved_searches/    # Saved searches with alerts
├── reports/           # Reports on ads and users
├── payments/          # LiqPay: checkout and webhook
├── leads/             # Import requests
├── services/          # Masters, requests to masters, request feed
├── feedback/          # Messages from the contact form
├── content/, landings/ # "How the import works", FAQ, model pages
├── site_settings/     # Details, contacts, legal documents
├── audit/, metrics/, task_ledger/ # Action log, counters, background task failures
├── instagram/         # Auto-posting of ads, disabled
├── integrations/      # VIN providers, lot import
├── telegram_bot/      # Bot on aiogram, webhook, auto-posting to a channel
├── cars/              # Legacy, kept until a separate decision
├── docs/              # Test cases, demo scenario, roadmap
├── frontend/          # Next.js App Router
│   ├── app/           # Pages and routes
│   ├── components/    # Components
│   ├── api/           # API client
│   ├── lib/           # Types, server request layer, cookie consent
│   └── e2e/           # Playwright
└── nginx/, docker/    # Proxy config and entrypoint scripts
```

---

## CI/CD

`.github/workflows/ci-cd.yml`, main checks:

| Job | What it does |
|---|---|
| **Backend checks** | ruff, system checks, uncommitted migrations, all backend tests |
| **Frontend checks** | eslint, `tsc --noEmit`, build |
| **E2E tests** | Brings up the whole stack via docker compose with `DEBUG=false` and runs Playwright. The HTML report is saved as an artifact |
| **Infra lint, Workflow lint** | Shell scripts, compose, nginx and the workflows themselves |
| **Secrets scan, Dependency audit** | Secrets in code and dependency vulnerabilities |

Separately, `mutation.yml` runs mutation tests weekly: it deliberately breaks the code and checks that the tests notice.

Changes reach `main` through a PR with green checks.

---

## Documentation

| File | About |
|---|---|
| [`AUDIT.md`](AUDIT.md) | Technical audit of the project and the status of closing the findings |
| [`docs/TEST_CASES.md`](docs/TEST_CASES.md) | Breakdown of E2E tests into happy and negative paths |
| [`docs/BACKEND_TESTS.md`](docs/BACKEND_TESTS.md) | Breakdown of backend tests |
| [`docs/DEMO.md`](docs/DEMO.md) | Demo scenario |
| [`docs/LAUNCH_CHECKLIST.md`](docs/LAUNCH_CHECKLIST.md) | Launch checklist for the owner (`.env` variables, admin, checks, `launch_check`) |
| [`DEPLOY_NOTES.md`](DEPLOY_NOTES.md) | Deployment in plain language |
| [`docs/RUNBOOK.md`](docs/RUNBOOK.md) | Actions during server failures |
| [`ROADMAP.md`](ROADMAP.md) | Tasks and their state |
| [`docs/HISTORY.md`](docs/HISTORY.md) | Chronology: which options there were, what was chosen and why |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Log of architectural decisions |
| [`PROGRESS.md`](PROGRESS.md) | Progress log |
| `openapi.yaml` | API schema, generated by `python manage.py spectacular` |

---

## What is not done yet

An honest list, so there are no surprises:

- the company details in the footer and legal documents are not filled in;
- the rights to Copart/IAAI lot photos are not clarified;
- online payment is disabled: there are no prices for paid services, so checkout rejects any payment;
- the privacy policy, terms and the mailing consent text must be checked by a lawyer;
- import of an ad by link is disabled until the lawyer's answer;
- auction fees and delivery are not yet confirmed by the broker; the result is always marked as approximate;
- the partner who carries out the import is not specified: without it the request form does not accept contacts;
- the site is not yet deployed to a public server;
- the outdated use of `cars/` remains in the project.

The current list is in [`ROADMAP.md`](ROADMAP.md).
