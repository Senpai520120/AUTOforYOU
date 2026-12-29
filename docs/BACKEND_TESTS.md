# Backend tests

How to run the backend tests, what they cover and what holds them together. As of 2026-12-27 there are about 7850 of them.

Playwright E2E tests are separate, see [`docs/TEST_CASES.md`](TEST_CASES.md). The stack for them is started with `docker-compose.e2e.yml` and `.env.e2e` (the production `.env` is not used); before a run — `redis-cli FLUSHALL` on the e2e stack (otherwise 429 on login and calculation); the commands are in the "E2E" section there.

---

## How to run

The working environment is `.venv`. Run through the scripts:

```powershell
scripts/test-backend.ps1        # Windows
scripts/test-backend.sh         # Linux/Mac/Git Bash
```

The scripts reset `DATABASE_URL` and `REDIS_URL`. Reason: the local `.env` is a docker template with the hosts `db`/`redis`, and `core/settings.py` loads it through `load_dotenv`. Without the reset, the tests go to Postgres/Redis from `.env` or fail. A bare `python manage.py test` without this is not recommended.

The Telegram token is reset in the settings while the test runner works — otherwise `post_save` on `Listing` would run `post_listing_to_channel`, and with `CELERY_TASK_ALWAYS_EAGER=True` in tests this would go out as real requests to `api.telegram.org`.

```powershell
scripts/test-backend.ps1 local_listings              # one application
scripts/test-backend.ps1 users.tests.TestB2BGating   # one class
scripts/test-backend.ps1 -v2                         # with test names
```

### Isolation (task 0.2)

Under the test runner (`'test' in sys.argv`, the `_TESTING` flag in `core/settings.py`) the result does not depend on `.env`:

- These are reset: `OPENDATABOT_API_KEY`, `APIFY_TOKEN`, `LIQPAY_PUBLIC_KEY`/`LIQPAY_PRIVATE_KEY`, `EMAIL_HOST_USER`/`EMAIL_HOST_PASSWORD`, `TELEGRAM_BOT_TOKEN`, `TURNSTILE_SITE_KEY`/`TURNSTILE_SECRET_KEY`; `CAPTCHA_PROVIDER='off'`; mail — `locmem`. Any new external provider key is added to this block. A test that needs a key (for example the LiqPay signature) sets it with `override_settings` to a fixed test value.
- The cache is always `LocMemCache`, Celery is eager with `memory://`, even when `REDIS_URL` is set.
- Network fuse (`core/test_runner.py`, `IsolatedDiscoverRunner`): outgoing connections are forbidden, except `localhost`, `127.0.0.1`, `::1` and the DB host from `DATABASES`. An attempt gives `ExternalNetworkBlocked: Внешний сетевой запрос в тесте: <host>:<port>. Замокайте провайдер` (the message is in Russian: "External network request in a test: <host>:<port>. Mock the provider"). The same runner, after the run, clears the aiogram `Update.event_type` cache (protection against segfault 139).
- `tests.base.CleanCacheTestCase` clears the cache in `setUpClass` (after `super()`), `setUp` and `tearDownClass`: a transaction rollback does not touch the LocMem cache, and tariffs of deleted seed rows would otherwise survive the class. Classes with tariff seeds inherit from it, the seed goes in `setUpTestData`. Safety-net tests: `tests/test_environment.py`, `pricing.tests.TestNoStaleTiersAfterSeededClass`.

Playwright is run only from `frontend/` (see [`TEST_CASES.md`](TEST_CASES.md)).

The test DB is created and deleted automatically. A full run in 4 processes (`--parallel 4`) takes about 3.5 minutes.

On Windows, two tests `tests.test_prod_settings` (`test_entrypoint_refuses_debug_*`) always fail: they need Linux. In CI they are green.

### Test data: `tests/factories.py` (task 0.6)

Simple functions without `factory_boy`: `make_user` (email by counter, `is_email_verified=True`; `verified=False` — unconfirmed), `make_dealer`, `make_staff(superuser=...)`, `auth_client(user)` (JWT via `RefreshToken`), `make_region_city`, `make_local_listing`, `make_vehicle`, `make_listing`. Local `_make_user`/`_auth_client` are not created in tests; only thin wrappers with a special signature are allowed (`_make_listing` in `local_listings`, `make_listing` in `tests/test_favorites…`). Targeted checks (B2B gating, wholesale in the catalog, consent, 409, registry 401/429) live in the tests of their own application, and `tests/test_e2e.py` contains only end-to-end chains.

### Tests use their own seed, not the admin data

The expected calculator figures are tied to the placeholder values of `seed_rates`/`seed_auction_fees`, which the test creates itself in `setUpTestData`. Editing the tariffs in the admin does not break the tests; editing the seed commands does — the expectations must be updated in `pricing/tests.py` and `tests/test_e2e.py::TestCalculatorAPIE2E`. More — [`TEST_CASES.md`](TEST_CASES.md).

---

## Distribution

The `test_*` functions in the code as of 2026-12-27. A run shows more: some tests are inherited by several classes.

| Application | Functions |
|---|---:|
| `local_listings` | 1246 |
| `users` | 827 |
| `telegram_bot` | 649 |
| `leads` | 594 |
| `pricing` | 491 |
| `core` | 475 |
| `integrations` | 437 |
| `payments` | 327 |
| `services` | 291 |
| `tests` | 243 |
| `messaging` | 204 |
| `reports` | 149 |
| `metrics` | 138 |
| `deals` | 112 |
| `landings` | 105 |
| `saved_searches` | 104 |
| `instagram` | 97 |
| `vehicles` | 71 |
| `notifications` | 68 |
| `site_settings` | 66 |
| `listings` | 65 |
| `content` | 53 |
| `task_ledger` | 41 |
| `shipments` | 36 |
| `feedback` | 34 |
| `favorites` | 25 |
| `audit` | 17 |

---

## What is well covered

### Calculator

The most tested part, and this is justified: a mistake here costs the user money.

| Class | What it checks |
|---|---|
| `TestCalcAgeCoeff` | The age coefficient, including the boundaries |
| `TestExcisePetrol2000cc8years`, `TestExciseDiesel…` | Excise on real cases with a check of the figure |
| `TestExciseEV60kwh`, `TestPHEV` | Electric cars and hybrids — excise from kilowatts, not from volume |
| `TestUSOriginDuty10Percent` | The duty for the USA |
| `TestCalculateLandedCost*` | The full breakdown, all items and the total |
| `TestCalculateLandedCostDecimalPrecision` | Only `Decimal`, no `float` at all |
| `TestCopart*`, `TestIAAI*` | Tiers of auction fees, fixed and percentage |
| `TestAuctionFeeBoundary`, `TestIAAITierBoundaryDB` | Choosing a tier at the boundaries of a range (`_lookup_tier`): `TestAuctionFeeBoundary` creates the tiers itself, `TestIAAITierBoundaryDB` — on IAAI seed data. A classic source of off-by-one errors |
| `TestZeroPriceEdgeCase` | A zero price |
| `TestPricingCacheInvalidation` | Editing a rate invalidates the cache |
| `TestLandedCostE2ECopartBroker` | An end-to-end calculation on internal functions (`pricing/tests.py`), without HTTP. Through the API it is calculated by `tests/test_e2e.py::TestCalculatorAPIE2E` |

### Moderation and rights — `local_listings`

`TestModerationService`, `TestRemoderation` — publication, rejection with a reason, return to moderation when essential fields are edited.

`TestLocalListingOwnership`, `TestListingImage*` — someone else's ad and someone else's photos are not accessible.

`TestListingVisibilityByStatus` — an ad outside `active` is seen only by the owner and `staff`. All statuses are checked separately.

`TestAntispamListing` — a phone number and a link in the description mark the ad for moderation, ordinary numbers do not. `TestContactEndpoint` — the phone is not returned in the list or in the details; the contact is only for an authorized user (anonymous — 401).

`TestBannedUser` — a banned user does not get a JWT, their ads are hidden, and they cannot submit new ones.

### Access separation

| Class | What it closes |
|---|---|
| `TestB2BGating` | The wholesale board is only for verified dealers |
| `TestWholesaleListingDetailGating` | Direct access by ID to a wholesale lot — 404 |
| `TestRoleIsNotSelfAssignable` | A user cannot assign themselves `role: admin`, neither at registration nor through the profile |
| `TestShipmentAccess` | Containers and VIN inside — only for those who track them |
| `TestConversationDetailAPI` | Someone else's correspondence is not accessible |
| `TestRegistryRequiresAuth`, `VinReportAccessTest` | Paid external APIs under authentication |

---

## Security, brief §3

### Permissions matrix `tests/test_authz_matrix.py` (task 1.11)

One `Case` row = one (url_name, method) pair. Separate test methods are generated per row (the DB is rolled back between them, fixtures are built once in `setUpTestData`, ~340 tests in ~10 s):

| Check | What it asserts |
|---|---|
| `__anon` | An anonymous user gets 401, the owner's data is unchanged |
| `__other` | A stranger (`b`) gets the code from the row (403/404; for "own" endpoints — 200 over OWN data), the owner's data is unchanged, the response contains no foreign markers or ids (lists) |
| `__owner` | The owner gets the code from the row; in lists sees their own objects |
| `__role_<role>` | staff / broker / moderator / admin / dealer / unverified — the code from the row (refusal does not change data) |
| `__no_csrf` | The owner's cookie session without `X-CSRFToken` on an unsafe method — 403, data unchanged |

The completeness test (`AuthzMatrixCompletenessTests`) walks `get_resolver()`: every named route `api/...` that is not in the `PUBLIC` allow-list must have a row for each handler (get/post/put/patch/delete). A new private endpoint without a row fails the test with the URL name; the allow-list is checked (the view in it must be `AllowAny`, without `get_permissions`). `test_detects_endpoint_missing_from_matrix` and `test_detects_missing_method_row` check the detector itself. The Django admin is not covered by this: it has its own rights (`AdminRolesTests`: moderator/broker/staff/buyer on payments, site settings, leads, the moderation queue).

Status of the 36 endpoints of the matrix from `docs/audit/23_TESTS.md` (section 3; the audit itself is frozen) and of the new endpoints of stage 1:

| Endpoint | Status |
|---|---|
| `auth/me/calculations`, `auth/me/shipments`, `auth/me/trusted-shops[/<pk>]`, `dealers/application`, `dealers/apply` (23-D6...D9) | in the matrix |
| `deals/`, `deals/<pk>/confirm|cancel|review`, `deals/listing-buyers/<id>` (23-D10, 1.9) | in the matrix; targeted — `deals.tests.DealsOutsiderAPITest`, `ListingBuyersAPITest` |
| `messages/start`, `messages/conversations[/<pk>]`, `messages/unread-count` (23-D11) | in the matrix |
| `notifications/*`, `favorites/*`, `saved-searches[/<pk>]` (23-D12, D13) | in the matrix; GET `saved-searches/<pk>/` is not implemented in the view (no row; when it appears, the completeness test will require one) |
| `telegram/link-token`, `telegram/link` DELETE (23-D91) | in the matrix; targeted — `telegram_bot.tests.TelegramUnlinkApiTest` |
| `shipments/`, `shipments/<pk>/`, tracking photos `shipments/<pk>/events/<id>/photo/` (1.10) | in the matrix |
| `local/listings/` POST, `<pk>` PATCH/DELETE, `contact`, `images`, `images/<img_id>`, `promote`, `my-listings` (23-D14) | in the matrix; a photo of someone else's listing through one's own `pk` — `local_listings.tests.TestForeignListingImageViaOwnListing` |
| `password-change/`, `token/logout-all/`, `verify-email/resend/`, `profile/` GET/PATCH/PUT (1.6, 1.7) | in the matrix |
| `leads/mine/`, `broker/leads/*` (2.1a, 2.4), incl. DELETE of a lead (405 for everyone, 403 for buyer/moderator/staff/dealer) | in the matrix; the moderator role — 403, the admin — `AdminRolesTests` |
| `vehicles/<vin>/report|registry`, `lot-import`, `b2b/board`, `reports/` | in the matrix |
| `listings/create/` (23-D49) | in the matrix as "any logged-in user", **waiting for task 2.8** |
| `payments/liqpay/checkout/`, someone else's `listing_unlock` (23-D72) | in the matrix as "any logged-in user", the amount is set by the client (#24), **waiting for task 4.1** |
| someone else's pending item in favorites (23-D15) | **waiting for task 4.4** |
| `vehicles/` (VIN wholesale in the public list, 23-D16) | public, **waiting for task 2.8** |
| `pricing/rates/` (amounts only for staff/broker, 23-D47) | public, **waiting for task 2.6** |
| `auth/profile/` DELETE, `auth/me/export/`, `auth/profile/cancel-deletion/` (1.8) | in the matrix; details — `users.tests_account_data` |

### Table "brief §3 requirement → test" (items 1–36 from `docs/audit/21_SECURITY.md`)

| # | Requirement | Test | Task | Status |
|---|---|---|---|---|
| 1 | JWT in httpOnly cookie | `users.tests.CookieAuthTests` | 1.3 | covered |
| 2 | CSRF with cookies | `CookieAuthTests`, `users.tests_password.TestCookieCsrf`, `leads.tests_api.LeadCsrfTests`, the `__no_csrf` rows of the matrix (all unsafe private methods) | 1.3 | covered |
| 3 | SSR works | `frontend/e2e/ssr.spec.ts` (Playwright) | 1.4 | covered (e2e) |
| 4 | Email confirmation | `users.tests_email_verify.TestRegisterSendsVerification`, `TestUnverifiedRestricted`, `TestResendVerification` | 1.6 | covered |
| 5 | Consent to data processing | `users.tests.TestRegistrationConsent`, `TestConsentLogRegistration`, `TestDealerApplicationConsent` | 1.14 | covered |
| 6 | CAPTCHA | `integrations.tests_captcha.TestRegisterCaptcha`, `TestLoginCaptcha`, `TestDealerApplyCaptcha`, `leads.tests_api.LeadCaptchaTests`, `TestPasswordResetCaptcha` | 1.6 | covered |
| 7 | Standard hashing | `users.tests.TestUserModel.test_password_is_stored_hashed` | 1.11 | covered |
| 8 | Complexity validators | `users.tests_email_verify.TestRegisterValidation.test_weak_password_returns_400`, `users.tests.TestDealerApplyAPI` | 1.6 | covered |
| 9 | Password reset, one-time link with a time limit | `users.tests_password.TestPasswordResetRequest`, `TestPasswordResetConfirm` | 1.7 | covered |
| 10 | Password change | `users.tests_password.TestPasswordChange`, row `auth-password-change` of the matrix | 1.7 | covered |
| 11 | Revoking sessions on password change | `users.tests_password.TestLogoutAll`, `TestSessionVersion`, `TestRevokeService`, `TestBanAdminAction` | 1.7 | covered |
| 12 | Attempt limit by IP | `users.tests_lockout.TestScopedThrottle` | 1.5 | covered |
| 13 | Attempt limit by account | `users.tests_lockout.TestAccountLockout`, `TestLockoutCacheCheck` | 1.5 | covered |
| 14 | Temporary lockout | `TestAccountLockout`, `TestAdminLoginLockout` | 1.5 | covered |
| 15 | Personal data seen only by the owner; broker/admin by role | matrix `tests.test_authz_matrix` (`__other`, `__role_*`), `users.tests.TestImportedConversationsVisibility`, `TestModeratorBoundaries` | 1.2, 1.11 | covered |
| 16 | 401/403 for a stranger on every endpoint with personal data | matrix + completeness test | 1.11 | covered |
| 17 | No leaks through lists | list isolation of the matrix (`ids`: me/calculations, me/shipments, deals, conversations, notifications, favorites, saved-searches, local/my-listings, leads/mine, shipments) | 1.11 | covered; the public `vehicles/` (VIN) — waiting for task 2.8 |
| 18 | No leaks through serializers | `deals.tests.ListingBuyersAPITest`, `users.tests.PublicDisplayNameTest`, `frontend/e2e/pii-leaks.spec.ts` | 1.9 | covered |
| 19 | No leaks through error texts | `integrations.tests.*test_opendatabot_error_logged_masked` (key in the log); `str(exc)` to the client: `pricing/views.py:282`, `integrations/views.py:240` — no test | not assigned | gap: no fix in code, no task (in the report of 1.11) |
| 20 | No leaks through sitemap | `frontend/e2e/ssr.spec.ts` (contains the catalog); absence of personal data is not checked by a separate test | 1.9 | partial |
| 21 | No leaks through SSR HTML | `frontend/e2e/pii-leaks.spec.ts` | 1.9 | covered (e2e) |
| 22 | Account deletion | `users.tests_account_data.AccountDeletionRequestTests`, `AnonymizeTests`, `AdminAnonymizeTests`, `leads.tests.AnonymizeUserLeadsTests`, `frontend/e2e/account-data.spec.ts` | 1.8 | covered |
| 23 | Export of one's own data | `users.tests_account_data.DataExportTests`, `frontend/e2e/account-data.spec.ts` | 1.8 | covered |
| 24 | Privacy policy / cookies | `frontend/e2e/legal.spec.ts`, `cookie-banner.spec.ts`, `consent.spec.ts` | 1.14 | covered (e2e) |
| 25 | File type check | `tests.test_uploads.SanitizeImageTests`, `ValidateImageUploadTests` | 1.10 | covered |
| 26 | Size check | `SanitizeImageTests` (limit from settings), `local_listings.tests` (photo limit) | 1.10 | covered |
| 27 | EXIF removal | `SanitizeImageTests`, `shipments.tests.TestTrackingPhotoSanitized`, `local_listings.tests` (EXIF of an ad photo) | 1.10 | covered |
| 28 | Safe file names | `SanitizeImageTests` (uuid name), `PrivateStorageTests`, `shipments.tests.TestTrackingPhotoAccess` | 1.10 | covered |
| 29 | Secrets only in `.env` | CI job gitleaks (`.github/workflows`, `.gitleaks.toml`) | 1.1 | covered in CI |
| 30 | HTTPS | - | 7.1 | **waiting for task 7.1** |
| 31 | HSTS | - | 7.1 | **waiting for task 7.1** |
| 32 | Security headers (CSP) | - | 7.1 | **waiting for task 7.1** |
| 33 | DB port not exposed | `tests.test_authz_matrix.InfraExposureTests` | 1.11 | covered |
| 34 | Postgres backups | - | 7.4 | **waiting for task 7.4** |
| 35 | Logs without personal data | - | 7.2 | **waiting for task 7.2** |
| 36 | Roles buyer/dealer/broker/moderator/admin | `users.tests.TestRoleHelpers`, `TestRoleIsNotSelfAssignable`, `TestModeratorBoundaries`, `TestBareAdminRoleGivesNothing`, `core.tests.TestPermissionAudit`, `__role_*` and `AdminRolesTests` of the matrix | 1.2 | covered |

Known discrepancies found while writing the matrix (not adjusted to the behavior):
- `AdminRolesTests.test_moderator_sees_pending_queue_section` is marked `expectedFailure`: the section «Черга модерації» (Moderation queue; proxy `PendingLocalListingProxy`) gives the moderator 403, the group rights are granted on `locallisting`, not on the proxy. Ads can be moderated through the general list of ads.

---

## Negative scenarios

There are noticeably more of them than in E2E — the API is checked more fully than the interface.

| Topic | Examples |
|---|---|
| **Access refusal** | Anonymous — 401, a stranger — 403 or 404, a regular user on B2B — 403 |
| **Invalid input** | A non-numeric and negative payment amount, an unknown currency and `purpose`, a non-existent listing, `role: admin` at registration |
| **Violation of business rules** | A duplicate dealer lead — 409, a repeated deal confirmation, a review on an unconfirmed deal, a message to oneself, exceeding the limit of active ads and the photo limit |
| **DB constraints** | `TestListingChoiceConstraints` — a status, channel and currency outside `choices` are rejected both on `create` and on `update` |
| **Throttling** | `TestExpensiveEndpointThrottle` — a 429 response when `ScopedRateThrottle.allow_request` is mocked to `False`. The limit counter itself (the 11th request in a row) is not checked (13-Q11) |
| **Payment forgery** | A wrong LiqPay signature is rejected, the listing is not touched |
| **Idempotency** | A repeated LiqPay callback does not double the payment, a repeated import of a lot does not create a duplicate |
| **Missing consent** | Registration without the checkbox — 400, an ad without consent to the rules — 400, a dealer application without consent to processing — 400 |
| **Missing keys** | Providers without an API key return demo data, and do not crash |

---

## Tests that check a property, not a result

These should be singled out: they catch a class of errors, not a specific case.

**`TestListingListQueryCount`, `TestCatalogQueryCount`** — the number of SQL queries does not depend on the number of records. They catch N+1 with any future change to the serializer.

**`TestCalculateLandedCostDecimalPrecision`** — there is no `float` in the breakdown. Catches the loss of cents.

**`TestAuctionFeeBoundary`, `TestIAAITierBoundaryDB`** — the tier boundaries: the rate at the first ruble of a new tier.

**`TelegramTokenDisabledInTestsTest`** (`telegram_bot/tests.py`) — the Telegram token is empty under the test runner. Guards against a return to network calls in tests.

**`TestPricingCacheInvalidation`** — editing a rate in the DB invalidates the cache.

---

## Coverage

```bash
pip install coverage
coverage run --source=. \
  --omit="*/migrations/*,*/tests.py,tests/*,.venv/*,venv/*,manage.py,frontend/*" \
  manage.py test
coverage report --skip-empty
```

```
TOTAL    7969    582    93%
```

`coverage` is not in `requirements.txt` — it is a developer tool, not needed in production.

## What is not covered

The coverage measurement is from October 2026; after it the number of tests has grown several times. Run the measurement again before drawing conclusions.

| Module | Lines | Reason |
|---|---:|---|
| `integrations/management/commands/import_lot.py` | 64 | Requires external services or large fixtures |
| `integrations/management/commands/upload_lot_photos.py` | 43 | The same |
| `telegram_bot/management/commands/set_webhook.py` | 27 | Calls the Telegram API |
| `pricing/management/commands/fetch_nbu_rates.py` | 25 | The task itself is covered (`TestFetchNbuRatesTask`), the command wrapper is not |
| `telegram_bot/management/commands/unset_webhook.py` | 24 | Calls the Telegram API |
| `core/wsgi.py`, `core/asgi.py` | 8 | Entry points, nothing to test |

The bot runtime (`handlers`, `middleware`, `run_bot`) is covered: updates go through a real webhook and the aiogram dispatcher, only the exit to the Telegram API is substituted. What remains are `set_webhook`/`unset_webhook` — one-off administrative commands.

In addition, the following are not checked by automated tests:

| Area | Reason |
|---|---|
| Real LiqPay payment | Needs production keys and public HTTPS for the callback |
| Sending email | The backend in tests is console-based, delivery is not checked |
| Appearance of the admin | Django tests open pages and perform actions, the appearance is not checked |

---

## Mutation testing

A mutation test breaks the code in one place and checks whether the tests notice. An unnoticed breakage («выживший мутант» — a surviving mutant) is a place where there are not enough tests.

- Run: `MUTATION_WORKERS=6 bash scripts/mutation.sh <config>`, configs — `mutation/*.toml`. Requires `cosmic-ray==8.9.0`.
- Each worker runs in its own copy of the repository (about 50 MB) in a temporary folder; after the run the copies are deleted. Uncommitted edits do not get into the copy.
- In CI — `mutation.yml` once a week, survivor threshold 15%.
