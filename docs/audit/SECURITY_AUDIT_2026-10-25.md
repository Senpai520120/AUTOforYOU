# Security and defects audit — 2026-10-25

Branch `finish-site`. Method: review of the uncommitted diff (task 3.4a) + 5 parallel checks by `security-reviewer` across the application's areas.
Levels: **critical** — fix before release; **important** — before closing the current stage; **minor** — to the backlog.

## Summary

Total **78** findings: **4 critical**, **30 important**, **44 minor**.

| Section | Area | Crit. | Important | Minor |
|---|---|---|---|---|
| A | Uncommitted changes of 3.4a | 0 | 7 | 8 |
| B | Ads, favorites, searches, reports | 0 | 6 | 9 |
| C | Frontend, dependencies, infrastructure, CI | 2 | 5 | 6 |
| D | Accounts, authentication, settings | 0 | 2 | 7 |
| E | Messages, calculator, seeds | 0 | 4 | 8 |
| F | Payments, deals, integrations, bot | 2 | 6 | 6 |

### Fix order (first things first)

1. **C2** — reissue the Telegram bot token in @BotFather (owner's action, 2 minutes).
2. **F1 + F2** — close payments: empty LiqPay key → 503; price and listing only from the server. Until this is done, the checkout endpoint is behind a flag.
3. **C1** — update `next` ≥ 16.4.3 (RCE in `/_next/image`).
4. **C3–C5** — raise Pillow, PyJWT, Django, DRF.
5. **B1, B2, B3** — moderation bypasses and leak of hidden ads via favorites.
6. **D1** — revoke sessions on password change in the admin.
7. **E1, E2** — seeds at container start (demo rate on top of the real one, resurrection of deleted rates).
8. **A1–A7** — before the commit of task 3.4a.

### Mapping "finding ID → task" (all 78)

Task files — `docs/tasks/`, numbers and order — `ROADMAP.md` (block "Urgent fixes from the audit"). "New" — the task was created from this audit; "addition" — the finding was added in a section "Supplemented by the audit…" to an existing file.

| ID | Task | Type |
|---|---|---|
| A1–A15 | 3.4 (3.4a), section "Mandatory fixes of 3.4a before closing" | addition |
| B1, B2, B10, B11 | 4.3 (4.3a), section "Supplemented by the audit…" | addition |
| B3, B4, B5, B7, B12 | 4.4, section "Supplemented by the audit…" | addition |
| B6 | 2.17 (hotfix, WAVE-1) + 4.4 (full validation) | new + addition |
| B8, B9 | 4.13 | new |
| B13 | 3.3 (blocks `LOTS_ENABLED=true`) | addition |
| B14 | 6.7 (done; outdated) + check in 4.4 and 4.13 | addition |
| B15 | 4.3 (tests B1, B2, B10, B11) + 4.4 (tests B3–B6) | addition |
| C1, C3, C4, C5 | 1.16 (C5: pip-audit/npm audit in CI — 7.5) | new |
| C2 | owner's action: `docs/LAUNCH_CHECKLIST.md`, section 0 (link to this audit); optional history scan — 7.5 | checklist |
| C6, C8, C9, C12, C13 | 7.3 | addition |
| C7, C10 | 7.1 | addition |
| C11 | 7.5 | addition |
| D1–D9 | 1.17 | new |
| E1, E2 | 1.18 | new |
| E3, E4, E5, E6, E7, E12 | 4.7 | addition |
| E8 | 2.10 (blocks `SHIPMENTS_ENABLED=true`) | addition |
| E9, E10, E11 | 2.17 | new |
| F1, F2, F3, F4, F5, F6, F12 (LiqPay), F14 | 1.15 (first in the queue; link with 4.1 — section in file 4.1) | new |
| F7, F13 | 4.6 | addition |
| F8 | 3.2 (blocks Opendatabot and `VIN_REPORTS_ENABLED=true`) | addition |
| F9, F10, F12 (Telegram) | 5.5 | new |
| F11 | 5.2 | addition |

Recount: A 15 + B 15 + C 13 + D 9 + E 12 + F 14 = 78. No findings were left unassigned.

## A. Uncommitted changes of task 3.4a (mail, NBU, Outbox)

The tests of the affected apps are green (368 OK), `ruff` and `makemigrations --check` are clean — the findings below are not caught by the tests.

| # | Level | Where | Issue | Fix |
|---|---|---|---|---|
| A1 | important | `pricing/views.py:134` | `exchange_rate_info` is inserted between `@extend_schema(...)` and `class CalculateView` — the decorator moved onto the function, the calculator lost its OpenAPI description; the CI check "openapi.yaml is up to date" will fail, and regeneration will wipe the documentation. | Move the function above the decorator (better into `calculator.py`), regenerate the schema against Postgres. |
| A2 | important | `integrations/email.py:79` | `EMAIL_MODE=real` + smtp without `EMAIL_HOST` (and dummy/locmem/filebased) = «Налаштовано»; the letters fail in the worker. The test `test_email_smtp_without_host_not_configured` was switched to `auto` instead of fixing the code. | Check the host for smtp and in real mode; locmem — only in tests. |
| A3 | important | `integrations/tasks.py:12` | `send_email_task` inherits `retry_backoff=True` (1 s) and 3 retries — all attempts take ~7 s; a one-minute SMTP failure = loss of password reset letters. | `retry_backoff≈60`, more retries. |
| A4 | important | `pricing/tasks.py:15` | `autoretry_for=(URLError, RatesUnavailable)` does not catch `TimeoutError`/`RemoteDisconnected` — the day's rate does not load, the command fails with a traceback. | Use `integrations.base.RETRYABLE_EXCEPTIONS` in the task and the command. |
| A5 | important | `.env.docker.example:100` | `DEFAULT_FROM_EMAIL=noreply@localhost`; `is_placeholder` counts neither it nor `noreply@your-domain.example` as a placeholder — the status is green, the letters go to spam (return to 01-C3). | Empty value in the template + domain check in `EmailProvider._from_ok`. |
| A6 | important | `integrations/email.py:102` | Demo mode prints the whole letter to stdout (bypassing PiiScrubFilter) and stores the body in `OutboxMessage` — working password reset links in the logs = account takeover by whoever reads the logs. | Mask the links in demo; demo with `DEBUG=False` — Error, not Warning. |
| A7 | important | `integrations/admin.py:88` | The buttons «Оновити курс НБУ» and «Надіслати тестовий лист» are protected only by `view_integrationhealth`; `update_or_create` overwrites the owner's manual rate. | A separate permission (`pricing.change_exchangerate` / `integrations.run_checks`) or superuser. |
| A8 | minor | `users/views.py:252` | When email is not configured, registration answers 201, the frontend shows «ми надіслали лист», but no letter exists. | Return `email_sent` in the 201 response (does not reveal account existence). |
| A9 | minor | `integrations/email.py:114` | The worker silently returns `skipped` with INFO when "not configured" — no `record_error`, no FailedTask (the web/worker environment mismatch is not visible). | `record_error('email', …)` + WARNING. |
| A10 | minor | `core/settings.py:491` | `NBU_API_URL=` (empty variable) → empty URL → `ValueError`, while the status says «Налаштовано». | `os.environ.get(...) or default`. |
| A11 | minor | `pricing/views.py:139` | The staleness of the rate is computed only for USD/UAH; an old USD/EUR does not give `exchange_rate_stale`. | Take the oldest of the two dates. |
| A12 | minor | `pricing/nbu.py:60` | `fetch_and_save_rates` reports «оновлено» based on the received rates, not the saved ones; saving without a transaction → mixed dates. | `transaction.atomic()` + return only the changed rows. |
| A13 | minor | `pricing/views.py:134` | Violation of CLAUDE.md: rate business logic in views, duplicates `selection_is_demo` from `calculator.py`. | Move to `calculator.py`. |
| A14 | minor | `integrations/email.py:55` | `_redact` duplicates `core.logging_filters.scrub` and is weaker than it (`%40`, phones). | `scrub(mask_secrets(text))`. |
| A15 | minor | `integrations/tests_email.py:263` | `test_smtp_error_shown_without_recipient` and `tests_rates_provider::test_failure_is_shown_without_secrets` have no `assertNotIn` — the mutation does not turn red; there are no tests for A2 and A4. | Add the checks, run with mutation. |

## B. Ads, favorites, searches, reports

All findings were reproduced by a trial test (`scratchpad/audit/test_audit_zone.py`, not added to the project).

| # | Level | Where | Issue | Fix |
|---|---|---|---|---|
| B1 | important | `local_listings/serializers.py:282-290`, `payments/views.py:31-37` | **Moderation bypass via renewal:** editing an `expired` ad does not send it back to moderation, and RENEW moves `expired → active` — unchecked spam gets published. | A substantial edit of a non-active ad (except sold/hidden) → `pending`; or RENEW → active only without edits after `moderated_at`. |
| B2 | important | `local_listings/views.py:263-304` | Photos added/deleted/changed (is_primary) in an `active` ad do not go to moderation — photo substitution after approval. | A photo change in `active` → `pending`. |
| B3 | important | `favorites/views.py:44-56` | **Leak of hidden ads:** someone else's `pending/rejected/hidden` ad can be added to favorites by brute-forcing ids, and the favorites list shows make, price, photo (the card itself gives 404). The same for wholesale Listing with LOTS_ENABLED. | Check visibility before `get_or_create` (otherwise 404); filter invisible ones in the serializer. |
| B4 | important | `favorites/views.py:44-56,82-88` | `listing_id='abc'` or a nonexistent one → 500 (IntegrityError, `FavoriteSerializer(None)`). | Validation via the serializer, 400/404. |
| B5 | important | `saved_searches/serializers.py:6-10`, `saved_searches/tasks.py:30,72-97` | `filters` are not validated: `[1,2]` or `{"year_min":"abc"}` are accepted, and the daily mailing fails for **all** users. No limit on the number of searches or on JSON size. | A schema for filters, a limit of N per user, try/except per search in the task. |
| B6 | important | `local_listings/filters.py:42-51` | `?price_min=abc` → 500 on the public catalogue (ValueError is caught, but ValidationError is raised). | `Decimal()` with catching `InvalidOperation` / catch ValidationError. |
| B7 | minor | `saved_searches/tasks.py:27-30` | The alert searches by `created_at > last_notified_at`: an ad created before the run and approved after it will never reach the alert. | Compare with `moderated_at`. |
| B8 | minor | `reports/views.py:6-8` | Reports have no own throttling and no `IsEmailVerified`; there is no `max_length` on the comment (a 200 000-character comment is accepted). | Scope `reports` (~10/hour), IsEmailVerified, max_length. |
| B9 | minor | `reports/serializers.py:6-10` | Enumeration: on someone else's `pending` the answer is 201, on a nonexistent one 400; `reported_user` accepts any id. | queryset `listing` — only ACTIVE/own; an identical response for users. |
| B10 | minor | `local_listings/views.py:412-422` | Promote does not check status: TOP/BUMP for `pending/rejected/hidden` charges money without effect. | TOP/BUMP only for ACTIVE, RENEW — ACTIVE/EXPIRED. |
| B11 | minor | `local_listings/serializers.py:292-297` | The owner moves `pending → sold/hidden`, and the ad drops out of the moderation queue. | From `pending/rejected` allow only `hidden`, or forbid until moderation. |
| B12 | minor | `favorites/views.py:21`, `saved_searches/views.py:14` | Lists without pagination and without a limit on records. | Pagination / limit. |
| B13 | minor | `listings/serializers.py:17` | `seller` (user pk) is returned publicly in the wholesale lots catalogue (module frozen for now). | Remove it or use `public_display_name`. |
| B14 | minor | `core/modules.py`, `core/middleware.py` | There is no `C2C_ENABLED` flag in the code (planned in task 6.7): `/api/v1/local/`, favorites, searches, reports are not closed by a flag. | Check against ROADMAP 6.7. |
| B15 | minor | `tests/test_authz_matrix.py:288` | No tests for B1–B6. | Add regression tests. |

**In order:** photo processing (`core/uploads.py`: type by content, byte/pixel limits, EXIF/GPS removal, uuid names, no SVG/GIF); owner rights for photos and promote (403 to someone else); mass assignment is closed; phone only via `/contact/` for ACTIVE with throttling; ordering by whitelist; N+1 closed; searches/favorites are filtered by user; legacy `cars/` is disabled by default.

## C. Frontend, dependencies, infrastructure, CI

| # | Level | Where | Issue | Fix |
|---|---|---|---|---|
| C1 | **critical** | `frontend/package.json:17` | `next` 16.2.9: `npm audit` — 1 critical + 4 high, incl. **unauthenticated RCE** in Image Optimization (AVIF/SVG, GHSA-2xp9-vwfh-vxw4, GHSA-2464-fhr4-w9xw), SSRF in the optimizer, ISR cache poisoning. `/_next/image` is exposed; the nested `sharp` 0.34.5 is also vulnerable. | `next` and `eslint-config-next` ≥ 16.4.3, rebuild the image. |
| C2 | **critical** | git history, commit `a47169c` (`.claude/settings.local.json`) | The history of `origin/main` in the public repository contains a **real Telegram bot token**. Removed from the tree in `a6e0a57`, but accessible to anyone. Gitleaks in CI does not scan the history (`ci-cd.yml:10-19`). | Reissue the token in BotFather (if not done yet); cleaning the history afterwards is not mandatory. |
| C3 | important | `requirements.txt:4` | `Pillow==12.2.0` — many known vulnerabilities (by OSV 5 critical); Pillow processes uploaded photos. | ≥ 12.3.x / 13.x, run the upload tests. |
| C4 | important | `requirements.txt:7` | `PyJWT==2.13.0` — known vulnerabilities (1 critical); SimpleJWT verifies tokens through it. | 2.15.x. |
| C5 | important | `requirements.txt:2-3` | `Django==6.0.6` (1 high), `djangorestframework==3.17.1` (3 high). | Django 6.0.8, DRF 3.18.2; pip-audit/npm audit in CI (task 7.5). |
| C6 | important | `Dockerfile.backend:25`, `.dockerignore` | `COPY . .` bakes `dump.sql` (a DB dump with PII), `pgdata/`, `private_media/`, `.env.e2e`, `.claude/`, `.coverage` into the image. | Add the exclusions from `docs/tasks/7.3-containers.md:31`. |
| C7 | important | `nginx/nginx.conf:101-111`, `frontend/next.config.ts:20-28` | No CSP, `X-Frame-Options`/`frame-ancestors`, `nosniff` on Next pages — clickjacking of `/login`, `/me`; HTTPS is commented out (`nginx.conf:113-120`). | Task 7.1. |
| C8 | minor | `Dockerfile.backend`, `Dockerfile.frontend:28-37` | Processes run as root; the frontend runtime has the whole `node_modules` with dev dependencies. | Task 7.3 (non-root, `output: 'standalone'`). |
| C9 | minor | `docker-compose.yml:35-38` | Redis without a password (closed to the outside, but reachable by any container on the network). | `REDIS_PASSWORD` (7.3/7.5). |
| C10 | minor | `nginx/nginx.conf:89` | `/admin/` is open to the internet, with only `limit_req` on login. | allow/deny by IP or VPN. |
| C11 | minor | `.github/workflows/ci-cd.yml:1-9, 246-253` | No `permissions:`; actions pinned by tags, not SHA; `appleboy/ssh-action` without `fingerprint` (server substitution). | `permissions: contents: read`, `fingerprint:`. |
| C12 | minor | `Dockerfile` (root) | Dead file: `npm install` without a lock, root, `server.js` does not exist. | Delete. |
| C13 | minor | `.env.docker.example:10-11` | Weak default DB password `autoforyou_dev_pass` (`deploy.sh` rejects it, a manual `compose up` does not). | Leave it empty. |

**In order:** JWT only in httpOnly cookie, CSRF header, no `dangerouslySetInnerHTML`/`eval`, `?next=` via `lib/safe-next.ts`, SSR does not pull extra data, `NEXT_PUBLIC_*` — only URLs; nginx: non-image media as attachment + nosniff, `/protected-media/` internal, XFF cannot be spoofed, `server_tokens off`; DB and Mailpit only on 127.0.0.1; gunicorn does not start with DEBUG; no live secrets in the current tree; `pull_request_target` is not used.

## D. Accounts, authentication, project settings

Check scripts: `scratchpad/probe.py`, `scratchpad/probe2.py` (not added to the project).

| # | Level | Where | Issue | Fix |
|---|---|---|---|---|
| D1 | important | `users/admin.py:58`, `:110` | A password change via the admin («Змінити пароль») and `manage.py changepassword` **does not revoke sessions**: `session_version` does not grow, old access/refresh tokens keep working (confirmed). A hijacked account stays with the attacker. | `change_password_form` with `revoke_all_sessions(user)` in `save()` + test. |
| D2 | important | `users/views.py:125`, `users/models.py:118` | Sign-in is case-sensitive for email, while registration and reset are not: `John.Doe@…` does not sign in as `john.doe@…` (confirmed 401). Duplicates differing only in case are possible. | `email__iexact` in `get_by_natural_key`, store in lower case, `UniqueConstraint(Lower('email'))`. |
| D3 | minor | `users/serializers.py:33` | `validate_password` without `user` → `UserAttributeSimilarityValidator` does not work: a password equal to the email is accepted (201). | Call it in `validate()` with `CustomUser(email=…)`. |
| D4 | minor | `users/views.py:255`, `:346` | Reset letters and "account already exists" are limited only by IP — from a pool of IPs one can bomb someone's mailbox and damage the domain's reputation. | Limit by HMAC hash of the address (~3/hour), the same response. |
| D5 | minor | `core/settings.py:21` | `_TESTING = 'test' in sys.argv` triggers on `celery -Q test`/`--hostname test` → in production the SECRET_KEY check, HSTS and captcha are disabled, and mail goes to locmem. | `sys.argv[1:2] == ['test']`. |
| D6 | minor | `users/admin.py:128` | `is_superuser/is_staff/groups/user_permissions` can be edited by any staff with `change_customuser` (currently this right is granted to nobody — a hidden escalation). | readonly for non-superusers. |
| D7 | minor | `users/serializers.py:44` | The phone at registration is not validated (`UA_PHONE_VALIDATOR` only in the profile). | Add the validator to `RegisterSerializer`. |
| D8 | minor | `users/services.py:35` | The check "a pending dealer application already exists" has no transaction — two parallel POSTs create two applications. | Partial `UniqueConstraint` + 409. |
| D9 | minor | `core/test_runner.py:58` | The network safeguard does not intercept `connect_ex` and `sendto` (UDP). | Wrap them with `_check_address`. |

**In order:** JWT 15 min / 7 days, rotation + blacklist, claim `sv` under `select_for_update`, session revocation on reset/password change via the API, logout-all, ban; httpOnly cookie, Secure, SameSite, CSRF; lockout with HMAC/NFKC (also in admin) + nginx `limit_req`; identical responses on registration/sign-in/reset (no enumeration); one-time tokens; `role`/`is_verified_dealer`/`is_staff` read-only; data export without PII of counterparties; SECRET_KEY/DEBUG checks; CORS without credentials when `*`; API schema only for admin; `PiiScrubFilter` everywhere; `site_settings` — a field whitelist.

## E. Messages, notifications, delivery, calculator, task ledger

| # | Level | Where | Issue | Fix |
|---|---|---|---|---|
| E1 | important | `pricing/management/commands/seed_rates.py:79-83`, `docker/entrypoint.sh:30` | The seed at every container start puts the **demo rate 41.50/0.92 for today** if the NBU rate for today is not yet loaded — after a restart before 09:00 all calculations and `Calculation` snapshots use the demo rate, although yesterday's real one exists. | Demo rate only when `ExchangeRate` is empty or `NBU_MODE=demo`. |
| E2 | important | `seed_rates.py:51,66,73,109,135`, `seed_auction_fees.py:178,198` | `get_or_create` without `valid_from` at every start: after closing an old rate and creating a new one — `MultipleObjectsReturned`; reference data is partially re-seeded; a placeholder deleted by the admin **comes back** after a restart and enters the calculation. | Seeds only on an empty database or as a manual step. |
| E3 | important | `messaging/services.py:115-120`, `messaging/views.py:106` | A broker/admin not participating in the import dialogue marks **all** messages as read on opening, including colleagues' replies to the buyer; the broker's counter is inflated. | A non-participant marks only the initiator's messages. |
| E4 | important | `messaging/views.py:56-75`, `messaging/serializers.py:72-85` | The dialogue list has no pagination; prefetch of all messages of all dialogues; N+1 in `get_other_participant`; the detail view returns the whole correspondence. A bloated dialogue (300 req/h) makes views heavy for all brokers (DoS). | Pagination, `Subquery`/`Count(filter=)` annotations, messages in portions. |
| E5 | minor | `messaging/views.py:109-127`, `services.py:102-112,184` | A reply to the dialogue does not check the ad's activity or the recipient; a notification with PII is created for a deleted account. | 403 «диалог закрыт», recipients only `is_active`. |
| E6 | minor | `messaging/services.py:67,92` | A double click on «Написати» → `IntegrityError` → 500. | Catch it and return the existing dialogue. |
| E7 | minor | `notifications/views.py:27-30` | `mark-read {"id":"abc"}` → 500. | `IntegerField` in the serializer, 400. |
| E8 | minor | `shipments/serializers.py:30`, `views.py:23-28` | A watcher of a consolidated container sees VIN, lot and photos of **someone else's** cars (`fields='__all__'`). The module is currently frozen by `SHIPMENTS_ENABLED`. | When unfrozen — only own cars. |
| E9 | minor | `pricing/models.py:84` | Overlapping ranges `bid_min..bid_max` of tiers pass `clean()`; the applied tier is decided by `pk`. | Check for overlapping ranges in `AuctionFeeTier.clean()`. |
| E10 | minor | `pricing/serializers.py:34` | `calculation_date` is not limited: a guest sees future (not yet effective) tariffs. | Range "today − N … today". |
| E11 | minor | `task_ledger/sanitize.py:17-19` | Short strings without spaces are stored openly after `scrub` (token, IBAN, VIN are not masked); currently there are no such arguments — the protection rests on agreement. | By default `<str:len>`; open — an allowlist of names. |
| E12 | minor | `messaging/tests.py`, `tests/test_authz_matrix.py:274-279` | No tests on access to import dialogues (`handles_imports`). | Add them. |

**In order:** dialogues only own (someone else's → 404), a ban on writing to yourself; no XSS in messages; notifications by `user`, limit 50; shipments rights and gating; calculator — only `Decimal`, cross-rate correct, rates from DB, snapshots immutable; 422/500 without details; full tariff grid only for broker/admin; calculator throttling; `metrics` without PII; `FailedTask` only admin read-only; `e2e_seed` protected by a flag and a password.

## F. Payments, deals, integrations, Telegram bot

Signature forgery with an empty key and the collapse of `../` in the Opendatabot URL are confirmed by script; the rest by code.

| # | Level | Where | Issue | Fix |
|---|---|---|---|---|
| F1 | **critical** | `payments/liqpay_client.py:216-222,275-285` | With an empty `LIQPAY_PRIVATE_KEY` (default, while LiqPay is not connected) the signature = `base64(sha1(data))` — **anyone can forge the callback**: `promote` → `order_id` → anonymous callback `status=success` → TOP/RENEW for free. `LIQPAY_MODE` is applied nowhere. | Empty/placeholder key → checkout and callback 503, `decode_callback` raises an exception; test. |
| F2 | **critical** | `payments/views.py:66-115`, `payments/models.py:377-380` | Amount, currency, `listing_id`, `purpose` come from the client, the owner is not checked; `unlock_listing()` moves **someone else's** Listing to `in_stock` (a 0.01 payment in sandbox, or a forgery from F1). | Price and listing — from the server, owner/role check; close by a flag until the pricing is done. |
| F3 | important | `payments/views.py:158-179` | Callback without `atomic`/`select_for_update`; the transition from COMPLETED back is allowed — a double success extends TOP twice. | `select_for_update` by `order_id`; COMPLETED — a final status. |
| F4 | important | `payments/views.py:154-175` | `amount`/`currency`/`action` from the callback are not compared with `Payment`. | On a mismatch do not complete, warning. |
| F5 | important | `payments/serializers.py:421-422` | `server_url`/`result_url` are set by the client — signed callbacks go to the attacker (replay material), open redirect. | Build from `SITE_URL` on the server. |
| F6 | important | `core/settings.py:406` | `LIQPAY_SANDBOX` defaults to `true`, status `sandbox` → `completed` — in production with a forgotten variable tariffs are paid with a test card. | When `not DEBUG` — `false` or `ImproperlyConfigured`. |
| F7 | important | `deals/services.py:187-203` | Several deals can be confirmed on one ad (the SOLD status is not checked) — inflating the seller's badge and reviews with fake accounts. | confirm only if there is no other CONFIRMED and not SOLD, `select_for_update`. |
| F8 | important | `integrations/providers.py:233-241,272` | `vin`/`plate` go into the Opendatabot path without `quote`: `?plate=../../X` → an arbitrary endpoint with **our apikey**; the response (`raw`, `owners`) is cached and given to any authorized user. The module is frozen by `VIN_REPORTS_ENABLED`. | `quote(..., safe='')`, regex validation, do not return `raw`/`owners`. |
| F9 | minor | `telegram_bot/handlers.py:239-243` | Linking one Telegram account to a second account → `IntegrityError` → webhook 500 → Telegram repeats the update; race on the token. | `atomic` + `select_for_update`, a clear response. |
| F10 | minor | `integrations/tasks.py:64-121` | `TelegramNetworkError`/`TelegramRetryAfter` are not in `RETRYABLE_EXCEPTIONS` — notifications are lost on a network failure. | Send via `telegram_bot/sender.send_message`, `base=ResilientTask`. |
| F11 | minor | `telegram_bot/tasks.py:104-117` | `self.retry()` inside `asyncio.run` is swallowed by `except Exception`; `time.sleep(3)` holds the worker. | Re-raise `Retry`; `rate_limit` instead of sleep. |
| F12 | minor | `payments/liqpay_client.py:281`, `telegram_bot/views.py:88` | The signature and the secret are compared with `!=` (timing). | `hmac.compare_digest`. |
| F13 | minor | `deals/services.py:216-225` | `cancel_deal`/`confirm_deal` without a lock — CANCELLED for a sold ad. | `select_for_update`. |
| F14 | minor | `local_listings/tests.py:894`, `tests/test_e2e.py:252` | No tests for an empty key, someone else's `listing_id`, amount mismatch, rollback from COMPLETED, parallel callback. The bot token item (see C2) in `docs/LAUNCH_CHECKLIST.md:691` is not checked. | Add tests; tick the item after `/revoke`. |

**In order:** the Telegram webhook is closed with 503 on an empty secret; IDOR in deals is closed (404), `DealUserSerializer` has no email; `IsAdminRole` on lot import; secret masking in `record_error`; httpx timeouts; `expensive` throttling for VIN; `csrf_exempt` only on the callback and the webhook; money in `Decimal`.
