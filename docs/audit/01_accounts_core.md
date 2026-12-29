# Audit: 01 «Accounts and core» (`users/`, `core/`)

## Composition

**Files of `users/`**

| File | Lines | Purpose |
|---|---|---|
| `users/models.py` | 129 | `CustomUser`, `TrustedShop`, `DealerApplication` |
| `users/serializers.py` | 100 | registration, profile, partners, dealer application |
| `users/services.py` | 74 | service for dealer applications (submit/approve/reject + email) |
| `users/views.py` | 155 | logout, register, profile, «кабинет» (cabinet), dealer application |
| `users/urls.py` | 41 | routes `auth/` and `dealers/` |
| `users/admin.py` | 99 | admin for users (ban/unban), partners, dealer applications |
| `users/apps.py` | 5 | AppConfig |
| `users/tests.py` | 397 | 38 tests |
| `users/__init__.py` | 0 | — |

Migrations (purpose only):
- `0001_initial.py` — CustomUser (email instead of username, phone, role, is_verified_dealer).
- `0002_alter_customuser_managers.py` — manager `CustomUserManager`.
- `0003_trustedshop.py` — model TrustedShop.
- `0004_dealer_application.py` — model DealerApplication.
- `0005_customuser_telegram_id.py` — field `telegram_id`.
- `0006_customuser_agreed_to_terms_at.py` — mark of consent to the terms.
- `0007_customuser_is_banned_is_email_verified.py` — `is_banned`, `is_email_verified`.
- `0008_dealerapplication_agreed_to_processing_at.py` — mark of consent to personal data processing in the dealer application.

**Files of `core/`**

| File | Lines | Purpose |
|---|---|---|
| `core/settings.py` | 431 | all settings |
| `core/urls.py` | 42 | root routing, swagger |
| `core/celery.py` | 9 | Celery application, autodiscover |
| `core/__init__.py` | 3 | export of `celery_app` |
| `core/asgi.py`, `core/wsgi.py` | 16 / 16 | standard entry points |

**Models:** `CustomUser` (`users/models.py:24-52`), `TrustedShop` (`users/models.py:55-84`), `DealerApplication` (`users/models.py:87-129`).

**Endpoints** (prefix `api/v1/auth/` — `core/urls.py:13`, `api/v1/dealers/` — `core/urls.py:32`):

| Method | Path | View | Access |
|---|---|---|---|
| POST | `/api/v1/auth/register/` | `RegisterView` (`users/views.py:40-44`) | AllowAny |
| POST | `/api/v1/auth/token/` | SimpleJWT `TokenObtainPairView` (`users/urls.py:17-19,27`) | AllowAny |
| POST | `/api/v1/auth/token/refresh/` | SimpleJWT `TokenRefreshView` (`users/urls.py:21-23,28`) | AllowAny |
| POST | `/api/v1/auth/token/logout/` | `LogoutView` (`users/views.py:25-37`) | IsAuthenticated |
| GET/PUT/PATCH | `/api/v1/auth/profile/` | `ProfileView` (`users/views.py:52-57`) | IsAuthenticated |
| GET | `/api/v1/auth/me/calculations/` | `MyCalculationsView` (`users/views.py:62-72`) | IsAuthenticated |
| GET | `/api/v1/auth/me/shipments/` | `MyShipmentsView` (`users/views.py:75-85`) | IsAuthenticated |
| GET/POST | `/api/v1/auth/me/trusted-shops/` | `TrustedShopListView` (`users/views.py:92-97`) | IsAuthenticated, own owner |
| GET/PUT/PATCH/DELETE | `/api/v1/auth/me/trusted-shops/<pk>/` | `TrustedShopDetailView` (`users/views.py:106-111`) | IsAuthenticated, own owner |
| POST | `/api/v1/dealers/apply/` | `DealerApplyView` (`users/views.py:124-138`) | IsAuthenticated |
| GET | `/api/v1/dealers/application/` | `DealerApplicationStatusView` (`users/views.py:146-155`) | IsAuthenticated |
| — | `/admin/`, `/api/schema/`, `/api/docs/`, `/api/redoc/` | `core/urls.py:12,36-38` | admin / public schema |

## Functions

| Function | State | File:lines | Comment |
|---|---|---|---|
| Registration by email | done | `users/serializers.py:8-37`, `users/views.py:40-44` | password validators, password2 check, consent |
| Consent to the terms at registration | done | `users/serializers.py:11,27-30,35-36`; `users/models.py:38` | a timestamp is stored |
| Sign-in (JWT) | partial | `users/urls.py:27` | tokens are in the response body; the frontend puts them into localStorage (`frontend/lib/auth-context.tsx:60-61,88-89`) |
| Token refresh + rotation + blacklist | done | `core/settings.py:347-353`, `users/urls.py:28` | ROTATE + BLACKLIST_AFTER_ROTATION |
| Sign-out (revoking the refresh) | partial | `users/views.py:28-37` | revokes one refresh; «sign out of all devices» is missing |
| Email confirmation | stub | `users/models.py:40-41` | the field `is_email_verified` exists, it is never set or checked (used only in `users/admin.py:35-36,44`) |
| Password reset by email | missing | — | no endpoints |
| Password change in the cabinet | missing | — | `UserProfileSerializer` contains no password (`users/serializers.py:43-46`) |
| Revoking all sessions | missing | — | no endpoint; on ban the refresh tokens are not revoked (`users/admin.py:9-22`) |
| Sign-in attempt limit | partial | `core/settings.py:229-235` | only the global anon 60/hour per IP; no per-account limit and no blocking |
| Captcha / anti-bot | missing | — | nowhere in the project |
| Account deletion | missing | — | no endpoint |
| Export of own data | missing | — | no endpoint |
| Profile (view/edit) | done | `users/serializers.py:40-58`, `users/views.py:52-57` | role/is_staff read-only |
| Roles | partial | `users/models.py:25-28` | buyer/dealer/admin; **no broker** |
| Dealer verification (application → approval) | done | `users/services.py:21-63`, `users/admin.py:65-99` | email notification, consent to personal data |
| Ban/unban | partial | `users/admin.py:9-28` | hides only `LocalListing`; does not touch imported `Listing`; duplicates `reports/admin.py:24-33` |
| Cabinet: calculations, containers, partners | done | `users/views.py:62-111` | filter by `request.user` |
| Celery + beat | done | `core/celery.py:1-9`, `core/settings.py:355-394` | 4 scheduled tasks, the task names exist |
| Security headers (HSTS, SSL redirect, secure cookie) | partial | `core/settings.py:418-431` | no CSP; HSTS in nginx is commented out (`nginx/nginx.conf:61`) |
| Logging | missing | — | `LOGGING` is not set, no personal-data filter |

## Check against BRIEF.md

**Section 3 (security):**

| Point of the brief | Status | Where |
|---|---|---|
| JWT in an httpOnly+Secure+SameSite cookie, not localStorage | **contradicts** | the backend returns tokens in the body (`users/urls.py:27-28`, `REST_FRAMEWORK` `core/settings.py:220-222` accepts only the Bearer header); the frontend stores them in localStorage `frontend/lib/auth-context.tsx:60-61,88-89` |
| CSRF protection with cookies | missing | `CsrfViewMiddleware` is present (`core/settings.py:88`), but with JWT in the header it is not applied; `CSRF_TRUSTED_ORIGINS` is not set |
| Email confirmation | missing | only the field `users/models.py:40-41` |
| Consent to data processing | matches | `users/serializers.py:27-30`, `users/serializers.py:76,82-89` |
| Captcha / bot protection | missing | — |
| Hashing + complexity validators | matches | `core/settings.py:130-135`, `users/serializers.py:9` |
| Password reset (one-time link with an expiry) | missing | — |
| Password change in the cabinet + revocation of all sessions | missing | — |
| Limiting sign-in attempts by IP **and account**, temporary blocking | missing (partly by IP) | `core/settings.py:214,229-235` |
| Phone/email visible only to the owner | matches within the package | `UserProfileSerializer` is used only in `ProfileView` (`users/views.py:53`), gives only own data. Serializers of other applications are outside the package |
| Tests 401/403 for each endpoint with personal data | partial | present for dealers/apply, logout, profile (in `tests/test_e2e.py:134`); missing for `me/calculations`, `me/shipments`, `me/trusted-shops` (foreign pk → 404), `dealers/application` without a token |
| Account deletion, data export | missing | — |
| Secrets only in .env | partial | insecure SECRET_KEY in the code as a dev fallback `core/settings.py:27` |
| HTTPS, HSTS | partial | `core/settings.py:423-426` (only when DEBUG=false) |
| CSP and other headers | missing | no CSP either in Django or in nginx |
| DB port not exposed | matches | `docker-compose.yml:8` (only 127.0.0.1) |
| Logging without personal data | missing | `LOGGING` is not set |
| Roles buyer/dealer/broker/admin | **contradicts** | no `broker` (`users/models.py:25-28`, `core/settings.py:272`) |

**Section 2 (configuration):**
- Matches: almost all parameters are read from `.env` (`core/settings.py:18-411`); LiqPay is sandbox by default (`core/settings.py:303`); Telegram does not fail without a token (`core/settings.py:399-407`).
- Missing: an «honest status not configured» for email — without `EMAIL_BACKEND` the letters silently go to the console even in production (`core/settings.py:335-338`); the sender of the letter to the dealer is hard-coded (`users/services.py:74`).
- Contradicts: the S3 storage is set with settings removed in Django 5.1 — see 01-C1.

## Security and personal data

| ID | Level | Problem | File:line | How to fix |
|---|---|---|---|---|
| 01-S1 | critical | JWT (access and refresh for 7 days) are stored in localStorage; any XSS takes the session. The brief requires an httpOnly cookie | `frontend/lib/auth-context.tsx:60-61,88-89`; `users/urls.py:27-28`; `core/settings.py:220-222` | Custom TokenObtain/Refresh/Logout views set an httpOnly+Secure+SameSite cookie; own `JWTAuthentication` reads the cookie + CSRF check; the frontend and SSR move to `credentials: 'include'` |
| 01-S2 | critical | No limit on sign-in attempts per account and no blocking; on `token/` only the general anon 60/hour per IP applies (the same as for the rest of the API) | `core/settings.py:214,229-235`; `users/urls.py:27` | A separate `ScopedRateThrottle` on token/register/refresh (for example, 5/min) + a counter of failures per email with temporary blocking (cache/django-axes) |
| 01-S3 | important | No password reset and change; no revocation of all sessions (blacklist of all `OutstandingToken` of the user) | `users/urls.py:25-36` | Password-reset endpoints (PasswordResetTokenGenerator, expiry from .env), password-change with blacklisting of all refresh tokens |
| 01-S4 | important | Email is not confirmed: `is_email_verified` is always False, it is never checked; one can register with someone else's email | `users/models.py:40-41`; `users/serializers.py:33-37` | A letter with a signed link at registration; restrict actions (listings/messages) until confirmation |
| 01-S5 | important | No captcha/anti-bot at registration, sign-in, dealer application | `users/views.py:40-44`, `users/urls.py:27` | Cloudflare Turnstile (free) through an adapter with a demo mode, key in .env |
| 01-S6 | important | No account deletion and data export (Ukrainian law on personal data protection) | — | `DELETE /auth/profile/` (anonymization + blacklist of tokens) and `GET /auth/me/export/` (JSON) |
| 01-S7 | important | The role `broker` is missing, while the clients' requests are seen by the broker by role (brief §1, §3) | `users/models.py:25-28`; `core/settings.py:272` | Add `Role.BROKER` by migration + permission class `IsBroker`, assignment only by the admin |
| 01-S8 | important | Global `DEFAULT_PERMISSION_CLASSES = AllowAny`: any new view without explicit rights becomes public | `core/settings.py:223-225` | By default `IsAuthenticated`, public views are marked `AllowAny` explicitly |
| 01-S9 | important | No CSP at all; HSTS in nginx is commented out; in Django HSTS only when DEBUG=false | `core/settings.py:418-431`; `nginx/nginx.conf:61` | CSP through nginx or django-csp (policy from .env); `SECURE_REFERRER_POLICY`, `Permissions-Policy` |
| 01-S10 | important | If `.env` has `DEBUG=true` (the comment `core/settings.py:199-202` shows that this was so in Docker), in production all SECURE_* are disabled and the SECRET_KEY known from the repository is used | `core/settings.py:25-27,419`; `docker-compose.yml:36` (backend takes DEBUG from .env) | No SECRET_KEY fallback in the repository (generate at dev start) and validate at start: DEBUG=true + non-localhost ALLOWED_HOSTS → error |
| 01-S11 | desirable | Registration reveals whether an email exists («user with this email already exists») — user enumeration | `users/serializers.py:20-22` (unique validator of the model `users/models.py:33`) | Identical response + a letter «you already have an account» (together with 01-S4) |
| 01-S12 | desirable | A ban does not revoke refresh tokens; it blocks only through the `is_active` check in JWTAuthentication (SimpleJWT 5.5.1, `authentication.py:138`). The refresh endpoint does not check `is_active` (checked by grep in `serializers.py`) — a banned user keeps getting new access tokens, although they are rejected | `users/admin.py:9-22` | On ban, blacklist all `OutstandingToken` of the user |
| 01-S13 | desirable | `LogoutView` blacklists any passed refresh without checking that it belongs to `request.user`; the SimpleJWT exception text goes to the client | `users/views.py:31-36` | Check `token['user_id'] == request.user.id`; a neutral error message |
| 01-S14 | desirable | Logging is not configured (`LOGGING` is absent): no personal-data filter, no `ADMINS`/Sentry; 500 errors with request data go to standard output | `core/settings.py` (no section) | A LOGGING section with a filter that masks email/phone/tokens; monitoring DSN from .env |
| 01-S15 | desirable | Swagger/Redoc/schema are open to everyone in production | `core/urls.py:36-38` | `SERVE_PERMISSIONS` = IsAdminUser or the .env flag `API_DOCS_PUBLIC` |
| 01-S16 | desirable | The admin at the standard `/admin/` has no sign-in attempt limit and no 2FA | `core/urls.py:12` | Path from .env, attempt limit (the same mechanism as 01-S2) |
| 01-S17 | desirable | `phone` in the profile and `contact_phone` in the request are not validated for format | `users/models.py:34,101`; `users/serializers.py:43-46,80` | RegexValidator for the format +380… |
| 01-S18 | desirable | `SECURE_HSTS_PRELOAD=True` and `INCLUDE_SUBDOMAINS=True` are enabled without the owner's decision; preload is almost irreversible for a domain | `core/settings.py:425-426` | Flags in .env, by default preload=false |

## Readiness for configuration

| ID | What is hard-coded / stub / TODO | File:line | Where to move it |
|---|---|---|---|
| 01-C1 | **S3 will not work**: `DEFAULT_FILE_STORAGE`/`STATICFILES_STORAGE` were removed in Django 5.1 (the project is on Django 6.0.6, `requirements.txt:2`) and are ignored. With `USE_S3` files will go to local storage, and `MEDIA_ROOT` is not set in this branch, while `MEDIA_URL` points to S3 → broken links. Requires a check by running (not verified) | `core/settings.py:174-191` | Switch to the `STORAGES` dictionary; always set `MEDIA_ROOT` |
| 01-C2 | `MEDIA_URL` is built for the amazonaws format and ignores `S3_ENDPOINT_URL` (R2/MinIO) | `core/settings.py:170,190` | `S3_PUBLIC_URL` / `AWS_S3_CUSTOM_DOMAIN` in .env |
| 01-C3 | The sender of letters to the dealer `'noreply@autoforyou.ua'` is hard-coded instead of `DEFAULT_FROM_EMAIL`; `fail_silently=True` hides an unconfigured SMTP | `users/services.py:74` | `settings.DEFAULT_FROM_EMAIL`; SMTP integration status |
| 01-C4 | The texts of the letters about approval/rejection are hard-coded (and in Russian with a Ukrainian interface) | `users/services.py:67-72` | A model of notification templates in the admin |
| 01-C5 | TODO «позже заменить на Telegram-уведомление (промт 11)» (later replace with a Telegram notification (prompt 11)) | `users/services.py:8,73` | Sending through a notification adapter |
| 01-C6 | `SITE_URL` by default is `https://autoforyou.ua` — the real domain as the default | `core/settings.py:414` | Empty default + status «не настроено» (not configured) |
| 01-C7 | The email backend by default is console even in production, without a sign of «not configured» | `core/settings.py:335-338` | Check at start / status in the admin, item of LAUNCH_CHECKLIST |
| 01-C8 | Insecure SECRET_KEY in the repository as a dev fallback | `core/settings.py:27` | Generate randomly at dev start |
| 01-C9 | The lifetime of tokens (15 min / 7 days) is hard-coded | `core/settings.py:348-349` | `.env` (`JWT_ACCESS_MINUTES`, `JWT_REFRESH_DAYS`) |
| 01-C10 | HSTS: 1 year, preload, subdomains are hard-coded | `core/settings.py:424-426` | `.env` |
| 01-C11 | The beat schedule is set in the code; `DatabaseScheduler` syncs `CELERY_BEAT_SCHEDULE` into the DB at each beat start, so an edit of the time in the admin will be overwritten (behaviour of django-celery-beat, not verified by running) | `core/settings.py:368-394` | Create PeriodicTask by a data migration, not through settings |
| 01-C12 | The API description «Маркетплейс для автоперекупщиков» (Marketplace for car resellers) and `UserRoleEnum` without broker are outdated | `core/settings.py:272,276-281` | Update when the role is added |
| 01-C13 | Celery eager mode is enabled with `DEBUG=true` even with Redis: with DEBUG=true in .env the backend executes tasks synchronously inside the request, and the worker sits idle | `core/settings.py:358-365`; `docker-compose.yml:36` | A separate flag `CELERY_EAGER` in .env |
| 01-C14 | `LANGUAGE_CODE='ru-ru'`, the interface is Ukrainian — the messages of password validators and DRF are in Russian | `core/settings.py:137` | `uk` (or from .env) |

## Code quality

| ID | Level | Problem | File:line |
|---|---|---|---|
| 01-Q1 | important | No token cleanup task: `token_blacklist` accumulates `OutstandingToken`/`BlacklistedToken` indefinitely (each refresh with rotation — a new row); beat has no `flushexpiredtokens` and `clearsessions` | `core/settings.py:373-394` |
| 01-Q2 | important | In the admin the dealer application can be set manually to `status=approved` in the form — this bypasses `approve_application`: `is_verified_dealer`/`role` do not change, no letter is sent. `agreed_to_processing_at` is not shown in the admin | `users/admin.py:88-99` |
| 01-Q3 | important | Any user can choose the role `dealer` for themselves at registration (`users/serializers.py:15-18`), while rights are given only by `is_verified_dealer`/`is_staff`. `role` is in fact decorative, `role='admin'` gives no rights — two sources of truth about rights | `users/serializers.py:15-18`; `users/services.py:49-51`; `users/models.py:35-36` |
| 01-Q4 | desirable | The ban logic is duplicated in `users/admin.py` and `reports/admin.py`; a ban does not hide imported `listings.Listing`; unban via `update()` sets `is_active=True` for everyone, including those deactivated for another reason | `users/admin.py:9-28`; `reports/admin.py:24-33` |
| 01-Q5 | desirable | N+1 in the admin: `list_display` with `owner`/`user`/`reviewed_by` without `list_select_related`; `__str__` accesses `owner.email`/`user.email` | `users/admin.py:58,89`; `users/models.py:84,129` |
| 01-Q6 | desirable | `CustomUser.created_at` duplicates the standard `date_joined` | `users/models.py:42` |
| 01-Q7 | desirable | `UPDATE_LAST_LOGIN` is not enabled — on sign-in via JWT `last_login` is not updated, while the admin shows this field | `core/settings.py:347-353`; `users/admin.py:47` |
| 01-Q8 | desirable | The sign of a test run is computed twice (`_testing`, `_TESTING`) and only by `'test' in sys.argv` (pytest is not recognised) | `core/settings.py:36,418` |
| 01-Q9 | desirable | The comment «prod without env var → Django will raise» is inaccurate: with an empty `ALLOWED_HOSTS` Django does not fail at start, it returns 400 for each request | `core/settings.py:45` |
| 01-Q10 | desirable | Approval/rejection without `transaction.atomic`: the application may become approved while the user is not updated | `users/services.py:40-52` |
| 01-Q11 | desirable | `import from django.conf` and `celery.schedules` in the middle of settings (`noqa`), `DealerApplication.documents` is an arbitrary URL without domain/scheme restriction | `core/settings.py:371`; `users/models.py:102` |

## Tests

**Covered:** `users/tests.py` — 38 tests:
- the dealer application service (6), the application API (4) and status (2), B2B gating (4), visibility of wholesale in the catalog (3);
- logout/blacklist (4);
- consent at registration (4), prohibition of self-assigning the role/is_staff (8), consent in the dealer application (3).
- Additionally `tests/test_e2e.py:100-146` — the chain registration → sign-in → profile, 401 without a token, wrong password.
- Playwright: `frontend/e2e/register.spec.ts` — the registration form and the consent checkbox (5 tests).

**Not covered:**
- 401 without a token for `me/calculations`, `me/shipments`, `me/trusted-shops`, `dealers/application`; a foreign `trusted-shops/<pk>` → 404 (owner isolation).
- Sign-in throttling; refresh rotation (reuse of an old refresh → 401); ban → the token stops working.
- A weak password at registration → 400; mismatch of password2.
- Admin actions ban/unban and approve/reject through the admin.
- Security settings (for example, `manage.py check --deploy` in CI).

**Needed Django tests (after implementation):** sign-in with a cookie (Set-Cookie httpOnly/Secure/SameSite, no tokens in the body), CSRF refusal without a token; the 6th failed attempt → 429/blocking by account from different IPs; password reset (the link is one-time, expires); password change → all old refresh tokens in the blacklist; email confirmation; account deletion (anonymization, tokens revoked) and export (only own data, 401 for anonymous); the broker role sees the requests, buyer gets 403; a ban revokes tokens; `flushexpiredtokens` in the schedule.

**Needed Playwright scenarios:** sign-in → there are no tokens in `localStorage`, the cookie is httpOnly; the SSR cabinet page works after sign-in; sign-out → the cabinet is not available; exceeding the sign-in attempts shows a clear message; password reset by the link from the letter (success + reuse of the link → error); password change throws out the second tab/device; registration with a captcha (demo mode); account deletion and downloading the export.

## Summary

- Readiness of the package ≈ **45%**: registration, consent, profile with protection against self-escalation, refresh rotation and blacklist, dealer applications and basic prod headers are done and covered by tests (38).
- Almost all of section 3 of the brief on accounts is missing: cookie instead of localStorage, email confirmation, password reset/change, session revocation, captcha, deletion/export, broker role.
- Critical: **01-S1** (JWT in localStorage, refresh for 7 days, no CSP), **01-S2** (no limit on sign-in attempts per account and no blocking).
- Important (security): 01-S3…01-S10, especially 01-S8 (AllowAny by default) and 01-S9 (no CSP).
- Important (configuration): **01-C1** — S3 is configured with settings removed in Django 5.1, the media will not go to S3 (check by running).
- Important (quality): 01-Q1 (blacklist tables grow without cleanup), 01-Q2 (approval of a dealer in the admin form bypasses the service), 01-Q3 (the role is decorative).
- Celery beat: 4 tasks, the names match the code; there is no `flushexpiredtokens`/`clearsessions`; the eager mode is tied to DEBUG (01-C13).
