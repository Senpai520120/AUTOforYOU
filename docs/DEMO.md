# Demo script

The fixed order of the presentation. The point of the document is not to improvise: at a demo something always goes wrong, and a known order in advance plus prepared answers save more time than any preparation of slides.

Designed for **15 minutes** of presentation plus questions.

> The script was written in September 2026, the numbers and the order of launch were updated 2026-12-27. Go through it entirely once before the presentation.

---

## 20 minutes before the start

Everything that can break breaks exactly at this moment. Check in advance.

```powershell
# 1. Docker Desktop is running — the whale icon is in the tray
Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"

# 2. The stack is up
cd D:\pyCharm\AUTOforYOU
docker compose up -d
docker compose ps
```

Wait until `backend` and `db` show `(healthy)` — usually 20–40 seconds. Before that the site returns 502.

```powershell
# 3. The site responds
curl.exe -s -o NUL -w "%{http_code}" http://localhost/
```

It must be `200`.

```powershell
# 4. Playwright browsers are in place
cd frontend
npx playwright --version    # 1.61.1
npx playwright test --list  # Total: 33 tests in 6 files
```

```powershell
# 5. A dry run — so that the demo is fast and so that you know the result in advance
npx playwright test
```

**Open in advance in tabs:**

1. http://localhost — the site
2. https://github.com/Senpai520120/AUTOforYOU/issues — the task board
3. https://github.com/Senpai520120/AUTOforYOU/pulls?q=is%3Apr+is%3Aclosed — closed PRs
4. https://github.com/Senpai520120/AUTOforYOU/actions — the pipeline
5. The terminal in `D:\pyCharm\AUTOforYOU\frontend`

Minimize everything unnecessary. Increase the font in the terminal.

---

## Order of presentation

### 1. What this project is — 1 minute

Open http://localhost

> A car marketplace. Two directions: import from US auctions turnkey and a catalog of local ads in Ukraine. The stack — Django with DRF on the backend, Next.js on the front end, everything in Docker.

Show: home page → «Два напрямки» (Two directions) → «Як це працює» (How it works) → the calculation block with the live NBU exchange rate.

Do not go deep. This is only context.

### 2. Where I started — the audit, 2 minutes

Open `AUDIT.md` in the editor.

> The project was taken over for support. Before touching anything, I carried out an audit: inventory, a manual check of functionality, security, discrepancies between the code and the documentation.

Name three findings — briefly, without reading aloud:

- **The customs rates turned out to be correct**, although the site wrote on every page «тестовые тарифи, плейсхолдери» (test tariffs, placeholders). I checked against the law: petrol 50/100 €/l, diesel 75/150, duty 10%, VAT 20% — everything matches. The disclaimer was more pessimistic than reality.
- **There was not a single analytics tool**, while the cookie consent banner imitated a choice: both buttons wrote different values to `localStorage`, but nobody read them.
- **The catalogs were not indexed**: the data was loaded on the client, the robot saw an empty grid — while `sitemap.xml` promised it these pages.

### 3. How the work is run — 2 minutes

Open the tab with Issues.

> Each task is an Issue with a label and acceptance criteria. The branch is cut from `main` and linked to the Issue through `gh issue develop`, so the connection is visible on the board.

Open any closed PR, for example #25.

> Each PR is one topic. Inside — atomic commits: one commit — one logical change, rolled back separately with `revert`. The description says what was, what became, and what confirms it.

Show in PR #25 the block with curl before and after.

> Code gets into `main` only through a pull request with green checks. This is the team's rule: on the free plan GitHub cannot protect the branch of a private repository.

Do **not demonstrate** a direct push to `main` at the presentation: right now it would go through.

### 4. Playwright — 5 minutes, the main part

```powershell
cd D:\pyCharm\AUTOforYOU
scripts\e2e-run.ps1 home.spec.ts catalog.spec.ts negative.spec.ts
```

> We show three files out of 152. The stack takes several minutes to build, so start it in advance.

While it is running — say the main thing:

> When I took over the project, there were nine tests. Three of them **could not fail in principle**.

Open `docs/TEST_CASES.md`, the section "How to tell a real test from a falsely green one". Show the first example:

```ts
const banner = page.locator('[role="alert"]');   // declared
await expect(page.locator('main')).toBeVisible(); // but main is checked
```

> The test was called «demo banner is visible», it declared the banner locator and never checked it. Moreover, there is no banner on that page at all.

Next — the report:

```powershell
npm run test:e2e:report
```

Show the HTML report: the list of tests, steps, time.

Then the **UI mode** — the main working tool:

```powershell
npm run test:e2e:ui
```

Show: the test tree, running one test, the Locator tab, highlighting the element on the page.

Close it. Next — **codegen**:

```powershell
npm run test:e2e:codegen
```

Click around the site, show how the code is generated.

> This is a draft, not a finished test. The project has a trace of such a draft: the first line was `goto('chrome-error://chromewebdata/')` — codegen recorded the Chrome error page, because it started from an unavailable address. It had to be rewritten.

Close it.

If time remains — **trace**:

```powershell
npx playwright show-trace test-results\<folder>\trace.zip
```

> The Trace Viewer shows what happened inside the browser: the timeline, a DOM snapshot at each step, the network, the console. And post mortem — no need to restart.

A trace is written only for failed tests. If everything is green, prepare one failed run in advance — see "If something went wrong".

### 5. Mutation check — 2 minutes, the strongest point

> A green run proves nothing. The old tests were green too. Only the fact that a test turns red when the behavior breaks proves something.

Show in PR #28 the block "Mutation check":

```
x  1 the Ukrainian catalog serves content without JavaScript      <- turned red
x  2 the import catalog serves content without JavaScript         <- turned red
ok 3 the home page serves blocks without JavaScript
ok 4 sitemap contains the Ukrainian catalog
```

> I rolled the catalogs back to the client version, rebuilt the container, ran it. Exactly those two tests that depend on server rendering turned red. The others were not affected. After the check I restored the version.

### 6. The pipeline — 2 minutes

Open the Actions tab.

> When I took over the project, the tests in CI never ran once. There was no step for them at all, and `manage.py check` was ended with `|| true` — the job could not fail in principle. The pipeline was green by construction, not by result.

Open any recent run, show the three jobs:

| Job | What it does |
|---|---|
| Backend checks | ruff, system checks, migrations, about 7850 tests |
| Frontend checks | eslint, tsc, build |
| E2E tests | starts the **whole stack in docker compose** and runs Playwright against it |

> The E2E job starts the stack with `DEBUG=false`, that is, in the production configuration, not the debug one. The HTML report is saved as an artifact for 7 days.

Show the `playwright-report` artifact at the bottom of the run page.

### 7. Summary — 1 minute

| | Was | Now |
|---|---|---|
| E2E tests | 9, of which 3 could not fail | about 870 |
| Backend tests in CI | did not run | about 7850 |
| Jobs in the pipeline | 2 + deploy | 3 + deploy |

Name two closed holes:

- Any anonymous user registered with `role: "admin"` and received the B2B board and read other people's correspondence.
- The backend in Docker returned `Access-Control-Allow-Origin` to **any** site together with `Allow-Credentials: true` — a foreign page could make requests to the API on behalf of a logged-in user.

> Both were reproduced with curl and closed with regression tests.

---

## If something went wrong

| Symptom | Cause | What to do |
|---|---|---|
| The site returns 502 | The stack has not finished starting | `docker compose ps`, wait for `(healthy)` |
| `failed to connect to the docker API` | Docker Desktop is not running | Start it, wait for the whale icon |
| `did not expect test.describe() to be called here` | Running from the repository root | `cd frontend` |
| `Executable doesn't exist at ...chromium_headless_shell` | The browser version does not match Playwright | `npx playwright install chromium` |
| `ERR_CONNECTION_REFUSED at http://localhost:3000` | An old `E2E_BASE_URL` is set | `Remove-Item Env:\E2E_BASE_URL` |
| Tests are green, but a trace is needed | A trace is written only for failed tests | Prepare a failed run in advance |

**How to prepare a failed run for showing the trace.** Before the demo, temporarily break one assertion in a copy of the spec, run it, get `trace.zip`, restore it as it was. The artifact will remain in `test-results/`.

**If the network drops.** Everything except the GitHub tabs works locally. Save screenshots of the Actions page and of one PR in advance.

---

## What not to show at the demo

- Do not open `.env` — it contains the real Telegram bot token.
- Do not run `docker compose down -v` — it will wipe the volumes along with the database.
- Do not merge a PR live if CI is still running: the checks take 35–50 minutes.
- Do not promise that the calculator is ready for real deals: the customs rates are correct, but logistics and auction fees are base ones, and the broker confirms them.

---

## Questions that will be asked

**"Why so many tests?"**
About 7850 fast backend tests check the rules, about 870 E2E — what a person sees in the browser. Money, access rights and personal data are additionally checked by mutations: the code is deliberately broken, and the tests must notice it.

**"Why docker compose in CI, if there are mocks?"**
A mock checks an agreement, not the system. The E2E job starts a real Postgres, Redis, Django and Next — and catches what mocks miss: migrations, the tariff seed, the nginx configuration. Once this already worked: with `DEBUG=false` Django redirected all HTTP to HTTPS, and without the real stack this would not have surfaced.

**"Why are the tests not in one language?"**
The test names are in Ukrainian, because they describe the interface, and it is Ukrainian-language — so they are easier to check against what is visible on the screen. Comments in the code are in English, as in the rest of the project.
