# Audit: Package 05 «Объявления UA» [Ads UA] (local_listings, favorites, saved_searches, reports)

## Composition

**local_listings/** (no migrations in this list — 2 214 lines of code + 1 092 lines of tests)
| File | Lines | Purpose |
|---|---|---|
| local_listings/models.py | 214 | Region, City, PromotionTariff, LocalListing, LocalListingImage |
| local_listings/views.py | 453 | catalog API, detail, photos, contact, promotion, VIN, regions |
| local_listings/serializers.py | 280 | list/detail/owner/create/update serializers |
| local_listings/services.py | 84 | approve/reject + notifications to the owner |
| local_listings/tasks.py | 75 | Celery: expiry warning, removal of expired listings |
| local_listings/filters.py | 96 | manual catalog filter + sorting TOP/bump |
| local_listings/antispam.py | 54 | detector of contacts in the text |
| local_listings/admin.py | 196 | admin, moderation queue (proxy), actions approve/reject |
| local_listings/templates/admin/local_listings/reject_reason.html | 32 | intermediate form for the rejection reason |
| local_listings/management/commands/seed_regions.py | 181 | loading of regions/cities |
| local_listings/urls.py | 29 | routes |
| local_listings/apps.py | 7 | AppConfig |
| local_listings/tests.py | 1092 | 87 tests |

Migrations: `0001_initial` — base models; `0002_moderation_fields` — moderation fields; `0003_lifecycle_and_promotion` — validity period, tariffs, TOP/bump; `0004_seed_promotion_tariffs` — seed of 4 tariffs with placeholder prices; `0005_locallisting_has_contact_in_text` — anti-spam flag.

**favorites/**: models.py 40, views.py 75, serializers.py 67, urls.py 8, admin.py 11, apps.py 7; migration `0001_initial` — model Favorite. It has no tests of its own (covered in tests/test_favorites_notifications_saved_searches.py).

**saved_searches/**: models.py 21, views.py 38, serializers.py 10, tasks.py 88, urls.py 8, admin.py 11, apps.py 7; migration `0001_initial` — model SavedSearch.

**reports/**: models.py 73, admin.py 71, serializers.py 40, views.py 8, urls.py 7, apps.py 7, tests.py 106 (7 tests); migration `0001_initial` — model Report with partial unique constraints.

**Models:** Region, City, PromotionTariff, LocalListing (statuses draft/active/pending/rejected/expired/sold/hidden), LocalListingImage, Favorite, SavedSearch, Report.

**Endpoints** (core/urls.py:23,26-28):
| Method | Path | Access |
|---|---|---|
| GET/POST | `/api/v1/local/listings/` | GET — everyone (only active), POST — authenticated |
| GET/PATCH/DELETE | `/api/v1/local/listings/<pk>/` | GET: active for everyone, own/any — owner/staff; PATCH/DELETE — owner/staff |
| GET | `/api/v1/local/listings/<pk>/contact/` | authenticated, throttle `contact` 20/hour |
| POST | `/api/v1/local/listings/<pk>/images/` | owner/staff |
| PATCH/DELETE | `/api/v1/local/listings/<pk>/images/<img_id>/` | owner/staff |
| POST | `/api/v1/local/listings/<pk>/promote/` | owner/staff |
| GET | `/api/v1/local/my-listings/` | authenticated |
| GET | `/api/v1/local/tariffs/` | everyone |
| GET | `/api/v1/local/vin-prefill/<vin>/` | everyone |
| GET | `/api/v1/local/regions/`, `/regions/<id>/cities/` | everyone |
| GET/POST/DELETE | `/api/v1/favorites/`, GET `/favorites/status/` | authenticated |
| GET/POST, PATCH/DELETE | `/api/v1/saved-searches/`, `/saved-searches/<pk>/` | authenticated, own only |
| POST | `/api/v1/reports/` | authenticated |

Frontend pages (selectively): `frontend/app/ua`, `frontend/app/local/[id]` (SSR + LocalListingDetail.tsx), `frontend/app/local/[id]/edit`, `frontend/app/local/new`, `frontend/app/sitemap.ts`.

## Functions

| Function | State | File:lines | Comment |
|---|---|---|---|
| Submitting a listing | done | local_listings/serializers.py:149-222, views.py:124-138 | status is pending right away, consent to the rules, limit active+pending (`LOCAL_LISTING_MAX_ACTIVE`), anti-spam soft/hard/off |
| Moderation (queue, approve, reject with reason) | done | local_listings/admin.py:45-80, 144-196; services.py:19-38 | any staff member moderates via Django Admin; there is no separate moderator/broker role |
| Notifying the owner of the decision | done | local_listings/services.py:41-78 | email + in-app + Telegram; errors are swallowed by `except: pass` |
| Notifying moderators about a new pending | missing | local_listings/serializers.py:186-222 | nobody learns about a new submission until they open the admin |
| Re-moderation on edit | partial | local_listings/serializers.py:250-266, services.py:16 | active→pending only for make/model/year/price/description; photos, mileage, region — without re-moderation; expired — without re-moderation (see 05-S4) |
| Publication / catalog | done | local_listings/views.py:124-138 | only active; no check of `expires_at` in the request (removal — once a day by a task) |
| Filters/search/sorting | partial | local_listings/filters.py:9-96 | prices are compared regardless of currency (05-Q3); `price_min=abc` → 500 (05-Q4) |
| Anti-N+1 for catalog and cabinet | done | local_listings/views.py:42-86 | subqueries for rating/deals; query-count tests local_listings/tests.py:1025-1090 |
| Showing the phone | partial | local_listings/views.py:364-378 | only to authenticated users, only active, throttle 20/hour; no log of views (05-S6) |
| Photos: upload/delete/main | partial | local_listings/views.py:251-354 | limit on count and size exists; type — by the client's header, EXIF is not removed, the file name is original (05-S1, 05-S2) |
| Validity period, warning, removal | done | local_listings/tasks.py:7-75, models.py:189-193, core/settings.py:385-393 | Celery beat daily |
| Paid promotion (renew/bump/top) | partial | local_listings/views.py:383-453, payments/views.py:20-49 | prices in admin (PromotionTariff), amount is server-side; allowed for any status (05-Q5); no free renewal (05-Q6) |
| Withdrawal/sale by the owner | partial | local_listings/serializers.py:243-248 | hidden/sold can be set, but hidden cannot be restored (05-Q7) |
| Deletion by the owner | partial | local_listings/views.py:146-148 | hard delete with cascade takes deals and reports with it (05-S5) |
| VIN auto-fill | done | local_listings/views.py:205-227 | NHTSA without a key, cache in VinReport; no own limit (05-S8) |
| Publishing UA listings to the Telegram channel | missing | telegram_bot/signals.py:5 | the signal is only on `listings.Listing` (import) |
| Favorites | partial | favorites/views.py:11-75 | a hidden/someone else's pending listing can be added (05-S7); invalid id → 500 (05-Q8); no pagination |
| Saved searches (CRUD) | done | saved_searches/views.py:11-38 | only own; JSON filters are not validated |
| Notifications for saved searches | partial | saved_searches/tasks.py:8-88 | once a day; misses listings approved later (05-Q1); crashes on a broken filter (05-Q2) |
| Reports (submission) | done | reports/views.py:6-8, serializers.py:6-34 | about a listing or a user, protection against duplicates |
| Reports (handling) | partial | reports/admin.py:8-71 | staff handle it in admin: hide/ban/reject; no notifications to admin, author or owner (05-Q9) |
| Deals/correspondence from a listing | not audited | deals/, messaging/ | outside the package |

## Check against BRIEF.md

| Brief item | Status | Comment |
|---|---|---|
| 1.2 C2C: submission, moderation, photos, filters, favorites, saved searches, reports, promotion | mostly matches | all blocks exist; the gaps — see the Q findings |
| 1.3 Publishing listings to the channel | not enough | for C2C it is missing (telegram_bot/signals.py:5) |
| 2 «Everything is configured without editing code» | partly matches | limits/anti-spam/terms in env (core/settings.py:312-324), tariffs in admin; from-email is hard-coded (local_listings/services.py:62) |
| 2 «Test data is marked» | contradicts | placeholder tariff prices (migrations/0004:6-13) are returned by the API without a demo mark |
| 2 `LAUNCH_CHECKLIST.md` | not enough | the file does not exist; .env.example has only `LOCAL_LISTING_MAX_ACTIVE` (.env.example:73) |
| 3 «The phone is visible only ... no leaks through lists, serializers, SSR, sitemap» | partly matches | the phone is absent from list/detail/owner serializers (serializers.py:89,134), the sitemap takes the public list (sitemap.ts:19); but `owner_name` reveals part of the email (05-S3) |
| 3 «Uploads: type, size, EXIF, safe names» | contradicts | size — yes; type — only the client's header; EXIF and names — no (05-S1, 05-S2) |
| 3 «401/403 test for each endpoint with personal data» | partly | present for create/patch/delete/images/contact/my-listings/favorites/saved-searches/reports; absent for PATCH of someone else's saved search, DELETE of someone else's favorite, promote anonymously |
| 3 «Logging without personal data» | not enough | phone views are not logged at all |
| 3 «Roles buyer/dealer/broker/admin» | partly | moderation and reports — any staff; the user sets `seller_type=dealer` by themselves (serializers.py:160) without a role check |
| 4 Stage 4 «submission → moderation → publication → search → contact → deal → promotion» | partly | the cycle works; «deal» — in deals/ (outside the package) |
| CLAUDE.md item 3 «rates with valid_from/valid_to» | contradicts | PromotionTariff has no validity period (models.py:38-59) |

## Security and personal data

| ID | Level | Problem | File:line | How to fix |
|---|---|---|---|---|
| 05-S1 | critical | The photo type is checked only by `content_type` from the client; there is no Pillow check (`objects.create` does not validate ImageField); the original name and extension are kept. One can upload `x.html`/`x.svg` with the header `image/jpeg` — nginx serves `/media/` from the same domain without `nosniff`/CSP → stored XSS | local_listings/views.py:251,292,303-307; models.py:203; nginx/nginx.conf:24-27 | Open the file via Pillow (`verify()`), re-save as JPEG/WebP, name — uuid, extension by the real format; `X-Content-Type-Options: nosniff` on /media/ |
| 05-S2 | critical | EXIF (including GPS) is not removed — the project has not a single call of `getexif`/`ImageOps` (verified by grep). A photo of a car near the seller's home reveals the seller's address | local_listings/views.py:301-310 | Re-save the image without EXIF on upload (together with S1) |
| 05-S3 | important | `owner_name` with an empty first/last name returns the local part of the email — in the public list, detail, SSR-HTML | local_listings/serializers.py:92-95 | Return «Продавець» [Seller] / a display name, not one derived from the email |
| 05-S4 | important | Bypass of moderation: editing an expired listing does not move it to pending (only active/rejected), and a RENEW payment makes it active immediately | local_listings/serializers.py:259-266; payments/views.py:33-38 | Any substantial edit of a non-active listing → pending; RENEW after an edit — through moderation |
| 05-S5 | important | A hard DELETE by the owner cascades and removes deals/reviews and reports about the listing — the seller erases reputation and evidence | local_listings/views.py:146-148; deals/models.py:12-15; reports/models.py:26-31 | Soft delete (status `deleted`/`hidden`), do not cascade deals and reports |
| 05-S6 | important | Showing the phone is not logged (who/when/which listing); the limit is only 20/hour per account — mass collection of numbers through several accounts cannot be detected | local_listings/views.py:364-378; core/settings.py:238 | A ContactView model (user_id, listing_id, ts, without the number), a daily limit, an alert on anomalies |
| 05-S7 | important | Any listing can be added to favorites by id, including someone else's pending/rejected/hidden; `FavoriteSerializer` then returns its title, price and photos — a leak of non-public listings | favorites/views.py:31-38; favorites/serializers.py:25-67 | When adding, require status=active; in the list hide the data of non-active listings |
| 05-S8 | desirable | VIN prefill is open to anonymous users without a separate throttle, the VIN is not checked for allowed characters, each new VIN is written to the DB and calls NHTSA | local_listings/views.py:205-227 | VIN regex `[A-HJ-NPR-Z0-9]{17}`, throttle scope `expensive` |
| 05-S9 | desirable | Photos are added/deleted in an active listing without re-moderation — after approval one can replace photos with prohibited content | local_listings/views.py:266-354 | Change of photos active → pending (or post-moderation of photos) |
| 05-S10 | desirable | A report accepts any listing/user id (including hidden ones and admins) — enumeration of id existence by 400/201 | reports/serializers.py:6-9 | Limit the queryset to active listings and non-staff users |

## Readiness for configuration

| ID | What is hard-coded / stub | File:line | Where to move it |
|---|---|---|---|
| 05-C1 | Placeholder tariff prices (49/29/99/299 UAH) in the data migration; the API does not mark them as demo | local_listings/migrations/0004_seed_promotion_tariffs.py:3-13; views.py:383-390 | A flag `is_demo`/banner until the owner fills them in; an item in LAUNCH_CHECKLIST |
| 05-C2 | PromotionTariff without `valid_from`/`valid_to` (CLAUDE.md item 3 requirement) | local_listings/models.py:38-51 | Period fields in the admin model |
| 05-C3 | From-address `noreply@autoforyou.ua` is hard-coded, ignores `DEFAULT_FROM_EMAIL` | local_listings/services.py:62 | `settings.DEFAULT_FROM_EMAIL` (.env) |
| 05-C4 | The expiry warning threshold «за 3 дня» [3 days before] is hard-coded | local_listings/tasks.py:16 | .env `LOCAL_LISTING_EXPIRY_WARN_DAYS` |
| 05-C5 | Limit of 10 listings in a saved-search notification, frequency «раз в сутки» [once a day] | saved_searches/tasks.py:33; core/settings.py:380-383 | .env |
| 05-C6 | ANTISPAM_MODE, THROTTLE_CONTACT_RATE, LOCAL_LISTING_MAX_PHOTOS/PHOTO_MAX_SIZE_MB/EXPIRY_DAYS, SELLER_BADGE_THRESHOLD are read from env but are absent from .env.example; LAUNCH_CHECKLIST.md does not exist | core/settings.py:238,312-324; .env.example:72-73 | Add to .env.example and LAUNCH_CHECKLIST |
| 05-C7 | The description of the promotion endpoint promises «LiqPay SANDBOX» — behaviour when LiqPay is not configured (honest status) is not checked; Payment is created before the checkout call | local_listings/views.py:393-441 | Check the payments adapter (payments package) |

## Code quality

| ID | Level | Problem | File:line |
|---|---|---|---|
| 05-Q1 | important | The saved search looks for `created_at > last_notified_at`, but a listing becomes active only after moderation. If a task run happened between submission and approval with other matches, the listing never gets into a notification. A `published_at` (moderated_at) field is needed | saved_searches/tasks.py:27-31,43 |
| 05-Q2 | important | Saved-search filters are JSON without validation; `int('abc')` in `_apply_filters` breaks the whole task — notifications stop for all users. The filter logic is duplicated from filters.py and diverges (no `search`, `region` without int) | saved_searches/serializers.py:6-10; tasks.py:60-88; local_listings/filters.py:9-96 |
| 05-Q3 | important | `price_min/price_max` and sorting by price compare numbers in different currencies (UAH/USD/EUR mixed) | local_listings/filters.py:41-50,88-94 |
| 05-Q4 | important | `price_min=abc` → django `ValidationError` in `filter()` is not caught (only ValueError/TypeError are caught) → 500 (the exception is verified in shell; the HTTP 500 itself is not verified) | local_listings/filters.py:41-50 |
| 05-Q5 | important | Promotion can be paid for a pending/rejected/hidden/sold listing; the effect (TOP/bump) applies to an invisible listing | local_listings/views.py:405-417 |
| 05-Q6 | important | Renewal of an expired listing is paid only (RENEW); the free «Продовжити» [Continue] mentioned in the notification does not exist — a question for the owner | local_listings/tasks.py:66; payments/views.py:33-38 |
| 05-Q7 | important | The owner can hide a listing (hidden), but cannot return it to the catalog | local_listings/serializers.py:243-248 |
| 05-Q8 | important | Favorites: `listing_id='abc'` → ValueError → 500 (verified in shell); a non-existent id on Postgres probably gives IntegrityError → DoesNotExist → 500 (not verified); no CHECK «exactly one FK»; DELETE without `listing_type` deletes by imported | favorites/views.py:26-58,66-75; favorites/models.py:27-36 |
| 05-Q9 | important | Nobody is notified about new reports and new pending listings; the owner gets no notification when hidden for a report (without a reason) | reports/views.py:6-8; reports/admin.py:8-18; local_listings/serializers.py:186-222 |
| 05-Q10 | important | The frontend determines the «owner» by comparing `owner_name` with the name/email prefix of the current user — namesakes see owner buttons; the API does not return `is_owner` | frontend/app/local/[id]/LocalListingDetail.tsx:38 |
| 05-Q11 | important | Publishing C2C listings to the Telegram channel is missing (brief item 1.3) | telegram_bot/signals.py:5 |
| 05-Q12 | desirable | Indexes: `icontains` on make/model/description does not use btree indexes (`ll_make_idx` is useless); no composite index `(status, created_at)` for the main sorting | local_listings/filters.py:28,30,72-75; models.py:180-187 |
| 05-Q13 | desirable | The catalog does not check `expires_at` — an expired listing is visible until the daily run of `expire_listings` | local_listings/views.py:137-138; tasks.py:44-57 |
| 05-Q14 | desirable | A status change in the admin form bypasses `approve_listing/reject_listing` — no moderated_by and no notifications | local_listings/admin.py:113-118 |
| 05-Q15 | desirable | Notification errors are swallowed by `except Exception: pass` without logging | local_listings/services.py:65-78; saved_searches/tasks.py:47-52 |
| 05-Q16 | desirable | Race on a double report: the check is in the serializer, while the unique constraint gives IntegrityError → 500 | reports/serializers.py:22-29; reports/models.py:51-62 |
| 05-Q17 | desirable | `ReportSerializer` is not used (dead code); the author does not see the status of their reports | reports/serializers.py:37-40 |
| 05-Q18 | desirable | The action `ban_reported_user` bans the listing owner without confirmation; duplicates the logic of users/admin.py:9-19 | reports/admin.py:23-41 |
| 05-Q19 | desirable | The sitemap takes only the first page (20) of C2C listings | frontend/app/sitemap.ts:18-21 |
| 05-Q20 | desirable | Anti-spam: `tg` without a word boundary — false positives; `contact_phone` is not validated by format | local_listings/antispam.py:34-38; models.py:150 |
| 05-Q21 | desirable | `LocalListingListSerializer` returns the full `description` in the list; favorites and saved searches have no pagination and no limit on the count | local_listings/serializers.py:83; favorites/views.py:14-22; saved_searches/views.py:14-22 |
| 05-Q22 | desirable | The user sets `seller_type=dealer` by themselves without a role check | local_listings/serializers.py:160 |

## Tests

**Covered:**
- local_listings/tests.py — 87 tests: creation/pending/401, moderation and visibility of rejected, re-moderation, listing limit, ownership (PATCH/DELETE 403), my-listings, filters, VIN, regions, upload/delete/primary photo (401/403, type, limit), validity period and tasks, promotion (Payment creation, 403, 400), applying tariffs in the callback (idempotency), TOP sorting, contact (anonymous 401, only active, no phone in list/detail), anti-spam, ban, visibility by status, number of SQL queries.
- reports/tests.py — 7 tests: creation for a listing/user, anonymous 401, duplicate, no target, both targets, on oneself.
- tests/test_favorites_notifications_saved_searches.py — favorites 7 tests (401, adding, duplicate, someone else's sees nothing, deletion, status), saved searches 6 (401, CRUD, someone else's does not see/delete), task 3 (creates a notification, does not duplicate, does not match).
- Run: `DATABASE_URL= python manage.py test local_listings reports tests.test_favorites_notifications_saved_searches` — see the summary below (without DATABASE_URL the test runs on sqlite; with DATABASE_URL from .env the host `db` is required — it was not started).

**Not covered (Django tests needed):**
- photos: content-type substitution (HTML as image/jpeg), EXIF removal, file renaming;
- favorites: adding someone else's pending/hidden, invalid/non-existent `listing_id`, DELETE of someone else's;
- saved search: PATCH of someone else's (404), broken JSON filters do not break the task, a listing approved after the task run;
- filters: `price_min=abc` → 400, multi-currency;
- promotion: anonymous 401, promotion of a non-active listing, unknown tariff 404;
- bypass of moderation: edit of expired + RENEW → must be pending;
- DELETE of a listing with deals/reports;
- contact: 429 after the limit, view log;
- reports: about a hidden listing, race of duplicates, admin actions hide/ban/dismiss.

**Playwright (at the moment there are no C2C scenarios — only a link to /ua and SSR /ua in frontend/e2e/ssr.spec.ts:18):**
- success: submission of a listing → appears in «Мої оголошення» [My listings] as pending → (admin approves) → visible in /ua → «Показати телефон» [Show phone] for a logged-in user;
- error/bypass: an anonymous user clicks «Показати телефон» → an offer to log in; another user opens /local/<id>/edit → 403; upload of a non-image → error;
- favorites: add/remove, save a search; report on a listing; TOP payment in sandbox.

## Summary (≤15 lines)

Readiness of the package ≈ 70 %: the full C2C cycle (submission → moderation with reason and notifications → catalog with filters without N+1 → phone via a separate endpoint → promotion via LiqPay with prices from admin) works and is well covered by tests (~110).
Critical: **05-S1** photo upload without real format checking and with the original name → stored XSS via /media/; **05-S2** EXIF/GPS is not removed.
Important (security): 05-S3 email prefix in `owner_name` (list/SSR), 05-S4 bypass of moderation via editing an expired listing + RENEW, 05-S5 hard delete wipes deals and reports, 05-S6 no log of phone views, 05-S7 favorites reveal non-public listings.
Important (functions): 05-Q1/Q2 saved searches lose listings and crash on a broken filter, 05-Q3/Q4 price filter without currency and a 500 on garbage, 05-Q5 promotion for hidden listings, 05-Q6/Q7 no free renewal and no return from hidden, 05-Q9 no notifications about reports/new pending, 05-Q10 «owner» on the frontend by name, 05-Q11 no publication of C2C to the Telegram channel.
Configuration: 05-C1 placeholder tariff prices without a demo mark, 05-C2 no valid_from/valid_to, 05-C6 no LAUNCH_CHECKLIST.
Moderation is done by any staff member via admin; there is no separate moderator role.
