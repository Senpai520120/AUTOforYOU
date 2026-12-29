# E2E test cases

A review of all Playwright autotests: what is checked, which type each belongs to, and what is not covered.

As of 2026-12-27 — about 870 tests in 152 files `frontend/e2e/*.spec.ts`. The first files are described in detail; for the rest, the purpose is written in the tests themselves.

Backend tests (Django) are not included here — they are described in [`BACKEND_TESTS.md`](BACKEND_TESTS.md).

---

## How to run

With one command from the repository root:

```powershell
scripts\e2e-run.ps1 lead.spec.ts        # Windows; without arguments — all tests
```

```bash
bash scripts/e2e-run.sh lead.spec.ts    # Git Bash, Linux
```

The script itself stops the dev stack (data stays), starts a separate e2e stack, resets the limits, creates the data, runs the tests and cleans up after itself. Do not change the project files while the images are being built.

The commands below are for an already running stack and **only from `frontend/`**.

Running from the repository root will not work: there is neither `node_modules` nor a config, and `npx` will pull another version of Playwright from the registry. The runner and the library will be different instances, and the run will fail with `Playwright Test did not expect test.describe() to be called here`. A sign of the error is paths like `frontend\e2e\catalog.spec.ts` in the output instead of `catalog.spec.ts:16:7`.

| Command | What it does |
|---|---|
| `npx playwright test` | Full run |
| `npm run test:e2e:ui` | UI mode: test tree, watch, trace on the fly |
| `npm run test:e2e:headed` | With a visible browser |
| `npm run test:e2e:debug` | Inspector with step-by-step execution and Pick locator |
| `npm run test:e2e:report` | Open the HTML report of the last run |
| `npm run test:e2e:codegen` | Record actions into code |
| `npx playwright test -g "text"` | Only tests whose name contains the text |
| `npx playwright show-trace <path to trace.zip>` | Trace Viewer: timeline, DOM at each step, network, console |

Video, trace and screenshot are written **only for failed** tests — `retain-on-failure` in the config. Green runs have no artifacts.

---

## E2E: roles, fixtures, `@e2e.test`, `@smoke`/`@mobile`, `fixme` (tasks 0.4 and 0.5)

A separate stack: env only from `.env.e2e`, the production `.env` does not get into the containers (override `docker-compose.e2e.yml`, `!override` replaces `env_file` for `backend`, `bot`, `celery_worker`, `celery_beat`; `--env-file .env.e2e` also substitutes `${VAR}` in `docker-compose.yml`).

The file `.env.e2e` is created once from `.env.e2e.example`: it is not committed, keys are not to be entered into it, only `E2E_PASSWORD` is needed. Starting the stack, `FLUSHALL`, `e2e_seed` and cleanup are done by `scripts/e2e-run.sh`.

- **No `.env.e2e`** — Compose stops with "couldn't find env file … .env.e2e"; there is no fallback `.env`. Fix: `cp .env.e2e.example .env.e2e`.
- **The 429 trap.** Login and the calculator calculation are limited by throttling in Redis. Several runs in a row on one stack hit 429. A fresh stack or `redis-cli FLUSHALL` on the e2e stack (project `autoforyou-e2e`, not the production Redis!) — and everything is green again.
- **Isolation check:** put a non-empty `TELEGRAM_BOT_TOKEN` into the production `.env`, start the stack with the override, `docker compose -p autoforyou-e2e exec -T backend printenv TELEGRAM_BOT_TOKEN` — empty (the same for `bot`, `celery_worker`). If `!override` is removed, only the keys from the production `.env` get into the containers (for example `COMPOSE_PROJECT_NAME`). The CI job `e2e` does this check itself with a fake token.

- **Projects:** `setup` (waits for `/` and `/api/v1/pricing/rates/` to return 200, up to 180 s; logs in 4 roles), `chromium` (everything except `@mobile`), `mobile-chrome` (Pixel 7) and `mobile-safari` (iPhone 13) — only `@mobile`, `firefox` — only `@smoke`.
- **Roles:** `buyer`, `seller`, `dealer`, `staff` (`<role>@e2e.test`, password from `E2E_PASSWORD`). `storageState` is written to `frontend/e2e/.auth/<role>.json` (in `.gitignore`).
- **Fixtures** (`e2e/fixtures.ts`): `api(role)` — API context with a token; `uniqueEmail` — `e2e-<ts>-<worker>@e2e.test`; `asRole(role)` — path to storageState. In a spec: `test.use({ storageState: storageStatePath('buyer') })`.
- **Tags:** `@smoke` in the describe name — public checks (they also run in firefox); `@mobile` — mobile scenarios.
- **Registration** in tests — only on `@e2e.test`; cleanup: `manage.py e2e_cleanup`.

Manual checks of bypass:
1. Wrong password: `$env:E2E_PASSWORD="wrong"; npx playwright test --project=setup` — `login buyer` fails with the message «неправильний E2E_PASSWORD або не виконано e2e_seed» (wrong E2E_PASSWORD or e2e_seed not run).
2. Allow list: `$env:E2E_BASE_URL="https://example.com"; npx playwright test --list` — error «не в білому списку» (not on the allow list); with `E2E_ALLOW_REMOTE=1` the config loads (only for `@smoke`).

---

## Scenarios of task 0.5 (authorized, cabinet, cookie, mobile)

Data — from `e2e_seed`, password — from `E2E_PASSWORD`. The cookie banner in all specs except `cookie-banner.spec.ts` is suppressed through `addInitScript`.

| File | Scenarios (success / error or bypass) |
|---|---|
| `auth.spec.ts` | 23-P1: correct password → `/me`, «Вийти» (Log out), email; wrong → «Невірний email або пароль» (wrong email or password), `/login`, no tokens. 23-P3: after «Вийти» `/me` → `/login`, no tokens |
| `private-pages.spec.ts` | 23-P2: a guest on 7 closed pages → `/login`; buyer opens the same without redirect (first wait for «Вийти» in the header, otherwise the URL check is falsely green) |
| `cabinet.spec.ts` | 23-P5: seller sees the active and pending `[E2E]`; buyer sees the dialog and the container; `/me/favorites`, `/deals`, `/notifications` without `pageerror` |
| `register-flow.spec.ts` | 23-P6: registration → `/login?registered=1` → login → `/me`; duplicate `buyer@e2e.test` → the text is checked against the body of the server response |
| `cookie-banner.spec.ts` | 23-P7: banner on the first visit; «Лише необхідні» (Only necessary) / «Прийняти всі» (Accept all) are remembered (check after reload — on `/cookies`, because the banner is not rendered before hydration); changing the choice; «Відкликати згоду» (Withdraw consent) brings the banner back; before consent there are no third-party requests (host compared without port, images excluded) |
| `mobile.spec.ts` (`@mobile`) | `/`, `/listings`, `/ua`, `/calculator` with h1; calculation; buyer login → `/me`; wrong password → message |

## C2C: scenario 3 and 23-P28…P40 (task 4.8)

One stack mode: `C2C_ENABLED=true`, `C2C_PUBLIC_POSTING_ENABLED=true`, `PAYMENTS_ENABLED=true` (values from `.env.e2e.example`). Running only C2C from the root: `bash scripts/e2e-run.sh c2c-`.

End-to-end run — `c2c-full-cycle.spec.ts`: a fresh ad passes all steps, the steps depend on each other (serial).

| Step of scenario 3 | End-to-end test | Separate checks of the function |
|---|---|---|
| Posting with a photo, «На модерації» (On moderation), a stranger sees 404 | yes | P28, P31, P32: `c2c-listing-form`, `c2c-submission-limits`, `c2c-listing-fields`; a stranger's pending: `c2c-lifecycle` |
| Approval by the moderator (admin, `moderator@e2e.test`) | yes | Django: `local_listings` |
| Search in `/ua` by make and price, thumbnail in the card | yes | P33, P35: `c2c-search-favorites` |
| Favorites | yes | P34: `c2c-search-favorites` |
| Phone | yes, buyer | P30, guest and CAPTCHA: `c2c-phone` |
| Messaging, unread | yes | P37, P39: `c2c-messaging` |
| Deal, «Продано» (Sold), review, rating | yes | P38: `c2c-deals` |
| TOP: payment, callback, place in the catalog; someone else's amount does not give TOP | yes, second ad | P40: `c2c-promotion` |
| Renewal, «Продано поза сайтом» (Sold off site), `blocked` | no | P29: `c2c-lifecycle` |
| Reports | no | P36: `c2c-reports` |
| Guest: «Написати» (Write) → `/login` | yes | favorites and saving a search: `c2c-search-favorites` |

Phone (375 and 390 px, `@mobile`) - `c2c-mobile.spec.ts`: filters, card, messaging, form with photos, seller cabinet. Nearby: `mobile.spec.ts`, `mobile-action-bar.spec.ts`, `catalog-mobile.spec.ts`.

Not covered by this mode: `PAYMENTS_ENABLED=false` (there is a check in `c2c-promotion`, skipped on the normal stack) and closed posting (`C2C_PUBLIC_POSTING_ENABLED=false`); separate stacks are needed.

### `test.fixme` tests (deferred)

The list changes, so look at it in the code: `grep -rn "test.fixme" frontend/e2e`. The name of each one says what it is waiting for. The main reasons:

- the section is closed by a flag (task 2.8);
- a separate stack is needed: `ANTISPAM_MODE=hard`, Mailpit, empty site settings;
- there is no needed user in `e2e_seed`;
- the baseline screenshots are taken only on Linux.

---

## Tests use their own seed, not the admin data

The numbers in the tests (Copart broker fee $5000 salvage = $504, customs value $6800, etc.) are tied to placeholder values that are created by the commands `seed_rates` and `seed_auction_fees` (`pricing/management/commands/`) inside the test itself (`setUpTestData`). The test runs on an empty test DB, therefore:

- editing the tariffs in the admin (production or dev DB) does **not** break the tests — the test DB does not overlap with them;
- editing the **seed commands** (rate values in `seed_rates`, `seed_auction_fees`) **does** break the tests: the expected figures in `pricing/tests.py` and `tests/test_e2e.py::TestCalculatorAPIE2E` must be changed together with the seed;
- tests that need a non-standard tariff create the rows themselves (`TestAuctionFeeBoundary`), instead of relying on the seed.

E2E (Playwright) takes data from `e2e_seed`, not from the admin — see the section on roles above.

## Isolation

Backend tests do not depend on `.env`, do not go to the network and do not share the cache between classes: provider keys are reset, external connections fail the test, the cache is cleared (task 0.2). Details — in the "Isolation" section of [`BACKEND_TESTS.md`](BACKEND_TESTS.md). Test data is created by the factories in `tests/factories.py` (task 0.6).

---

## Summary of the first files

Below are the first 6 files with which the tests started. The number of tests in them may have changed.

| File | Tests | About |
|---|---|---|
| `home.spec.ts` | 5 | Home page |
| `test-1.spec.ts` | 5 | Site header |
| `catalog.spec.ts` | 5 | Import catalog and calculator |
| `register.spec.ts` | 5 | Registration and agreement to the terms |
| `negative.spec.ts` | 9 | Form validation |
| `ssr.spec.ts` | 4 | Server rendering and sitemap |

---

## Happy path

### Home page — `home.spec.ts`

| Test | What it checks |
|---|---|
| hero links to the calculator and the catalog | The heading is visible, the button leads to `/calculator` |
| block «Два напрямки» (Two directions) separates import and the local catalog | Two links point to `/listings` and `/ua` |
| «Як це працює» (How it works) contains four stages in order | Exactly 4 steps, each in its place |
| cost block lists the items and leads to the calculator | The 10% duty, 20% VAT and the pension fee are named; the button opens the calculator |
| footer describes both directions | «Оголошення по Україні» (Ads in Ukraine) is present, «маркетплейс авто з США» (car marketplace from the USA) is absent |

### Header — `test-1.spec.ts`

| Test | What it checks |
|---|---|
| logo leads to the home page | From `/calculator` a click on the logo returns to `/` |
| navigation leads to three main sections | `href` of «Пригін/аукціон» (Import/auction), «Авто в Україні» (Cars in Ukraine), «Калькулятор» (Calculator) |
| a guest sees login and registration | Links to `/login` and `/register` |
| transition to the Ukrainian catalog through the header | A click leads to `/ua`, the heading is in place |

### Catalog and calculator — `catalog.spec.ts`

| Test | What it checks |
|---|---|
| the catalog page responds 200 and renders the heading | The response status and `h1` |
| the form contains labeled fields and the demo banner | Fields are found **by label** (`getByLabel`), the banner is visible |
| the calculation returns the full cost breakdown | Filling in the form → all breakdown items → the total is not a dash |

### Registration — `register.spec.ts`

| Test | What it checks |
|---|---|
| the form contains fields and the consent checkbox | The email field and the checkbox; the checkbox is unchecked by default |
| the link «Умовами використання» (Terms of use) opens the terms page | A real transition to a new tab, the URL and the heading |
| the link «Політикою конфіденційності» (Privacy policy) opens the policy page | The same for `/privacy` |
| the footer contains links to legal documents | Four links inside `contentinfo` |

### Server rendering — `ssr.spec.ts`

All four run with **JavaScript disabled** — this is what a search robot sees without executing scripts.

| Test | What it checks |
|---|---|
| the Ukrainian catalog serves content without JavaScript | Heading, catalog content, absence of a skeleton |
| the import catalog serves content without JavaScript | The same for `/listings` |
| the home page serves blocks without JavaScript | Hero and both sections in the HTML |
| sitemap contains the Ukrainian catalog | `/ua`, `/listings`, `/refund` in `sitemap.xml` |

---

## Negative path

This part of the spec gets special attention — and not in vain: until recently there were almost no negative cases in the project, the suite checked only the happy path.

### Registration — `negative.spec.ts`

| Test | Incorrect input | Expected reaction | What confirms it |
|---|---|---|---|
| an invalid email is blocked by the browser | `не-email` | The form is not submitted | `validity.typeMismatch === true` |
| passwords that do not match | Different passwords | An error from the server | The text «Паролі не збігаються» (Passwords do not match) is visible |
| repeat registration with the same email | The same email a second time | Refusal | The visible text matches the text from the API response (`waitForResponse`) |
| a password that is too simple | `12345678` | Refusal by the Django validator | The visible text matches the text from the API response (`waitForResponse`) |

### Calculator — `negative.spec.ts`

| Test | Incorrect input | What confirms it |
|---|---|---|
In all cases: within 2 s there is no `POST /pricing/calculate/` (`expectNoRequest` from `helpers/network.ts`) and no result heading.

| Test | Incorrect input | What confirms it |
|---|---|---|
| negative price | `-5000` | `validity.rangeUnderflow === true` |
| non-numeric price | Letters typed on the keyboard | The field stayed empty, `validity.valueMissing === true` |
| engine volume above the limit | `99999` with `max=10000` | `validity.rangeOverflow === true` |
| model year before 1990 | `1200` with `min=1990` | `validity.rangeUnderflow === true` |
| empty form | All fields empty | `valueMissing` for the price; the volume and year have the value "0" (finding: the page turns an empty field into 0) |

### Other negative

| Test | File | What it checks |
|---|---|---|
| without consent the form is not submitted | `register.spec.ts` | Unique email; defense 1: `valueMissing` on the checkbox and within 2 s there is no `POST /auth/register/`; defense 2: after removing `required`, the page shows «Необхідно погодитися з Умовами…» (You must agree to the Terms…) and there is still no request |
| an unknown route returns 404 | `catalog.spec.ts` | Status 404 and the page «Сторінку не знайдено» (Page not found) |
| cabinet sections are not shown to a guest | `test-1.spec.ts` | No notifications, messages or «Вийти» button |

### Checking the absence of an element

| Test | File | What it checks |
|---|---|---|
| the demo banner is not shown on the catalog | `catalog.spec.ts` | `DemoBanner` renders only on `/calculator` |

---

## How to tell a real test from a falsely green one

The rule is simple: **a green run proves nothing**. Only the fact that the test turns red when the checked behavior breaks proves anything.

In this project there were already falsely green tests — three out of nine. It is useful to remember what they looked like.

**1. A locator is declared and not checked**

```ts
test('demo banner is visible on catalog page', async ({ page }) => {
  await page.goto('/listings');
  const banner = page.locator('[role="alert"]');   // declared
  await expect(page.locator('main')).toBeVisible(); // but main is checked
});
```

The test is always green. Moreover, `DemoBanner` is not rendered on `/listings` at all — there was nothing to check there.

**2. An action wrapped in a condition**

```ts
const submitBtn = page.locator('button[type="submit"]');
if (await submitBtn.count() > 0) {
  await submitBtn.click();
  await page.waitForTimeout(3000);
}
```

If the button disappears, the test stays green. Plus `waitForTimeout` instead of waiting for the result: three seconds on an empty spot.

**3. A meaningless assertion**

```ts
await expect(page.locator('text=500')).not.toBeVisible();
```

The Django and Next error page does not look like this. The check will never fire.

### Technique: checking by mutation

Before considering a test ready — break the checked behavior and make sure the test turns red.

This is how the calculator tests were checked: **one** `htmlFor` was removed from the form, the container was rebuilt, the run was done. Exactly two tests out of five turned red — those that depend on this field. The other three stayed green. After that the markup was restored.

The SSR tests were checked the same way: the catalogs were rolled back to the client version — exactly two server rendering tests turned red, the home page and the sitemap were not affected.

### Technique: confirm the cause, not only the consequence

A negative test that checks only the absence of a result stays green even when the form is broken as a whole and is not submitted at all.

```ts
await expect(page.getByRole('heading', { name: RESULT })).toHaveCount(0);   // consequence
expect(await price.evaluate((el: HTMLInputElement) => el.validity.rangeUnderflow)).toBe(true);  // cause
```

---

## What is not covered and why

| What | Why |
|---|---|
| Real LiqPay payment | Needs real keys and a public HTTPS address for the LiqPay response |
| Real emails and Telegram | The e2e stack has no keys; sending is checked by Django tests with a substitute |
| Appearance of the pages | Baseline screenshots have not been taken yet (`visual.spec.ts`) |
| Closed sections | Opened by flags from `core/modules.py`; on the e2e stack some are off |
