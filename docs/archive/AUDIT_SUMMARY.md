# AUTOforYOU audit summary

Audit of 2026-09-25/26, branch `finish-site` @ `d4cbfab`. The code was not changed.
Details: `docs/audit/` (map, 13 package reports, cross-cutting checks), the plan — `ROADMAP.md`, tasks — `docs/tasks/`.

## General picture

The site looks working, and much is done solidly: the calculator matches CLAUDE.md (a pure function, `Decimal`, tariffs with validity periods, a snapshot of the rate and of the inputs, `is_estimate`), the C2C cycle from submission to deal works, 433 Django tests are green, CI runs e2e on the full stack. But **the main business scenario of the brief does not exist**: after the calculation it is not possible to leave a request, the broker receives nothing, there is no broker role. Section 3 of the brief (security) is done about a quarter. Stage 7 (launch) has hardly started: there is no HTTPS, no backups, no monitoring, no working deploy script.

## Actual runs

| Check | Result |
|---|---|
| `python manage.py test` (via `.venv`, without Docker) | **433 tests, OK**, 325.8 s. Via the second environment `venv/` it fails on import: `No module named 'celery'` |
| `npx tsc --noEmit` | no errors |
| `npm run build` | OK, 27 pages |
| Playwright e2e | **not run**: on Windows the backend from a fresh build goes into a restart loop (`docker/entrypoint.sh` with CRLF, no `.gitattributes`, 12-Q14). In CI on Linux the e2e tests are green |

## Readiness by areas

| Area | Packages | Readiness | Main point |
|---|---|---|---|
| Accounts and security (brief §3) | 01, 08, 21 | ~35% | Of the 36 requirements of §3: 5 done, 13 partial, 18 missing. JWT in localStorage, no email confirmation, no password reset, no brute-force protection, no account deletion/export, no broker role |
| Import from the USA: calculator | 02, 09 | ~60% | The calculation core ~85%. No delivery within Ukraine and no broker services; errors in the pension-fund base and in the EV excise |
| Import from the USA: request to the broker | 02, 07, 09 | **0%** | No model, form, notification, statuses, broker cabinet |
| Import from the USA: catalog, containers, B2B | 04, 09 | ~55% | Lots only by manual import; no container notifications; a B2B lot opens as 404 |
| External integrations (brief §2) | 03 | ~40% | None of the 8 providers fully matches §2: no demo/real switch, no status in the admin |
| Listings in Ukraine (C2C) | 05, 06, 10 | ~65% | The cycle works up to the deal; LiqPay payments are vulnerable; photos are not checked for content or EXIF |
| Telegram bot | 07 | ~55% | Notifications work; no requests to the broker and no C2C publication; in production mode the webhook is removed by the polling service |
| Legal and SEO | 11 | ~55% | No owner's personal-data details (#10); data-subject rights are declared, but there is no mechanism |
| Infrastructure | 12 | ~55% | No HTTPS, backups, monitoring; `deploy.sh` does not work |
| Tests | 13, 23 | ~55% | No authorized e2e and no mobile project; 4 falsely green tests; 9 endpoints with personal data without access tests |

Findings: **21 critical, 148 important** (register — `docs/audit/24_TRACEABILITY.md`, all assigned to tasks), 173 desirable, 75 unique hard-coded items (`docs/audit/22_CONFIG.md`).

## Top 15 critical problems

| # | Problem | ID | Task |
|---|---|---|---|
| 1 | **Telegram bot token in the public repository** — `.claude/settings.local.json:58`, the token is in the git history since 2026-07-26 (commit `a47169c`). It must be revoked immediately in BotFather | 12-S1 | 1.1 |
| 2 | With an empty `LIQPAY_PRIVATE_KEY` (the default value) the callback signature can be forged, and any payment becomes `completed` | 06-S1 | 4.1 |
| 3 | The common LiqPay checkout takes the amount and a foreign `listing_id` from the client: a payment of 0.01 changes the status of any lot (#24) | 06-S2, 13-S6 | 4.1 |
| 4 | The photo type is checked only by the client's header, the file is saved with its original name — stored XSS through `/media/`; EXIF/GPS is not removed | 05-S1, 05-S2, 04-S4, 03-S5 | 1.10 |
| 5 | The Opendatabot key leaks into the JSON response and the DB cache through the httpx error text | 03-S1 | 1.1 |
| 6 | JWT (refresh token for 7 days) in localStorage, no httpOnly cookie and no CSRF | 01-S1, 08-S1, 08-S3 | 1.3, 1.4 |
| 7 | The frontend does not save the rotated refresh token and sends parallel refreshes — the user is logged out after 15–30 minutes | 08-Q1 | 1.4 |
| 8 | No limit on sign-in attempts per account and no blocking; the IP limit is bypassed by spoofing `X-Forwarded-For` | 01-S2, 12-S9 | 1.5 |
| 9 | **No request to the broker** after the calculation: no model, no form, no notification, no statuses | 02-Q1, 09-Q1, 07-Q2 | 2.1–2.4 |
| 10 | Any logged-in user creates a listing for any lot (including wholesale) without moderation, and it goes straight to the official Telegram channel | 04-S1, 07-S1 | 2.8, 5.2 |
| 11 | `listing-buyers` gives the seller the email and full names of the buyers; the counterparty's email is visible in deals, chat and notifications | 13-S1, 06-S5, 10-S3 | 1.9 |
| 12 | The rights to delete and export data are declared in the policy, there is no mechanism; the owner of personal data (details) is not specified | 11-S2, 01-S6, 11-S1 | 1.8, 1.12 |
| 13 | No HTTPS: nginx listens only on :80, while Django in production redirects to https | 12-S2 | 7.1 |
| 14 | Editing a listing erases the seller's phone | 10-Q1 | 4.2 |
| 15 | Wholesale lots from the B2B board open as 404 (the lot's SSR is anonymous) | 09-Q2 | 2.9 |

Close to the top (important): there are no Postgres backups at all (12-S6); `DEFAULT_PERMISSION_CLASSES = AllowAny` globally (01-S8); containers run as root (12-S5); `DEBUG=true` in production enables the known `SECRET_KEY` (01-S10).

## Contradictions with the brief

| Brief | As in the code | Tasks |
|---|---|---|
| §1 Main scenario: calculation → request → immediately to the broker → statuses | The scenario breaks off after the calculation (20_SCENARIOS, scenario 2: step 2 of 5) | 2.1–2.4 |
| §1 Bot: requests to the broker, publication of listings to the channel | No requests to the bot; C2C listings are not published to the channel; import ones are published without moderation | 2.2, 5.2, 5.3 |
| §2 «Всё настраивается без правки кода» (Everything is configured without code changes) | 75 items of hard-coding: reference data and calculator labels on the frontend («Пошлина 10%», «НДС 20%»), bot and notification texts, contacts, domain, photo limits | 2.6, 5.4, 4.7, 6.4 |
| §2 Adapters real/demo, one-variable switch, status in the admin | Partial ABC interfaces in 4 providers; no switch and no status in any of them | 3.1–3.4 |
| §2 Demo labels disappear automatically after the data is filled | The «демо» (demo) banner is a build flag `NEXT_PUBLIC_DEMO_MODE`, «Тестові тарифи» (Test tariffs) is hard-coded in the footer, `is_estimate` is a constant | 2.6, 6.4 |
| §3 JWT is not in localStorage | It is in localStorage; the `/cookies` page and the banner state this directly | 1.3, 1.4 |
| §3 Roles buyer / dealer / broker / admin | There is no broker role; the role is chosen at registration and gives nothing — rights are by `is_verified_dealer`/`is_staff` | 1.2 |
| §3 Email confirmation, captcha, password reset, session revocation, brute-force protection, deletion and export | None of this exists | 1.5–1.8 |
| §3 Test 401/403 for each endpoint with personal data | 9 of 36 endpoints without tests, 12 — partially | 1.11 |
| §3 Uploads: type, size, EXIF, safe names | In none of the 4 upload points | 1.10 |
| §3 Infrastructure: HTTPS, HSTS, CSP, backups, logs without personal data | No HTTPS, CSP, backups; HSTS is commented out; access logs with query strings | 7.1–7.4 |
| §4 stage 7: deployment on any VPS, monitoring | `deploy.sh` does not read `.env` and always fails; the deploy job in CI is red; no monitoring | 7.5, 7.6 |
| CLAUDE.md «Никакого хардкода ставок» (No hard-coded rates) | Legacy `cars/` publicly calculates with hard-coded rates on `float` (the owner's decision: do not touch; question Q7) | 2.8 |

## What next

1. The owner: revoke the bot token (immediately) and answer `docs/QUESTIONS.md` (Q1–Q13; each has a default option).
2. Start with stage 0 (0.1 — a reproducible environment; without it e2e does not run on Windows), then 1.1 and the rest of stage 1.
3. The order and dependencies — `ROADMAP.md`: 57 tasks, ~97 sessions.
