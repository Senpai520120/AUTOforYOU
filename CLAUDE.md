# AUTOforYOU — Project conventions

## Stack
Python 3.12, Django 6.x, DRF, SimpleJWT, Pillow, PostgreSQL (sqlite3 in dev), CORS Headers.

## App structure
| App        | Responsibility                                      |
|------------|------------------------------------------------------|
| `users`    | CustomUser, JWT authentication                       |
| `vehicles` | Vehicle model (canonical), VehicleImage          |
| `pricing`  | Tariff reference data, calculator service, Calculation|
| `listings` | Listing (ad on the marketplace)                 |
| `cars`     | Legacy Car/CarImage (legacy, kept temporarily)  |
| `local_listings` | Ads from private sellers in Ukraine                |
| `shipments`  | Delivery/container tracking                    |
| `integrations` | External APIs (registries, notifications), throttling      |
| `payments`   | Payments (LiqPay)                                     |
| `telegram_bot` | Telegram bot and channels                              |
| `instagram` | Auto-posting of private sellers' ads to Instagram (5.6), disabled by default |
| `messaging`  | Buyer–seller dialogs                          |
| `notifications` | Notifications to the user                          |
| `favorites`  | Favorites                                            |
| `site_settings` | Personal data owner details, contacts, legal documents (singleton) |
| `saved_searches` | Saved searches                               |
| `reports`    | Reports on ads                                 |
| `deals`      | Deals                                               |
| `task_ledger` | Record of failed Celery tasks (`FailedTask`), read-only in the admin |
| `content` | Texts «Як працює пригон» and FAQ (`ImportStep`, `FaqItem`), edited in the admin |
| `landings` | SEO pages «Пригон [модель] з США»: `ModelLandingPage`, calculation via the calculator (`landings/services.py`), publication only with a calculation |
| `metrics` | Daily counters without personal data (`DailyMetric`, `record_metric`) |
| `audit` | Audit log |
| `leads` | Import requests (`public_id`, statuses, anti-spam, attribution) |
| `feedback` | Messages from the "Contacts" form (`ContactMessage`, personal data: read only in the admin) |
| `services` | Catalog of masters (`ProProfile`, moderation, phone disclosure), flag `SERVICES_ENABLED` |

`core` — the project (settings, celery); in `INSTALLED_APPS` only for the sake of management commands (`monitoring_test`), no models. The base class for network tasks with retries — `core.tasks.ResilientTask` (`base=ResilientTask`).

## Principles

### 1. Service layer
Business logic — in `pricing/calculator.py`, not in views and not in models.
The calculator is a pure deterministic function with no DB access.

### 2. Money
- Only `Decimal`, never `float`.
- Every amount knows its currency (a `currency` field next to `amount`).
- The exchange rate is fixed as a snapshot at the moment of calculation.

### 3. Tariffs are data
All rates are stored in editable admin models with `valid_from`/`valid_to` fields.
No hardcoded rates in views or in calculator.py.
Each `Calculation` stores a frozen JSON snapshot of the inputs and the applied rates.

### 4. Custom User model
`AUTH_USER_MODEL = 'users.CustomUser'`. Always use `settings.AUTH_USER_MODEL` in ForeignKey.

### 5. Always a working state
Every commit works: migrations are created, the tests of the affected app are green. What to run and when — "Post-code check".

### 6. Incremental commits
Clear commit messages after each logical step.

## Autonomy and results
Owner's decision 2026-12-22: in this project the agent works on its own, without approval of the plan and intermediate steps.
- The benchmark is the end result for the site's user, not the letter of the request. Before the code, state what should work at the end and how to check it; for tasks from `docs/tasks/` these are the "Goal" and checks sections.
- For a fork with a reasonable default option, decide yourself and state the choice and the reason in the report.
- Stop and ask if: data is deleted or changed irreversibly; a key, a price, or legal text is needed; the question is marked as an owner's decision; access rights, payments or personal data protection are being weakened; tests are red after two attempts.
- Clean code: repeat neighbouring patterns and reuse what exists; names say what they mean; a function does one thing; no dead code, duplicates or abstractions "for the future"; a comment explains "why". Incidental refactoring of someone else's code — as a separate task.
- Before "done", check the diff against each point of the goal and provide evidence: the command and its result. What is not verified — say so.

## Post-code check
Check what you changed, and once. Repeating without changes in the code shows nothing new.

| What changed | Before commit | Once at the end of the task |
|---|---|---|
| Documentation, agent instructions | nothing | nothing |
| Backend | tests of the affected app | full `scripts/test-backend.sh`; if the API changed — also `openapi.yaml` |
| Frontend | `npx tsc --noEmit`; if `lib/` changed — `npm run test:unit` | `npm run build` and Playwright specs of the changed screens |
| CI, Docker, scripts | the changed script or step itself, if it can be run | the rest will be checked by CI |

- Order at the end: check the diff against the goal → `security-reviewer`, if it is needed → fixes → full run. Not the other way round, otherwise the run would have to be repeated.
- After a fix, rerun the failed test and the tests of its app. Repeat the full run only if the fix touched shared code (`core/`, models, settings).
- ruff, eslint, `check`, migrations and tsc are run by the commit and push hooks: do not repeat them manually. There are no hooks (cloud session) — run them once before push.
- Start `runserver` only if settings, routes or startup changed and the tests do not cover it.
- No environment for checking (Docker, `.venv`) — one attempt, then write in the report what is left for CI.

## Roles and rights
- `role` — only a label. Registration always gives `buyer`; the `role` field in the request is ignored.
- `dealer` — only `is_verified_dealer=True` (set by `approve_application`, not manually in the admin).
- `broker`, `moderator`, `admin` are assigned only by the administrator (actions «Призначити…» in the user admin).
- `is_staff` — only access to Django Admin. Moderation — `user.has_perm('local_listings.moderate_locallisting')` (groups «Модератори», «Адміністратори»).
- Helpers and classes: `users/permissions.py` (`IsBroker`, `IsBrokerOrAdmin`, `IsModerator`, `IsAdminRole`), `user.is_broker/is_moderator/is_admin_role`.
- `DEFAULT_PERMISSION_CLASSES = IsAuthenticated`: a public view has an explicit `AllowAny`. Test audit: `core/tests.py`.
- SSO (Keycloak, `OIDC_ENABLED`): `users/oidc.py` + `users/oidc_views.py`, link `OidcIdentity` (sub). Binding by email — only with `email_verified`, privileged users — only via `link_oidc_user`, does not create users. Dev: `docker-compose.sso.yml` after the Users & Roles stack (README, "Sign-in via SSO").

## Naming
- Models: CamelCase, singular (`Vehicle`, `Listing`, `Calculation`).
- URL: kebab-case (`/api/v1/vehicles/`, `/api/v1/pricing/calculate/`).
- Money fields: `{name}_usd` / `{name}_uah` / `{name}_eur` — currency suffix.

## Important: Ukrainian customs clearance
Excise and pension contribution rates are stored in the DB (models `CustomsExciseRate`, `PensionFundBracket`)
with default placeholder values. They are marked `# CHECK against the current legislation`.
The calculator result always returns the flag `is_estimate: true`.
## Testing — rules
- Backend tests: `scripts/test-backend.ps1` / `.sh` or `DATABASE_URL= REDIS_URL= .venv/Scripts/python.exe manage.py test`. The environment is only `.venv/`.
- No test goes to the network: providers are mocked, the safeguard `core/test_runner.py` fails a test on any external connection. A new provider key — immediately into the zeroing block `if _TESTING:` in `core/settings.py`.
- Test data — from `tests/factories.py`. Do not create new local `_make_user` helpers.
- Tests that read tariffs through the cache inherit from `tests.base.CleanCacheTestCase`, the seed — in `setUpTestData`.
- One expected response code per assert. No `assertIn(status, (200, 400))` and no `if results:` before a check. `assertRaisesMessage` instead of `assertRaises(msg=)`.
- Each new/fixed test is checked by mutation: break the code — the test is red — revert.
- For each endpoint with personal data — tests for 401 (anonymous) and 403/404 (someone else's), brief §3.
- For functions without UI — Django tests with mocks of external APIs (brief §5 item 3).
- Mutations (cosmic-ray): `bash scripts/mutation.sh <config>`, configs — `mutation/*.toml` (calculator, security_settings, LiqPay client and callback, payments, access/login blocking, SSO, deals, anti-spam, submission rights). `MUTATION_WORKERS=N` — in parallel (copies outside the repo), in CI — `mutation.yml` weekly. Tests against survivors — `tests_mutation_survivors.py`/`tests_*_mutation.py` next to the module. Empty and paired mutants are filtered by `scripts/mutation_skip_noise.py`; the remaining equivalent one (second line of defence) — list it in the PR; rewrite the line only if it is simpler and does not touch money/rights.
- Frontend logic (`frontend/lib`, `api/client.ts`): fast Vitest tests next to the module (`npm run test:unit` from `frontend/`, ~10 s), the network — via `lib/testing/api.ts`, hooks — `lib/testing/hook.tsx`. Mutations — Stryker on GitHub: `gh workflow run mutation.yml -f module=frontend` (~10 min); one file locally — `npm run test:mutation -- --mutate lib/phone.ts` (a comma-separated list, without `{}`). Do not cover labels and styling with tests for the sake of the percentage.
- SonarQube locally (container `sonarqube`, :9000): `SONAR_TOKEN=… bash scripts/sonar.sh`, surviving mutants — via `scripts/mutation_to_sonar.py`.
- pre-commit/pre-push hooks are installed (`requirements-dev.txt`, `.pre-commit-config.yaml`, `scripts/hooks/`): ruff, check, migrations, LF, eslint, tsc.
- Agents do not use `--no-verify`: if a hook fails, fix the cause.

## E2E (Playwright) — rules
- The run is one command from the root (including from a git worktree): `bash scripts/e2e-run.sh [specs and Playwright flags]` (PowerShell: `scripts\e2e-run.ps1`). The script itself stops the dev stack (project `autoforyou`, without `-v`), brings up the e2e stack, does FLUSHALL and seed, takes `.env.e2e`/`node_modules` from the main copy, and always cleans up after itself. Do not repeat the steps below manually.
- Run only from `frontend/`.
- Stack: `docker compose -p autoforyou-e2e --env-file .env.e2e -f docker-compose.yml -f docker-compose.e2e.yml up -d --build` (env from `.env.e2e`; the production `.env` is not picked up; template `.env.e2e.example`), then `docker compose -p autoforyou-e2e exec -T redis redis-cli FLUSHALL` (resetting throttling), then `... exec -T backend python manage.py e2e_seed`. The site — `http://localhost` (nginx), not `:3000`. The dev stack occupies the same port 80 — stop it before the run.
- The owner's standing permission (2026-10-13), no need to ask: for e2e — `docker compose down` of the dev stack **without `-v`**, bring up the e2e stack, after the run `bash scripts/e2e-cleanup.sh` (removes the e2e stack with its volumes and cleans dangling/outdated images — mandatory after every run, otherwise the disk fills up) and `docker compose up -d --scale bot=0` for the dev stack back. The whole cycle in one command — `bash scripts/e2e-run.sh <spec>`. The dev stack volumes (`-v`) are never to be touched.
- Import `test` — from `e2e/fixtures`. Roles — via `storageState` (`e2e/.auth/<role>.json`). New users — only `…@e2e.test`, test records — with the prefix `[E2E]`.
- Negative checks — via the absence of a network request (`helpers/network.ts`) and `validity.*`, not an instant "element is absent". Compare errors by text, not by CSS class.
- `fill()` on `input[type=number]` with a non-numeric value throws an exception — type from the keyboard.
- Mobile tests — `@mobile`, cross-browser — `@smoke`. A test that does not work — `test.fixme('<ID> → <task>')`, not a silently green test.
- For new and changed tests (old ones are deliberately not rewritten):
  - The locator — as a person sees it: `getByRole` with a name, `getByLabel`, `getByText`; if unsuitable — `getByTestId`; CSS — as a last resort.
  - Do not use `.first()`/`.last()`/`.nth()` to get rid of "multiple elements found": refine the locator (`exact: true`, search within a block).
  - The check waits by itself: `await expect(locator).toHaveText(…)`, not `expect(await locator.innerText())`; if there is no ready one — `expect.poll`.
  - Repeated locators and steps — in `e2e/pages` (page, header) or `e2e/helpers` (actions, data).
  - A number with meaning — a name: shared timeouts in `helpers/timeouts.ts`, the others — a constant with the reason next to the test.
- `frontend/e2e/test-1.spec.ts` is not to be renamed (owner's decision).

## Known pitfalls
- Generate `openapi.yaml` only against PostgreSQL (`DATABASE_URL=postgresql://… python manage.py spectacular --file openapi.yaml`): on SQLite the int boundaries differ, and CI fails.
- Next pre-renders pages during `npm run build`, when the backend is unavailable. For pages with data — `export const dynamic = 'force-dynamic'`.
- Move TextChoices to module level: the body of `class Meta` does not see the model's nested classes.
- Tests with real aiogram `Update` — `addCleanup(Update.event_type.fget.cache_clear)`, otherwise segfault 139 in CI after "OK". The safety net is in `core/test_runner.py`.
- The local `.env` is a docker template with the hosts `db`/`redis`, so tests outside Docker — with empty `DATABASE_URL` and `REDIS_URL`.
- `*.sh` — LF only (`.gitattributes`). CRLF breaks the backend container on Windows.
- Sections and features are switched on by flags from `core/modules.py`, all disabled by default. `LINK_IMPORT_ENABLED` (ad by link, 9.46) must not be enabled until the lawyer's answer.
- Downloading from an external address — only via `core/safe_download.py` (protection against access to the internal network, limits).
- `main` is technically not protected (a private repository on the free plan): a push there would go through, so only via PR.
- `docs/HISTORY.md` — which options there were, what was decided and why. When a new owner's decision is accepted — add a line there.
- `ARCHITECTURE.md`, `AUDIT.md`, `docs/audit/`, `docs/archive/` — history, not a description of the current code.
- `main` in Actions may be red because of the deploy job without SSH secrets (12-Q2), while the checks are green — do not confuse them.
- `cars/` — legacy, do not touch without the owner's decision.

## Stage 11 (spec 2026-11-21)
Catalog of import from the USA/Europe, parsers and freshness checks, publication to the channel, site+bot subscriptions, redesign — `docs/SPEC_IMPORT_CATALOG_2026-11.md`, tasks 11.1–11.15 in `ROADMAP.md`, research on design resources — `docs/design/research/`. Do not start the parsers before 11.1 (owner's and lawyer's decision on the sources: Copart/IAAI ToS, photo rights).

## Stage 12 (AEO, 2026-11-22)
Visibility for search engines and AI agents — tasks 12.1–12.6 in `ROADMAP.md`. The main rule: structured data (JSON-LD, `llms.txt`) — without personal data (seller, phone, EDRPOU code, VIN only if it is public). The policy for AI bots in `robots.ts` (12.3) and the fate of Swagger `/api/docs/` (12.5) — owner's decisions, do not change them without these.

## Definition of "done"
See `docs/BRIEF.md` §5.

## Agents and models
Agents are in .claude/agents/. The main session plans and makes decisions; it hands to agents what splits into independent pieces:
- code-scout (Haiku) — broad search across many files, to get path:lines. Pointwise search the main session does itself. Do not read whole files in the main session.
- test-runner (Haiku) — full run, build, Playwright. Tests of one app with `| tail -40` the main session runs itself. Do not pull long output into the main context.
- implementer (Sonnet) — carrying out a regular task from docs/tasks/.
- security-reviewer (Opus) — mandatory check after stage-1 tasks, task 4.1 and any changes to payments, access rights or personal data. "Critical" and "important" findings are fixed before the task is closed.
- task-writer (Sonnet) — creating and editing task files.
- parity-auditor (Sonnet) — comparison with the standard `docs/MARKETPLACE_STANDARD.md`; the initial comparison is closed (reports in docs/audit/), call only on explicit request.

Models (owner's decision 2026-12-29, replaces 2026-12-11):
- Opus 5.6 — only the orchestrator (main session): plans, makes decisions, hands out the work, checks the results. It does not write code and does not run broad searches itself.
- Sonnet 5.6 — all code: implementer, task-writer.
- Haiku — search and research (code-scout, web search), runs and builds (test-runner).
- Exception: security-reviewer stays on Opus, it checks and changes nothing.

## Token economy
- One session — one task. After the task: commit → /clear.
- The volume of checks — the "Post-code check" table; the full run — via test-runner.
- Do not re-read files already read in the session. Read fragments, not whole files.
- Do not redo an agent's work again in the main session.
## Interface
- Before a new screen, look at how the same task was solved by 2–3 successful sites. Take the technique, not the look, texts or pictures; user convenience decides.
- Menu sections always have visible text. Only an icon may be used for favorites, messages, profile and search.

## Agent tools
- **Context7** (MCP, `.mcp.json`): for code with external libraries (Django, DRF, React, Celery, etc.; for Next.js — `frontend/AGENTS.md`, and Context7 — if there is no `node_modules`) first pull up-to-date documentation via context7, taking into account the version from `requirements.txt` / `frontend/package.json`.
- **Modern Web Guidance** (skill `.claude/skills/modern-web-guidance`): mandatory for tasks on HTML/CSS/client-side JS in `frontend/`. If the skill is absent (cloud session) — report it and rely on `docs/design/DESIGN_SYSTEM.md`. Do not apply to the backend (Django, SQL, Docker, CI).
