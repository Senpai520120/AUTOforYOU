# 21. Security and personal data — summary of section 3 of the brief

Phase C of the audit. Sources: the reports `01…13` (the sections "Check against BRIEF.md", "Security and personal data", "Result"),
`STATUS.md` (runs) and a spot check of the code on `finish-site @ d4cbfab`. The code was not changed.

Spot-checked against the code:
- the bot token in `.claude/settings.local.json:58` (the value is not given), the file was first added by commit `a61a8c5` of 2026-06-17, the token itself appeared in it in commit `a47169c` of 2026-07-26;
- `DEFAULT_PERMISSION_CLASSES = AllowAny` (`core/settings.py:223-224`);
- `CSRF_TRUSTED_ORIGINS`, `NUM_PROXIES`, `LOGGING`, `SENTRY` are absent in `core/settings.py` (grep is empty);
- nginx listens only on `:80` (`nginx/nginx.conf:10`), TLS and HSTS are commented out (`nginx/nginx.conf:56-61`);
- Postgres is exposed only on `127.0.0.1:5433` (`docker-compose.yml:8`);
- there are no calls of `getexif`/`ImageOps`/`exif` in the Python code, there are no mentions of `captcha`/`turnstile`/`recaptcha` in `.py`/`.tsx`.

Status legend: **done** — the requirement of the brief is closed by code; **partial** — part of the mechanism exists or there are exceptions;
**no** — there is no mechanism or it contradicts the brief.

## 1. Requirements of section 3 — status

| # | Requirement of brief §3 | Status | Evidence (file:line) | Finding IDs |
|---|---|---|---|---|
| **Tokens** |||||
| 1 | JWT not in `localStorage`; httpOnly + Secure + SameSite cookie | no | tokens in the response body `users/urls.py:27-28`; DRF accepts only Bearer `core/settings.py:220-222`; the frontend writes to localStorage `frontend/lib/auth-context.tsx:29-30,60-61,88-89`, `frontend/api/client.ts:4,13,22,71`; the cookie page fixes this `frontend/app/cookies/page.tsx:87-110` | 01-S1, 08-S1, 09-S1, 10-S2, 11-S5 |
| 2 | CSRF protection with cookie authentication | no | `CsrfViewMiddleware` exists (`core/settings.py:88`), but with Bearer it does not work; `CSRF_TRUSTED_ORIGINS` is not set; there is no `X-CSRFToken` on the frontend (`frontend/api/client.ts:23-27`) | 08-S3, 01-S1 |
| 3 | Next.js SSR keeps working (after the move to cookies) | partial | SSR is anonymous now, with a whitelist of query parameters (`frontend/lib/server-api.ts:14-29`), so there is no private SSR; the B2B lot via SSR gives 404, because SSR does not know the user (09-Q2) | 09-Q2, 08-S7 |
| **Registration** |||||
| 4 | Email confirmation | no | the field `is_email_verified` exists (`users/models.py:40-41`), it is not set or checked anywhere | 01-S4, 08-S4 |
| 5 | Consent to personal data processing | done | `users/serializers.py:11,27-30,35-36` (the mark `agreed_to_terms_at`, `users/models.py:38`); the dealer request `users/serializers.py:76,82-89`; e2e `frontend/e2e/register.spec.ts` | — |
| 6 | Captcha or an equivalent protection against bots | no | grep `captcha|turnstile|recaptcha` in `.py`/`.tsx` is empty; `RegisterView` `users/views.py:40-44` | 01-S5, 08-S4 |
| **Passwords** |||||
| 7 | Standard Django hashing | done | `CustomUser` on `AbstractUser`, `create_user`/`set_password` (`users/serializers.py:33-37`) | — |
| 8 | Complexity validators | done | `AUTH_PASSWORD_VALIDATORS` `core/settings.py:130-135`, a call in `users/serializers.py:9`. Remark: the messages are in Russian with the Ukrainian UI (`core/settings.py:137`, 01-C14) | 01-C14 |
| 9 | Password reset by email, one-time link, with an expiry | no | no endpoints (`users/urls.py:25-40`), no page (`frontend/app/login/page.tsx:49-51`) | 01-S3, 08-S5 |
| 10 | Password change in the cabinet | no | `UserProfileSerializer` without a password `users/serializers.py:43-46`; there is no section in `/me` `frontend/app/me/page.tsx:17-28` | 01-S3, 08-S5 |
| 11 | Revocation of all sessions on password change | no | `LogoutView` revokes one refresh `users/views.py:28-37`; the frontend `logout()` does not call it `frontend/lib/auth-context.tsx:28-33`; a ban does not revoke the refresh `users/admin.py:9-22` | 01-S3, 08-S2, 08-S5, 01-S12 |
| **Brute-force protection** |||||
| 12 | Limit of sign-in attempts by IP | partial | only the general `anon` 60/hour for the whole API (`core/settings.py:214,229-235`); the IP is spoofed via `X-Forwarded-For` — `NUM_PROXIES` is not set, nginx appends XFF (`nginx/nginx.conf:34,46`); there is no `limit_req` in nginx | 01-S2, 12-S9, 12-S10 |
| 13 | Limit of attempts by account | no | there is no counter of failures by email; `token/` is the standard `TokenObtainPairView` (`users/urls.py:27`) | 01-S2 |
| 14 | Temporary lock-out | no | there is no mechanism; the admin `/admin/` has no limit (`core/urls.py:12`) | 01-S2, 01-S16 |
| **Access to data** |||||
| 15 | Phone, email, requests are visible only to the owner; the broker/admin — by role | partial | the profile is only one's own (`users/views.py:52-57`), the C2C phone via a separate endpoint with a limit (`local_listings/views.py:364-378`). But the counterparty's email in deals/chat/`listing-buyers` (`deals/serializers.py:13-17`, `messaging/serializers.py:9-12`, `deals/views.py:91-107`); all `is_staff` see import dialogs (`messaging/views.py:62-65`); there are no requests to the broker at all (02-Q1) | 06-S5, 10-S3, 13-S1, 06-S9, 02-S6 |
| 16 | A 401/403 test for another user on each endpoint with personal data | partial | exists for profile, logout, dealers/apply (`tests/test_e2e.py:100-146`), dialogs; of 36 endpoints 9 have no tests, 12 partially (`13_tests.md`) | 13-S1, 13-S2, 13-S3, 13-S4, 13-S5, 13-S7 |
| 17 | No leaks through lists | partial | `/api/v1/vehicles/` AllowAny `fields='__all__'` — the VINs of wholesale/container cars (`vehicles/views.py:11-23`, `vehicles/serializers.py:12-17`); favorites reveal non-public ads (`favorites/views.py:31-38`) | 04-S2, 13-S5, 05-S7 |
| 18 | No leaks through serializers | partial | `owner_name` = the local part of the email (`local_listings/serializers.py:92-95`); `raw`/`owners` of Opendatabot to all signed-in users (`integrations/providers.py:236-238`); `seller`/`calculation` id in the public `ListingSerializer` (`listings/serializers.py:17-19`) | 05-S3, 10-S1, 03-S2, 04-S5, 09-S4 |
| 19 | No leaks through error messages | no | `str(exc)` to the client: the calculator (`pricing/views.py:279-280`), Opendatabot together with the API key in the URL (`integrations/providers.py:209-219`, `integrations/views.py:173-183`), NHTSA (`integrations/providers.py:85-86`), logout (`users/views.py:31-36`), LiqPay callback (`payments/views.py:149,162`); registration reveals the existence of an email (`users/serializers.py:20-22`) | 03-S1, 02-S1, 09-S5, 03-S6, 01-S13, 06-S13, 01-S11 |
| 20 | No leaks through the sitemap | done | `frontend/app/sitemap.ts:30-57` — only public URLs, without personal data (checked in 11) | — |
| 21 | No leaks through SSR HTML | partial | the phone does not get into SSR (10); but `owner_name` with a part of the email is rendered in SSR (`frontend/components/.../LocalListingDetail.tsx:145`), and the `seller`/`calculation` ids are in the RSC payload (`frontend/app/listings/[id]/page.tsx:73`) | 05-S3, 10-S1, 09-S4 |
| **Rights of the data subject** |||||
| 22 | Account deletion | no | `ProfileView` is only Retrieve/Update (`users/views.py:52-57`); deleting a user in the admin cascades and erases the data of the other side (`deals/models.py:20,26,64`, `messaging/models.py:16,64`) | 01-S6, 08-S6, 11-S2, 06-S11 |
| 23 | Export of one's own data | no | there is no endpoint (`users/urls.py:25-40`), while the policy promises it (`frontend/app/privacy/page.tsx:67-78`) | 01-S6, 08-S6, 11-S2 |
| 24 | Privacy policy and cookies, a verified link | partial | the pages exist, the link with registration/footer works (11). There are no details of the owner of personal data (`frontend/app/privacy/page.tsx:18-22`), the list of data does not match the models, there are no third parties and cross-border transfer, no retention period, no right to complain to the Ombudsman; the cookie page describes localStorage | 11-S1, 11-S3, 11-S4, 11-S5, 11-S6, 11-S7 |
| **File uploads** |||||
| 25 | Type check | partial | C2C photos — only the `content_type` from the client, without Pillow (`local_listings/views.py:251,292,303-307`); `VehicleImage`/`TrackingEvent` — without a check (`vehicles/models.py:42`, `shipments/models.py:87`); `upload_lot_photos` — the type by Content-Type (`integrations/management/commands/upload_lot_photos.py:59-71`) | 05-S1, 04-S4, 03-S5, 13-S8 |
| 26 | Size check | partial | C2C: the limit `LOCAL_LISTING_PHOTO_MAX_SIZE_MB` (`local_listings/views.py:279-280`); photos of cars and tracking — without a limit; `upload_lot_photos` reads the response entirely into memory | 04-S4, 03-S5, 13-S8 |
| 27 | Removal of EXIF geodata | no | there is not a single call of `getexif`/`ImageOps` in the project (grep) | 05-S2, 04-S4, 03-S5 |
| 28 | Safe file names | no | the original name and extension are kept (`local_listings/views.py:303-307`, `local_listings/models.py:203`); `/media/` without `nosniff` (`nginx/nginx.conf:24-27`) | 05-S1, 04-S4, 12-S7 |
| **Infrastructure** |||||
| 29 | Secrets only in `.env` | no | **a real Telegram bot token in a tracked file** `.claude/settings.local.json:58`; an insecure `SECRET_KEY` fallback in the code (`core/settings.py:27`); `.dockerignore` lets `.claude/`, `dump.sql`, `pgdata/` into the image (`Dockerfile.backend:25`, `.dockerignore:1-20`) | 12-S1, 01-S10, 01-C8, 12-S4 |
| 30 | HTTPS | no | nginx only `listen 80` (`nginx/nginx.conf:10`), TLS is commented out (`:56-60`); Django with `DEBUG=false` redirects to https (`core/settings.py:423`) — the production scenario does not work | 12-S2 |
| 31 | HSTS | partial | Django — only with `DEBUG=false` (`core/settings.py:424-426`, preload without an owner's decision); commented out in nginx (`nginx/nginx.conf:61`); absent on the Next HTML | 01-S9, 12-S3, 01-S18 |
| 32 | Security headers (CSP and others) | partial | Django: `X_FRAME_OPTIONS`, `nosniff` only for the API (`core/settings.py:430-431`); there is no CSP anywhere; nginx adds no headers, `next.config.ts` has no `headers()` (`frontend/next.config.ts:12-36`) | 01-S9, 12-S3, 08-S9 |
| 33 | DB port not exposed outside | done | `docker-compose.yml:8` — `127.0.0.1:5433:5432`; Redis is not exposed (`docker-compose.yml:26-28`, without a password — 12-S12) | 12-S12 (des.) |
| 34 | Postgres backups | no | no script, no service/cron; `DEPLOY_NOTES.md:7-20` describes SQLite | 12-S6 |
| 35 | Logging without personal data | no | `LOGGING` is not set; gunicorn/nginx write the full URL with the query and the IP (`docker/entrypoint.sh:32`, no `log_format`); `telegram_id` in the info log (`integrations/tasks.py:103`); there is no rotation | 12-S8, 01-S14, 03-S4, 07-S9 |
| **Roles** |||||
| 36 | Roles buyer / dealer / broker / admin | partial | buyer/dealer/admin exist (`users/models.py:25-28`), **there is no broker**; the rights in fact are given by `is_verified_dealer`/`is_staff`, and `role` is decorative (01-Q3); the B2B frontend checks `role === 'admin'` (`frontend/app/b2b/page.tsx:17`) | 01-S7, 02-S6, 06-S9, 01-Q3, 09-S2, 04-S6 |

**Total for the 36 items: done 5, partial 13, no 18.**

## 2. Cross-cutting security findings (critical and important)

Deduplicated: one problem found in several packages — one row with a list of IDs.
The desirable findings (S «desirable») are not included here, except those mentioned in brackets when merging.

| № | Level | Problem | Where (file:line) | ID | Action |
|---|---|---|---|---|---|
| 1 | **critical** | A real Telegram bot token in a tracked file in a **public** repository; the file is in the history since 2026-06-17 (commit `a61a8c5`), the token — since 2026-07-26 (commit `a47169c`), it is ignored by `.gitignore:44`, but is already tracked | `.claude/settings.local.json:58` | 12-S1 | **Owner: revoke the token in @BotFather (`/revoke`) and issue a new one — right away, before any tasks.** Then a task: `git rm --cached .claude/settings.local.json`, optionally clean the history (filter-repo) |
| 2 | critical | JWT (access + refresh for 7 days) in `localStorage`, no httpOnly cookie and no CSRF; the cookie page legally fixes this | `frontend/lib/auth-context.tsx:29-30,60-61,88-89`; `frontend/api/client.ts:4,13,22,71`; `users/urls.py:27-28`; `core/settings.py:220-222`; `frontend/app/cookies/page.tsx:87-110` | 01-S1, 08-S1, 08-S3, 09-S1, 10-S2, 11-S5 | Cookie authentication + CSRF, SSR with `credentials`, update the cookie page |
| 3 | critical | No limit of sign-in attempts by account and no temporary lock-out; by IP — only the general anon 60/hour | `core/settings.py:214,229-235`; `users/urls.py:27` | 01-S2 (01-S16 des.) | A scoped throttle on auth + a counter of failures by email with a lock-out |
| 4 | critical | No HTTPS: nginx only `:80`; Django with `DEBUG=false` redirects to https; behind a load balancer — an endless redirect (`X-Forwarded-Proto $scheme`) | `nginx/nginx.conf:10,35,54-61`; `core/settings.py:423,429` | 12-S2 | Server on 443 + Let's Encrypt, redirect 80→443 |
| 5 | critical | Any signed-in user creates an imported `Listing` for any `vehicle` (wholesale, `status`, someone else's `calculation`) without moderation, and it goes straight to the official Telegram channel | `listings/views.py:84-86`; `listings/serializers.py:34-45`; `telegram_bot/signals.py:5-13` | 04-S1, 07-S1, 02-S5 (des.), 13-S12 (des.) | Restrict to admin/broker, moderation before publication |
| 6 | critical | The Opendatabot API key leaks to the user and into the DB cache through the text of an httpx exception (the key in the query) | `integrations/providers.py:209,212-219`; `integrations/views.py:173-183` | 03-S1 | A common error text, masking in the log, the key in a header |
| 7 | critical | C2C photo upload: the type only by the client's `content_type`, the original name/extension → stored XSS via `/media/` (no `nosniff`/CSP) | `local_listings/views.py:251,292,303-307`; `local_listings/models.py:203`; `nginx/nginx.conf:24-27` | 05-S1, 12-S7 (des.) | Pillow `verify()` + re-saving, a uuid name, `nosniff` on `/media/` |
| 8 | critical | EXIF/GPS is not removed from any photos; car/tracking photos have no size limit and keep original names; `upload_lot_photos` downloads any URL without a limit and a check; tracking photos are public | `local_listings/views.py:301-310`; `vehicles/models.py:42`; `shipments/models.py:87`; `integrations/management/commands/upload_lot_photos.py:59-71` | 05-S2, 04-S4, 03-S5, 13-S8 | A common image validator (format, size from `.env`, no EXIF, uuid name), private delivery of tracking photos |
| 9 | critical | With an empty `LIQPAY_PRIVATE_KEY` (default) the callback signature = `sha1(data)` — anyone can turn a payment into completed | `payments/liqpay_client.py:44-46,98-103`; `core/settings.py:302` | 06-S1 | Without a key the callback and checkout return 503 «not configured» |
| 10 | critical | The common checkout: the amount, `purpose` and someone else's `listing_id` come from the client; a payment of 0.01 changes the status of any `Listing` (issue #24); the tests fix this behavior | `payments/serializers.py:24-26,41-48`; `payments/views.py:74-97`; `payments/models.py:76-79`; `payments/tests.py:30-35` | 06-S2, 13-S6 | The server price from the admin, ownership check; until then disable the endpoint |
| 11 | critical | The counterparty's email (and full name) is disclosed in deals, chat, notifications (incl. Telegram) and `listing-buyers`; `listing-buyers` has not a single test | `deals/serializers.py:13-17`; `messaging/serializers.py:9-12`; `deals/views.py:91-107`; `deals/services.py:57`; `frontend/app/me/deals/page.tsx:102`; `frontend/api/deals.ts:23-26` | 06-S5, 10-S3, 13-S1, 08-S11 (des.) | Give the id + display name; 401/403 tests |
| 12 | critical | The rights of the data subject (deletion, export) are declared in the policy, there is no mechanism on the backend or in the UI | `users/views.py:52-57`; `users/urls.py:26-40`; `frontend/app/me/page.tsx:17-28`; `frontend/app/privacy/page.tsx:67-78` | 01-S6, 08-S6, 11-S2, 06-S11 (des.) | `DELETE /auth/profile/` (anonymization + revocation of tokens), `GET /auth/me/export/`, buttons in `/me` |
| 13 | critical | The owner of personal data is not specified (legal entity, «ЄДРПОУ», address) — art. 12 of the Law «Про захист персональних даних»; issue #10 | `frontend/app/privacy/page.tsx:18-22`; `frontend/app/rules/page.tsx:110`; `frontend/app/terms/page.tsx:78-81`; `frontend/components/layout/Footer.tsx:9-10` | 11-S1 | A requisites model in the admin; **the data — the owner's decision** (see 22_CONFIG, section `д`) |
| 14 | important | There is no password reset, password change and revocation of all sessions | `users/urls.py:25-40`; `frontend/app/login/page.tsx:49-51`; `frontend/app/me/page.tsx:17-28` | 01-S3, 08-S5 | password-reset (one-time token, expiry from `.env`), password-change with a blacklist of all refresh tokens |
| 15 | important | Logout on the frontend does not revoke the refresh (the logout endpoint is not called) | `frontend/lib/auth-context.tsx:28-33`; `users/urls.py:29` | 08-S2 (01-S12, 01-S13 des.) | Call logout / clear the cookie on the server |
| 16 | important | The email is not confirmed — one can register with someone else's address | `users/models.py:40-41`; `users/serializers.py:33-37`; `frontend/app/register/page.tsx:24-28` | 01-S4, 08-S4 (01-S11 des.) | A letter with a signed link, restrictions until confirmation |
| 17 | important | No captcha/anti-bot at registration, sign-in, dealer request | `users/views.py:40-44`; `users/urls.py:27` | 01-S5, 08-S4 | Turnstile/hCaptcha through an adapter with a demo mode, the key in `.env` |
| 18 | important | No broker role: requests/dialogs are available to all `is_staff`, «broker by role» is impossible; `role` is decorative | `users/models.py:25-28`; `core/settings.py:272`; `messaging/views.py:62-65`; `messaging/services.py:157-161` | 01-S7, 02-S6, 06-S9 | `Role.BROKER` by a migration + `IsBroker` |
| 19 | important | `DEFAULT_PERMISSION_CLASSES = AllowAny` — any new view is public by default | `core/settings.py:223-224` | 01-S8 | By default `IsAuthenticated`, public ones — explicitly |
| 20 | important | No CSP and security headers on HTML pages; HSTS only in Django with `DEBUG=false`, commented out in nginx | `nginx/nginx.conf:9-62`; `frontend/next.config.ts:12-36`; `core/settings.py:418-431` | 01-S9, 12-S3, 08-S9 (des.), 01-S18 (des.) | `add_header ... always` in nginx or `headers()` in Next, CSP from `.env` |
| 21 | important | `DEBUG=true` in `.env` on production disables all SECURE_* and enables the known SECRET_KEY from the repository | `core/settings.py:25-27,419`; `docker-compose.yml:36` | 01-S10, 01-C8 | No fallback in the repo; a check at startup for DEBUG + non-localhost hosts |
| 22 | important | The exception text (`str(exc)`) in the 500 response of the calculator and further in the UI | `pricing/views.py:279-280`; `frontend/app/calculator/page.tsx:47` | 02-S1, 09-S5 (des.), 03-S6 (des.), 06-S13 (des.) | A common message, details in the log |
| 23 | important | An anonymous `POST /pricing/calculate/` writes a `Calculation` on each call, without a separate throttle and cleanup | `pricing/views.py:144,328-336` | 02-S2 | Scope `expensive`, cleanup of anonymous calculations |
| 24 | important | The raw Opendatabot response (`raw`, `owners`) — possibly personal data of third parties — is given to all signed-in users and stored indefinitely | `integrations/providers.py:236-238`; `integrations/views.py:183` | 03-S2 | A whitelist of fields, TTL |
| 25 | important | VIN/number without regex → substitution of the path/query of the request to the external API; a long number → 500 | `integrations/views.py:45-47,96-101,146-158`; `integrations/providers.py:80,203-205` | 03-S3 (05-S8 des.) | Regex for VIN/number, URL escaping |
| 26 | important | The public `/api/v1/vehicles/` gives the VIN, lots, damage of all cars (wholesale, in containers) bypassing B2B | `vehicles/views.py:11-23`; `vehicles/serializers.py:12-17` | 04-S2, 13-S5 | Limit the selection or close; a leak test |
| 27 | important | The legacy `/api/calculate/` is public, hardcoded rates, `float`, without `is_estimate` (owner's decision — do not touch) | `cars/views.py:26-54`; `core/urls.py:34` | 04-S3 | At minimum a disable flag or `is_estimate: true` |
| 28 | important | `owner_name` = the local part of the email in the public list, details and SSR HTML | `local_listings/serializers.py:92-95`; `LocalListingDetail.tsx:145` | 05-S3, 10-S1 | A neutral display name |
| 29 | important | Bypass of moderation: editing an expired ad + payment of RENEW makes the ad active at once | `local_listings/serializers.py:259-266`; `payments/views.py:33-38` | 05-S4 (05-S9 des.) | Editing a non-active ad → pending |
| 30 | important | A hard deletion of an ad cascades and erases deals, reviews and complaints | `local_listings/views.py:146-148`; `deals/models.py:12-15`; `reports/models.py:26-31` | 05-S5 | Soft deletion |
| 31 | important | Showing the phone is not logged; mass collection of numbers cannot be detected | `local_listings/views.py:364-378`; `core/settings.py:238` | 05-S6 | A view log without the number + a daily limit |
| 32 | important | Favorites accept any ad (pending/rejected/hidden) and reveal its data | `favorites/views.py:31-38`; `favorites/serializers.py:25-67` | 05-S7 | Only `status=active` |
| 33 | important | The LiqPay callback does not check `amount`/`currency`/`action` against `Payment` | `payments/views.py:154-179` | 06-S3 | A check, otherwise failed + log |
| 34 | important | The LiqPay status `sandbox` is counted as a payment in production mode too | `payments/liqpay_client.py:111` | 06-S4 | Accept only with `LIQPAY_SANDBOX=true` |
| 35 | important | Replies in a dialog have no separate anti-spam limit | `messaging/views.py:35-36,100`; `core/settings.py:215,237` | 06-S6 | A `messages` throttle on POST |
| 36 | important | `result_url`/`server_url` are set by the client — open redirect and diversion of the callback | `payments/serializers.py:33-34`; `payments/views.py:80-81` | 06-S7 | Build on the server from `SITE_URL` |
| 37 | important | Race and repeated application of the effect in the callback; a reversed one does not roll back | `payments/views.py:158-179` | 06-S8 | `select_for_update`, flag `applied_at` |
| 38 | important | Wholesale lots with an urgent buyout, with an empty B2B channel, go to the public channel (leak of B2B prices) | `telegram_bot/tasks.py:45-49` | 07-S2 | Without a B2B channel do not publish wholesale |
| 39 | important | Data in Telegram posts without `html.escape` → broken sending, 500 in the webhook, markup substitution | `telegram_bot/handlers.py:75,95-100`; `telegram_bot/tasks.py:58-63` | 07-S3 | `html.escape()` |
| 40 | important | The B2B frontend checks access by a self-chosen `role === 'admin'`, not by `is_staff`/`is_verified_dealer` | `frontend/app/b2b/page.tsx:17` | 09-S2 (04-S6 des.) | Check by flags |
| 41 | important | Copart/IAAI photos are proxied, cached and go to og:image without attribution (issue #11) | `frontend/components/listings/ListingCard.tsx:22`; `ListingDetail.tsx:20,52`; `frontend/app/listings/[id]/page.tsx:40-41`; `frontend/next.config.ts:31-33` | 09-S3 | **Owner's decision #11**, then a flag «show auction photos» |
| 42 | important | The policy does not match the actual data (correspondence, deals, complaints, phone, dealer request…; «views» are not collected) | `frontend/app/privacy/page.tsx:26-33` | 11-S3 | Rewrite §2 by models |
| 43 | important | The recipients are not named (LiqPay, SMTP, VIN providers, S3, Telegram) and neither is the cross-border transfer | `frontend/app/privacy/page.tsx:55-64` | 11-S4 | Supplement §5 |
| 44 | important | There is no retention period and no right to complain to the Ombudsman of the Verkhovna Rada | `frontend/app/privacy/page.tsx:67-78,85` | 11-S6 | The period from settings, an item about the Ombudsman |
| 45 | important | `COPY . .` bakes `.claude/` (with the token), `pgdata/`, `dump.sql` into the image | `Dockerfile.backend:25`; `.dockerignore:1-20` | 12-S4 | Extend `.dockerignore` |
| 46 | important | All containers run as root | `Dockerfile.backend:13-33`; `Dockerfile.frontend:24-34` | 12-S5 | `USER app` / `USER node` |
| 47 | important | There are no Postgres backups | `docker-compose.yml:4-23`; `DEPLOY_NOTES.md:7-20,146-149` | 12-S6 | `pg_dump -Fc` on a schedule, rotation, an external copy, a restore test |
| 48 | important | Logs with personal data (URL with query, IP, `telegram_id`) and without rotation; `LOGGING` is not set | `docker/entrypoint.sh:32`; `nginx/nginx.conf`; `docker-compose.yml`; `integrations/tasks.py:103` | 12-S8, 01-S14 (des.), 03-S4 (des.), 07-S9 (des.) | `log_format` without `$args`, json-file rotation, a personal-data filter |
| 49 | important | Throttling is bypassed by spoofing `X-Forwarded-For` (`NUM_PROXIES` is not set) | `nginx/nginx.conf:34,46`; `core/settings.py:219-240` | 12-S9 (12-S10 des.) | `NUM_PROXIES: 1`, `X-Forwarded-For $remote_addr` |
| 50 | important | There is no error monitoring (Sentry/GlitchTip) | `requirements.txt:1-25`; `core/settings.py` | 12-S13 | `SENTRY_DSN` from `.env`, `send_default_pii=False` |
| 51 | important | There are no 401/isolation tests on `me/*`, `dealers/application`, confirm/cancel/review of deals, `notifications/mark-read`, someone else's saved search, `telegram/link` | `users/urls.py:32-35,40`; `deals/tests.py:236-321`; `telegram_bot/views.py:47-60` | 13-S2, 13-S3, 13-S4 | A test for each endpoint: anonymous 401, someone else's 403/404 |
| 52 | important | There is not a single test for the requirements of §3 (the functions are absent) | — | 13-S7 | Write together with stage 1 |
| 53 | important | Tests go to paid APIs if the key is in the local `.env` (only Telegram is zeroed) | `integrations/tests.py:452-462,582-585`; `tests/test_e2e.py:555-567`; `core/settings.py:14,406-407` | 13-S9, 13-C1 | Mock the providers / zero the keys in `_testing` |

In total: **53 unique problems** (13 critical, 40 important), consolidated from 76 S-finding IDs of the level «critical»/«important» across 13 packages (plus the desirable IDs merged into the rows during consolidation).

## 3. What the owner should do immediately (not a task for Claude)

1. Revoke the Telegram bot token in @BotFather (`/revoke`), issue a new one and put it only in `.env` on the server (12-S1).
2. Decide whether to clean the git history of the file `.claude/settings.local.json` (after the token is revoked this is no longer a blocker).
3. Decisions on #10 (the legal entity's details — the owner of personal data) and #11 (rights to auction photos) — see `22_CONFIG.md`, section `д`.
