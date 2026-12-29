# Status of all reviews and brainstorms as of 2026-12-15

Past audits, reviews and brainstorms are checked against the code of `main` (`c0bb834`). Open items are recorded in `ROADMAP.md`.

## Main points

- **The backend is 98% ready for the launch of WAVE-1, 66% for the tasks of WAVE-2 and 56% for the whole plan** with stages 9–12. Method — below.
- **The launch is not held up by the code.** It needs a server, a domain, keys, texts, rates from the broker and the forwarder's price list.
- **WAVE-2 is held up by the code:** 4.9, 5.2, 5.3, 8.1, 8.3, 4.11, 4.12, 8.8, 7.7b and the tails of 10.26, 10.32.
- **The site brainstorm is almost entirely not in `main`.** Part of the code is in the open PR #109, which conflicts with `main`.

## How it was checked

- The status "done" is set by code, a test or a commit. The exception is actions outside the code (drills on the server, reissuing the token): there the proof is an entry in `PROGRESS.md` or the owner's words.
- The code was searched by `code-scout` agents; disputed items were re-checked separately. This is reading of the code: tests and e2e were not run again.
- CI of the last commit of `main` is green: run 49445921756, 2026-12-15.
- Sources overlap, so one problem can stand in several tables. The sum of the rows is the number of checked items, not of different problems.
- Two local owner's documents are not in git. For them only the topics that have a task in the public `ROADMAP.md` are listed here; the rest is not transferred and is not included in the totals.

Statuses:

- **done**;
- **partial**;
- **partial (closed by flag)** — not fixed, but the module is off and unavailable to people;
- **open** — can be done;
- **waiting for owner** — a decision, data or an external condition is needed;
- **rejected or outdated**.

## Summary

| Source | Total | Done | Partial | Closed by flag | Open | Waiting for owner | Rejected or outdated |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1. Audit register, critical and important (`24_TRACEABILITY.md`, reports 01–13) | 166 | 143 | 3 | 15 | 3 | 2 | 0 |
| 2. Security audit (`SECURITY_AUDIT_2026-10-25.md`) | 78 | 74 | 1 | 2 | 1 | 0 | 0 |
| 3. Project review (`41_REVIEW_2026-11-11.md`, 30 tasks of stage 10) | 30 | 25 | 2 | 0 | 0 | 3 | 0 |
| 4. Project review (`REVIEW_2026-11-16.md`) | 41 | 27 | 1 | 0 | 9 | 1 | 3 |
| 5. Frontend audit (`FRONTEND_MODERN_WEB_2026-11.md`) | 18 | 1 | 4 | 0 | 13 | 0 | 0 |
| 6. Bugs found (`BUGS_FOUND.md`) | 8 | 2 | 1 | 0 | 2 | 2 | 1 |
| 7. Closed business brainstorm 2026-11 (local owner's document) | 23 | 8 | 1 | 0 | 3 | 11 | 0 |
| 8. Closed tools brainstorm 2026-11 (local owner's document) | 16 | 6 | 1 | 0 | 5 | 4 | 0 |
| 9. Site brainstorm 2026-11 (`2026-11-brainstorm/01–05`, summary and plan) | 38 | 1 | 2 | 0 | 16 | 18 | 1 |
| 10. Spec of the import catalogue (`SPEC_IMPORT_CATALOG_2026-11.md`) | 8 | 1 | 0 | 0 | 0 | 7 | 0 |
| 11. Questions (`QUESTIONS.md`, `ANSWERS.md`) | 4 | 3 | 0 | 0 | 0 | 0 | 1 |
| **Total** | **430** | **291** | **16** | **17** | **52** | **48** | **6** |

### Checked only by linking to tasks

These items were not checked one by one in the code and are not included in the sum above.

| Source | Total | Task closed | Task open, partial or frozen | Other |
|---|---:|---:|---:|---|
| Desirable and C findings (`31_LEFTOVERS.md`) | 282 | ≈215 | ≈40 | 14 — stage 9, 13 — decided not to do |
| Reference items of the level «Launch» (`31_PARITY_A_B.md` … `39_PARITY_Q_R.md`) | 207 | 174 | 31 | 2 — task not needed |

Reference items of the level «Growth» were moved to stage 9 (9.1–9.48) and were not counted separately. Reports 20–23, 30 and 40 are summaries: their findings went into the register, tasks or owner's decisions. `docs/archive/` — outdated versions, were not analysed.

## Backend readiness

**Method.** Taken are the ROADMAP tasks with a server part: Django, Celery, bot, database, server and deploy.

1. Weight of a task = size × backend share.
2. Size of stages 0–8 — the "Sess." column. In stages 10–12: S = 0.5, S–M = 0.75, M = 1, M–L = 1.5, L = 2.
3. In stage 9 there are no sizes; they were estimated here, default 1.
4. Backend share: 1 — mostly server, 0.5 — server and frontend, 0 — only frontend, texts or decisions.
5. Done task — 100%, not started — 0%. Partial: 9.55 — 80%; 7.5, 9.51, 9.57, 10.20, 10.26 — 75% each.

Shares, stage 9 sizes and partial percentages are expert estimates, so the accuracy of the totals is a few percent. Stage 13 is almost entirely frontend and is not included in the calculation.

| What we count | Done, units | Total, units | Readiness | Tasks closed |
|---|---:|---:|---:|---:|
| (a) Launch of WAVE-1 | 73.05 | 74.75 | **97.7%** | 59 of 62 |
| (b) WAVE-2, its tasks only | 21.50 | 32.50 | **66.2%** | 18 of 29 |
| WAVE-1 and WAVE-2 together | 94.55 | 107.25 | 88.2% | 77 of 91 |
| (c) Whole plan with stages 9–12 and frozen | 103.49 | 184.38 | **56.1%** | 87 of 176 |

What holds the remainder:

| Remainder | Units | Type |
|---|---:|---|
| WAVE-1: 2.20 (1.0) — forwarder's price list; 7.5 (0.5) and 9.55 (0.2) — server, domain, accounts | 1.70 | external conditions |
| WAVE-2: 5.2 and 8.8 (2.0 each); 4.11, 4.12, 5.3, 8.1, 8.3 (1.0 each); 10.32 (0.75); 4.9 and 7.7b (0.5 each); 10.26 (0.25) | 11.00 | code |
| Stage 11 | 14.50 | first the owner's and lawyer's decision (11.1), then code |
| Frozen: 2.9, 2.10, 2.11, 3.3 | 5.50 | owner's decision |
| Stage 9 without 9.55, the rest of stage 10 and stage 12 | 48.19 | code after launch; part waits for the owner |

After the calculation, rows 9.60 and 10.35 were added to ROADMAP, and 4.11, 9.25, 9.52 and 12.2 were supplemented (ideas from `docs/audit/43_COMPETITORS_2026-12-15.md`). They are not counted in the percentages.

98% is the readiness of the code and server scripts. It is still too early to open the site: the items «Minimum before launch» in `docs/LAUNCH_CHECKLIST.md` are done by the owner.

## What is recorded in ROADMAP

- **New rows:** 9.59, 10.31–10.34, 11.17, 13.27, 13.28. Row 11.16 was added after the fact: the palette was made, but it was not in the plan.
- **Closed:** 10.4 (PR #38 merged 2026-11-17). **Partial:** 10.26.
- **Supplemented:** 3.2b, 5.2, 9.16, 9.31, 9.34, 9.57, 10.27, 11.1, 11.10.
- The order of the WAVE-2 critical path was not changed. 10.26 and 10.32 must be closed before C2C is opened.
- Questions to the owner — section "Questions to the owner (cross-check of the reviews of 2026-12-15)" in `ROADMAP.md`.

### Top 5 open

1. **10.26 and 10.32** — security tails before opening C2C.
2. **4.9** — unsubscribe with one link and `/me/payments`.
3. **5.2 → 5.3** — posting to the Telegram channel: `message_id` is not saved, so the post cannot be updated or removed.
4. **8.1 and 8.3** — the brand reference and the ad fields; the next catalogue tasks depend on them.
5. **10.31** — tails of the backend review.

## Tables

The "ROADMAP" column — the task in which the item is done or recorded.

### 1. Audit register, critical and important (`24_TRACEABILITY.md`, reports 01–13)

| Item | Essence | Status | Evidence | ROADMAP |
|---|---|---|---|---|
| 12-Q8 | Two venvs, no celery in venv/: manage.py test fails (important) | done | `scripts/test-backend.sh` uses `.venv` | 0.1 |
| 12-Q14 | CRLF in entrypoint.sh, no .gitattributes: backend on Windows in a restart loop (important) | done | .gitattributes:2-4 eol=lf for `*.sh` and docker/*; `\r` not found in `docker/entrypoint.sh` | 0.1 |
| 13-S9 | Tests without a mock of the paid API: with a key in .env there will be real requests (important) | done | `core/test_runner.py:69` | 0.2 |
| 13-Q1 | False-green e2e "form is not sent without consent" (important) | done | `frontend/e2e/register.spec.ts:23` | 0.3 |
| 13-Q2 | False-green e2e "empty form" of the calculator (important) | done | `frontend/e2e/negative.spec.ts:166–177` | 0.3 |
| 13-Q5 | False-green test_phone_not_in_list_response (important) | done | `local_listings/tests.py:109-117` the ad is created ACTIVE directly, the phone is checked | 0.3 |
| 13-Q6 | TestAuctionFeeBoundary does not check the tier boundaries (important) | done | `pricing/tests.py:574–584` | 0.3 |
| 13-Q13 | The tariff cache survives a transaction rollback: hidden dependence on order (important) | done | `pricing/tests.py:16,544` the classes inherit CleanCacheTestCase | 0.2 |
| 13-Q18 | No authorized e2e, no mobile project, no Firefox/WebKit (important) | done | `frontend/playwright.config.ts:58–82`, `frontend/e2e/a11y.spec.ts:107` | 0.4, 0.5 |
| 01-S1 | JWT access/refresh (7 days) in localStorage, no httpOnly cookie (critical) | done | `users/views.py:97-149` cookie-auth; `frontend/lib/auth-context.tsx:43-44` only removeItem | 1.3 |
| 01-S2 | No limit on sign-in attempts per account and no temporary lock (critical) | done | `core/settings.py:277-279`; `users/views.py:112-145` lockout.is_locked/reserve_attempt | 1.5 |
| 05-S1 | Photo type only by the client's content-type: stored XSS via /media/ (critical) | done | `core/uploads.py:113-160`; `nginx/templates/media-location.conf.template:1-7` — type by content, nosniff, sandbox, attachment | 1.10 |
| 05-S2 | EXIF/GPS not removed from ad photos (critical) | done | `core/uploads.py:153-159` — exif_transpose and re-save without EXIF | 1.10 |
| 08-S1 | access and refresh JWT in localStorage (critical) | done | `frontend/api/client.ts:4`; `frontend/lib/auth-context.tsx:41-48` — httpOnly cookie, legacy tokens are cleared | 1.4 |
| 08-Q1 | Refresh does not save the rotated token and races: logs out after 15–30 min (critical) | done | `frontend/api/client.ts:54-84` — single-flight refresh and Web Lock between tabs | 1.4 |
| 11-S1 | The owner of PII is not specified (name, EDRPOU, address), issue #10 (critical) | done | `frontend/components/legal/LegalPage.tsx:20` (values entered by the owner) | 1.12 |
| 11-S2 | Rights to deletion/export are declared in privacy, no mechanism (critical) | done | `frontend/app/me/data/page.tsx:36–122`, `frontend/app/privacy/page.tsx:133` | 1.8 |
| 12-S1 | Real Telegram bot token in the public repository (critical) | done | file not in git (`.gitignore:69`); token reissued by the owner | 1.1 |
| 13-S1 | listing-buyers returns buyers' email/full name, no tests at all (critical) | done | `deals/tests.py:343` ListingBuyersAPITest; `deals/serializers.py:16-23` without email | 1.9 |
| 01-S3 | No password reset/change and no revocation of all sessions (important) | done | `users/urls.py:37,42-44` logout-all, password-reset, password-change | 1.7 |
| 01-S4 | Email is not confirmed, is_email_verified not used (important) | done | `core/settings.py:307` EMAIL_VERIFICATION_REQUIRED=true; `users/permissions.py:48-59` | 1.6 |
| 01-S5 | No captcha/anti-bot on registration, sign-in, dealer application (important) | done | `integrations/captcha.py:160` require_captcha; `users/views.py:118,243` | 1.6 |
| 01-S6 | No account deletion and no data export (important) | done | `users/urls.py:46,48` cancel-deletion, me/export; `users/services.py:247` schedule_account_deletion | 1.8 |
| 01-S7 | No broker role (important) | done | `users/models.py:57,154-155` Role.BROKER, is_broker | 1.2 |
| 01-S8 | DEFAULT_PERMISSION_CLASSES = AllowAny globally (important) | done | `core/settings.py:350-352` DEFAULT_PERMISSION_CLASSES=IsAuthenticated | 1.2 |
| 01-Q1 | token_blacklist is never cleaned (flushexpiredtokens/clearsessions) (important) | done | `core/settings.py:763-766` flush-expired-tokens-daily; `users/tasks.py:15` | 1.7 |
| 01-Q2 | Approving a dealer through the admin form bypasses the service (important) | done | `users/admin.py:257` approve_application instead of a direct edit | 1.2 |
| 01-Q3 | Role is chosen at registration and is decorative: two sources of truth for rights (important) | done | `users/serializers.py:44`: the role from the request is ignored, only an admin action changes it | 1.2 |
| 02-S6 | Leads have no viewer by role: there is no broker role (important) | done | `users/models.py:57` broker role; `leads/views.py` uses IsBroker | 1.2, 2.4 |
| 04-S4 | VehicleImage/TrackingEvent photos: no EXIF cleaning, no limit, no safe names; tracking photos are public (important) | done | `core/uploads.py:7-8,153` EXIF/uuid/limits; `vehicles/models.py:45`; `shipments/models.py:94` private storage | 1.10 |
| 05-S3 | owner_name reveals the local part of the email in the public list and SSR (important) | done | `local_listings/serializers.py:156-157` — owner_name via public_display_name | 1.9 |
| 06-S5 | Counterparty's email in deals, chat, buyers list, notifications (important) | done | `deals/serializers.py:17` — the counterparty only shows a public name; no email found in messaging | 1.9 |
| 06-S9 | All is_staff see the dialogues of import lots; there is no broker role (important) | done | `messaging/services.py:32-37` — import dialogues only for broker and admin | 1.2 |
| 08-S2 | Logout does not revoke refresh (token/logout is not called) (important) | done | `frontend/lib/auth-context.tsx:118-123` — logout calls /auth/token/logout/ | 1.4 |
| 08-S3 | No CSRF infrastructure for cookie authentication (important) | done | `frontend/api/client.ts:43-46` — X-CSRFToken on unsafe methods | 1.3 |
| 08-S4 | Registration without email confirmation and without captcha (important) | done | `frontend/app/register/page.tsx:9,67,172-173`; `users/views.py:257` — captcha and confirmation email | 1.6 |
| 08-S5 | No UI for password reset/change and logout from all devices (important) | done | `frontend/app/me/security/page.tsx:24,40`; `frontend/app/password-reset/page.tsx` — password change, logout from all devices | 1.7 |
| 08-S6 | No UI for account deletion and data export (important) | done | `frontend/app/me/data/page.tsx:36-122` — account deletion and data export | 1.8 |
| 08-Q2 | apiFetch redirects to /login on any 401, including for a guest (important) | done | `frontend/api/client.ts:98-112` — 401 does not redirect, the auth:expired event is sent | 1.4 |
| 08-Q8 | No broker role and no broker cabinet with lead statuses (important) | done | `frontend/app/me/MeDashboard.tsx:109-112`; `frontend/api/leads.ts:15-31` — broker cabinet /broker/leads | 2.4 |
| 08-Q9 | No profile editing (name, phone), although the API exists (important) | done | `frontend/app/me/profile/page.tsx:50` — name and phone editing via meApi.profile.update | 1.8 |
| 09-S1 | JWT in localStorage (import frontend) (important) | done | `frontend/api/client.ts:1-12` session only in httpOnly cookie, no tokens in JS | 1.4 |
| 09-Q7 | An expired token kicks an anonymous user out of the calculator to /login (important) | done | `frontend/api/client.ts:9` 401 does not redirect, throws ApiError and auth:expired | 1.4 |
| 10-S1 | owner_name with part of the email gets into the SSR HTML and the catalogue (important) | done | `local_listings/serializers.py:156-157` owner_name via `users/display.py` public_display_name, without email | 1.9 |
| 10-S2 | Tokens in localStorage for all calls of the C2C package (important) | done | `frontend/api/client.ts` cookie-only authentication, no tokens in localStorage | 1.4 |
| 10-S3 | listing-buyers gives the seller the buyers' emails (important) | done | `deals/serializers.py:16-23` the counterparty gives only id and display_name | 1.9 |
| 11-S3 | The list of collected data in privacy does not match the models (important) | done | `frontend/app/privacy/page.tsx:50–104` (lawyer reviews it) | 1.12 |
| 11-S4 | Third-party recipients and cross-border transfer are not named (important) | done | `frontend/app/privacy/page.tsx:100–109` | 1.12 |
| 11-S5 | The cookie page fixes storing JWT in localStorage (important) | done | `frontend/app/cookies/page.tsx:85-86` describes httpOnly access/refresh; JWT in localStorage is not described | 1.4 |
| 11-S6 | No retention period for PII and no right to complain to the Ombudsman (important) | done | `frontend/app/privacy/page.tsx:129`, `:150` | 1.12 |
| 13-S2 | me/calculations, me/shipments, me/trusted-shops, dealers/application without 401/isolation tests (important) | done | `tests/test_authz_matrix.py:700` | 1.11 |
| 13-S3 | confirm/cancel/review of a deal by outsiders via the API not checked (important) | done | `deals/tests.py:315–355` | 1.11 |
| 13-S4 | mark-read of someone else's id, someone else's saved search, DELETE telegram/link without 401/403 tests (important) | done | `tests/test_favorites_notifications_saved_searches.py:65`, `:138` | 1.11 |
| 13-S7 | No tests for the requirements of §3 (cookie/CSRF, password reset, sign-in limit, etc.) (important) | done | `tests/test_authz_matrix.py:513–700` | 1.11 |
| 13-S8 | No tests for the size limit, content substitution, EXIF on photo upload (important) | done | `local_listings/tests.py:597` | 1.10 |
| 02-Q1 | No lead after the calculation, no broker notification and statuses (critical) | done | `leads/notify.py:46`, `leads/tasks.py:48` | 2.1 |
| 04-S1 | listings/create is open to any logged-in user: publication on any lot without moderation (critical) | done | `listings/views.py:91` ListingCreateView permission IsBrokerOrAdmin | 2.8 |
| 07-Q2 | No leads to the broker in Telegram: no model, role, chat_id (critical) | done | `leads/notify.py:46`, `leads/tasks.py:48` | 2.2 |
| 09-Q1 | No lead after the calculation: no form, no endpoint, no model (critical) | done | `frontend/components/calculator/CalcBreakdown.tsx:4,126,142` LeadCta and LeadForm after the calculation | 2.1, 2.3 |
| 09-Q2 | Lots from the B2B board open as 404 (the SSR of a lot is anonymous) (critical) | partial (closed by flag) | `frontend/app/listings/[id]/page.tsx:64` requireModule('lots'); LOTS_ENABLED=false in `core/settings.py:283` | 2.9 |
| 02-S1 | The calculator's 500 response gives str(exc) to the client (important) | done | `pricing/views.py:145-150` generic response, str(exc) only in the log | 2.6 |
| 02-S2 | Anonymous /calculate/ writes a Calculation without its own throttle and cleanup (important) | done | `pricing/views.py:138-139` scoped throttle; `pricing/tasks.py:35-51` purge; `core/settings.py:728` | 2.6 |
| 02-Q2 | The pension contribution bracket is chosen by the auction price, not by the base (important) | waiting for owner | rule in the DB (`pricing/calculator.py:429`, `:528`); the values are confirmed by the broker | 2.5 |
| 02-Q3 | EV/PHEV excise is always 0: no battery_capacity_kwh (important) | done | `pricing/serializers.py:68-72` mandatory capacity; `calculator.py:241` excise by kWh | 2.5 |
| 02-Q4 | When tariff periods overlap, an old/random record wins, no validation (important) | done | `pricing/calculator.py:465-470` priority by valid_from; `pricing/models.py:34-56` clean() checks overlaps | 2.5 |
| 02-Q5 | The rate fallback takes the newest rate, not the previous one (important) | done | `pricing/calculator.py:521-525` the rate not later than the calculation date | 2.5 |
| 02-Q6 | Tariff selection is in the view, not in the service (CLAUDE.md §1) (important) | done | `pricing/views.py:159` select_rates from `calculator.py` | 2.5 |
| 02-Q7 | Customs value without delivery to the UA border (legally not checked) (important) | waiting for owner | the pension base — a rule setting (`pricing/calculator.py:260–290`); confirmed by the broker | 2.5 |
| 04-S2 | /api/v1/vehicles/ publicly returns the VIN of wholesale and container cars (important) | done | `vehicles/views.py:14-29` visible_vehicles: only cars with a listing | 2.8 |
| 04-S3 | Legacy /api/calculate/ is public, hardcoded rates, float, no is_estimate (important) | partial (closed by flag) | `core/urls.py:50-57` under LEGACY_CARS_API_ENABLED `(core/settings.py:290`, default false); float and hardcoding in `cars/views.py:29-37` remain | 2.8 |
| 04-Q1 | max_price=abc drops the public catalogue with 500 (important) | done | `listings/views.py:18-20` filter via DRF; `listings/serializers.py:86` DecimalField | 2.8 |
| 04-Q2 | No notifications about container status; the admin bypasses VALID_TRANSITIONS (important) | partial (closed by flag) | `core/settings.py:286` SHIPMENTS_ENABLED=false; `shipments/admin.py:57-62` the admin changes status bypassing can_transition_to | 2.10 |
| 04-Q3 | An expired urgent buyout stays at the top of the B2B board (important) | partial (closed by flag) | `listings/views.py:110`; B2B is off | 2.9 |
| 09-S2 | B2B on the client is checked by the self-selected role, not is_staff (important) | done | `frontend/app/b2b/page.tsx:17` access by is_verified_dealer/is_admin_role, not by role | 1.2 |
| 09-S3 | Copart/IAAI photos are proxied and go into og:image without attribution (#11) (important) | partial (closed by flag) | `frontend/app/listings/[id]/page.tsx:64` lots give 404 when LOTS_ENABLED is off | 2.11 |
| 09-C1 | Calculator reference data (auctions, ports, locations, fuel) is hardcoded in the frontend (important) | done | `frontend/app/calculator/page.tsx:305` reference data is taken via pricingApi.options() | 2.6 |
| 09-C2 | Labels «Пошлина 10%», «НДС 20%» are hardcoded in the frontend (important) | done | `frontend/components/calculator/CalcBreakdown.tsx`: no rows «Пошлина 10%»/«НДС 20%» (grep) | 2.6 |
| 09-C3 | The demo banner is controlled by the build flag NEXT_PUBLIC_DEMO_MODE, not by the data (important) | done | `frontend/components/ui/DemoBanner.tsx:4` and `calculator/page.tsx:203` shown by data.is_demo | 2.6 |
| 09-Q3 | «Порахувати вартість» substitutes the retail price as the auction price in USD (important) | done | `frontend/components/listings/ListingDetail.tsx:139-145` the lot price is not passed to the calculator | 2.6 |
| 09-Q4 | No battery capacity field: EV excise is always 0 (important) | done | `frontend/app/calculator/page.tsx:92-94` battery capacity field with validation | 2.5 |
| 09-Q5 | The breakdown has no delivery in UA, no broker services, no rate dates and tariffs (important) | done | `pricing/calculator.py:261`, `:264` | 2.7 |
| 09-Q6 | Calculator errors as raw JSON, a 422 is not turned into "not configured" (important) | done | `frontend/app/calculator/page.tsx:192-194` describeCalcError and field highlighting instead of raw JSON | 2.6 |
| 09-Q8 | The dealer application reads err.detail instead of err.data: 409/field errors are not visible (important) | partial (closed by flag) | DEALERS_ENABLED=false in `core/settings.py:285`; the dealer application is not open | 2.9 |
| 09-Q10 | B2B: 403/500 errors are shown as "no lots", no pagination and filters (important) | partial (closed by flag) | B2B_ENABLED=false in `core/settings.py:284`; the B2B page is not served | 2.9 |
| 13-S5 | No test for a VIN leak through /api/v1/vehicles/ (important) | done | `vehicles/tests.py:204–223` | 2.8 |
| 03-S1 | The Opendatabot key leaks into the JSON response and the DB cache through the httpx error text (critical) | done | `integrations/providers.py:245,432` mask_secrets(str(exc)) in the log; `views.py:191-196` errors are not cached | 1.1 |
| 03-S2 | The raw registry response (raw, owners) is given to all logged-in users and stored indefinitely (important) | partial (closed by flag) | `integrations/views.py:33` VinReportsFlagMixin 404 when VIN_REPORTS_ENABLED=false; raw was not checked when enabled | 3.2 |
| 03-S3 | VIN/number without regex: the external API request URL can be changed (important) | partial | VIN: `integrations/validators.py:5`; car number — no, the module is off | 3.2b |
| 03-S5 | upload_lot_photos: no size limit, no type check, no EXIF removal (important) | done | `integrations/management/commands/upload_lot_photos.py:17` sanitize via `core/uploads.py` | 1.10 |
| 03-C1 | Placeholders in .env.example include real mode with a wrong key (important) | done | .env.example:157-167 placeholders are empty, OPENDATABOT_MODE=off | 3.1 |
| 03-Q1 | RegistryReport caches errors and demo responses forever (important) | partial (closed by flag) | `integrations/views.py:191`: errors are not cached; the module is off | 3.2 |
| 03-Q2 | A repeated import of a lot creates a second ad for the same Vehicle (important) | partial (closed by flag) | `integrations/importer.py:35-48` update_or_create by VIN; import is frozen (LOTS_ENABLED) | 3.3 |
| 03-Q3 | A non-numeric year/engine/mileage in a lot gives 500 (important) | partial (closed by flag) | `integrations/providers.py:359`; import is frozen | 3.3 |
| 03-Q4 | VinReportView mixes real Opendatabot data with a stub under demo:true (important) | partial (closed by flag) | `integrations/views.py:33` flag; `views.py:78-99` the demo stub is written to VinReport | 3.2 |
| 03-Q5 | autoretry_for does not catch httpx errors: retries do not work (important) | partial | `integrations/tasks.py:87` done; lot import (`:43`) is frozen | 3.3 |
| 03-Q6 | Apify without a token gives 400 "VIN required" instead of "not configured" (important) | partial (closed by flag) | `integrations/providers.py:404`; import is frozen | 3.3 |
| 06-S1 | With an empty LIQPAY_PRIVATE_KEY the callback can be forged, payment → completed (critical) | done | `payments/liqpay_client.py:104-106` — without LIQPAY_PRIVATE_KEY an exception is raised, forgeries do not pass | 4.1 |
| 06-S2 | Checkout: amount and someone else's listing_id come from the client, a 0.01 payment changes status (#24) (critical) | done | `payments/serializers.py:10-17`; `payments/views.py:70-78` — amount and listing are taken on the server | 4.1 |
| 10-Q1 | Editing an ad erases the seller's phone (critical) | done | `frontend/components/local/LocalListingForm.tsx:294,298-299` the phone is not sent on editing; only changed fields are sent | 4.2 |
| 05-S4 | Moderation bypass: editing an expired ad + RENEW makes it active at once (important) | done | `local_listings/views.py:532-558` — editing an expired/hidden ad goes to re-moderation | 4.3 |
| 05-S5 | Hard deletion of an ad cascades to deals, reviews and reports (important) | done | `deals/models.py:22` PROTECT; `reports/models.py:28` PROTECT — deals and reports are not deleted by cascade | 4.3 |
| 05-S6 | Showing the phone is not logged, mass collection of numbers cannot be detected (important) | done | `local_listings/views.py:606` — contact log: record_contact_view, order of checks | 4.5 |
| 05-S7 | Favorites reveal non-public (pending/hidden) ads (important) | done | `favorites/serializers.py:15-22` — is_local_visible, hidden ones are not given | 4.4 |
| 05-Q1 | A saved search loses ads approved after the task started (important) | done | `saved_searches/tasks.py:64-71` — since by published_at (moderated_at or created_at) | 4.4 |
| 05-Q2 | A malformed saved-search filter JSON breaks the whole mailing task (important) | done | `saved_searches/serializers.py:12-30` — normalize_saved_filters validates the filter JSON | 4.4 |
| 05-Q3 | The price filter and sort compare different currencies (important) | done | `local_listings/filters.py:91-96` — price_uah in one currency for both the filter and the sort | 4.4 |
| 05-Q4 | price_min=abc gives 500 (ValidationError is not caught) (important) | done | `local_listings/filters.py:106` — an invalid price gives ValidationError (400), not 500 | 4.4 |
| 05-Q5 | Promo can be paid for a pending/hidden/sold ad (important) | done | `local_listings/views.py:768-771` — promo only for ACTIVE | 4.3 |
| 05-Q6 | Renewal of an expired ad is only paid, there is no free one (question to the owner) (important) | done | `local_listings/serializers.py:249-262` — free renewals exist (free_renewals_limit) | 4.3 |
| 05-Q7 | The owner cannot return a hidden ad to the catalogue (important) | done | `local_listings/views.py:468`, 557-558 — the owner returns hidden to active | 4.3 |
| 05-Q8 | Favorites: an invalid listing_id gives 500, no CHECK "exactly one FK" (important) | done | `favorites/views.py:30-36` — 400 on garbage; `favorites/migrations/0002_favorite_one_target_check.py` | 4.4 |
| 05-Q9 | No notifications about reports, new pending ads and hiding by report (important) | done | `reports/views.py:33`, `local_listings/tests_moderation_notify.py` | 4.5 |
| 05-Q10 | The frontend determines the owner by owner_name, the API does not return is_owner (important) | done | `frontend/app/local/[id]/LocalListingDetail.tsx:68-78`; `local_listings/serializers.py:208` — is_owner from the API | 4.2 |
| 06-S3 | The callback does not check amount/currency against Payment (important) | done | `payments/views.py:30-35` — _callback_matches checks action, currency, amount | 4.1 |
| 06-S4 | The sandbox status counts as a payment in live mode (important) | done | `payments/liqpay_client.py:120` — sandbox counts only with LIQPAY_SANDBOX (comment) | 4.1 |
| 06-S6 | No anti-spam limit on replies in an existing dialogue (important) | done | `messaging/views.py:120,128-133` — ScopedRateThrottle on replies in the dialogue | 4.7 |
| 06-S7 | result_url/server_url are set by the client: open redirect, callback diversion (important) | done | `payments/serializers.py:10-12`; `payments/views.py:46` — result_url/server_url are built by the server | 4.1 |
| 06-S8 | The callback without a row lock: repeated application of the effect, reversed does not roll back (important) | done | `payments/views.py:166` — select_for_update on the payment in the callback | 4.1 |
| 06-Q1 | ANTISPAM_MODE=hard: starting a dialogue fails with 500 (important) | done | `messaging/services.py:192-193`; `messaging/views.py:177-178` — ContactsInTextError is handled, not 500 | 4.7 |
| 06-Q2 | confirm_deal without a lock: two deals on one ad can be confirmed (important) | done | `deals/services.py:122-131` — lock on the listing and check of an already confirmed deal | 4.6 |
| 06-Q3 | propose_deal does not check the ad's status (sold/hidden/expired) (important) | done | `deals/services.py:81-86` — only ACTIVE or moderated HIDDEN | 4.6 |
| 06-Q4 | A deal cannot be proposed again after cancellation (important) | done | `deals/services.py:97`; `deals/models.py:53-56` — a cancelled deal does not block a new one | 4.6 |
| 06-Q5 | Notification errors are swallowed by except Exception: pass (important) | done | `deals/services.py:14-17` — no except Exception: pass in deals and messaging | 4.7 |
| 06-Q6 | N+1 and loading of all messages in the dialogue list without pagination (important) | done | `messaging/views.py:81-103` — pagination and subquery for the dialogue list | 4.7 |
| 10-Q2 | The owner is determined by a match of owner_name (important) | done | `frontend/app/local/[id]/LocalListingDetail.tsx:70-78` owner by the API is_owner, not by owner_name | 4.2 |
| 10-Q3 | Any saving of an active ad sends it to moderation (important) | done | `frontend/components/local/LocalListingForm.tsx:297-299` diffPayload: without changes moderation is not started | 4.2 |
| 10-Q4 | Errors of description, contact_phone, detail, 429 are not shown in the form (important) | done | `frontend/components/local/LocalListingForm.tsx:53-58` mapping of 429 and field errors to the form | 4.2 |
| 10-Q5 | An error of photo upload after creation is lost behind the success screen (important) | done | `frontend/components/local/LocalListingForm.tsx:314-316` the photo upload error is shown to the user | 4.2 |
| 10-Q6 | ReportButton reads err.detail instead of err.data: the reasons for refusal are not visible (important) | done | `frontend/components/reports/ReportButton.tsx:56-58` the reason is taken from err.data via firstDataMessage | 4.2 |
| 10-Q8 | The owner does not see their own pending/hidden ad; a sold one gives 404 (important) | done | `frontend/app/me/local-listings/page.tsx:283`; publicly only active and sold | 4.3 |
| 13-S6 | Tests fix the checkout amount from the client (#24) (important) | done | `payments/tests_liqpay_security.py:94–273` | 4.1 |
| 07-S1 | Any Listing is published at once to the official channel without moderation (critical) | partial (closed by flag) | `telegram_bot/signals.py:10-14` — gate module_enabled('lots'); no moderation check | 5.2 |
| 05-Q11 | C2C ads are not published to the Telegram channel (important) | open | `telegram_bot/tasks.py:79–110`: there is no publication of ads to the channel | 5.3 |
| 07-S2 | Wholesale lots go into the public channel when the B2B channel is empty (important) | partial (closed by flag) | `telegram_bot/tasks.py:61–64`; lots are off | 5.2 |
| 07-S3 | make/model without html.escape in HTML messages: 500 and markup substitution (important) | done | `telegram_bot/formatting.py:15-29` — values are escaped via get_text (`texts.py` not re-read) | 5.1 |
| 07-Q1 | An occupied telegram_id: IntegrityError, webhook 500 and repeats of the update (important) | done | `telegram_bot/handlers.py:155`, 162-171 — occupancy check and savepoint instead of IntegrityError | 5.1 |
| 07-Q3 | C2C ads are not published to the channel (important) | open | `telegram_bot/signals.py:7-21` — C2C (LocalListing) is not published to the channel, as 05-Q11 | 5.3 |
| 07-Q4 | No message_id of the post: it cannot be deleted or updated, duplicates cannot be prevented (important) | open | `telegram_bot/tasks.py:79–110` does not save `message_id` | 5.2 |
| 07-Q5 | .delay() in post_save without on_commit; in eager mode sleep(3) inside the request (important) | partial | `telegram_bot/signals.py:21` — on_commit is there; `telegram_bot/tasks.py:108` time.sleep(3) remains | 5.2 |
| 07-Q6 | The webhook is synchronous, without update_id deduplication; an exception gives 500 and repeats (important) | done | `telegram_bot/views.py:122-139` — update_id deduplication via cache.add, 200 on error | 5.1 |
| 08-Q4 | The mobile header has no hamburger menu, navigation is hidden (important) | done | `frontend/components/layout/Header.tsx:48,100` — mobile menu MobileNav | 6.1 |
| 08-Q5 | Messages are not adaptive: the dialogue list has a fixed width (important) | done | `frontend/app/me/messages/page.tsx:216` — the dialogue list is w-full on mobile | 6.1 |
| 08-Q6 | API errors in the cabinet are disguised as an empty state (important) | done | 9 files `frontend/app/me/*/page.tsx` — ErrorState instead of the empty state | 6.2 |
| 08-Q7 | Optimistic changes on error, create/delete without try/catch (important) | done | error handling on all pages of `frontend/app/me/` | 6.2 |
| 10-Q7 | Empty and error states of C2C are silent or render null (important) | done | `ErrorState` and `EmptyState` in `frontend/app/me/`, `frontend/app/local/[id]/edit` | 6.2 |
| 11-Q1 | The sitemap takes only the first page of each list (important) | done | `frontend/app/sitemap.ts:19-38` fetchAll goes through page=N up to the limit | 6.3 |
| 11-Q2 | The lot URLs in the sitemap do not match the canonical (important) | done | `frontend/app/sitemap.ts:74` and `frontend/app/listings/[id]/page.tsx:69` both via listingSlug | 6.3 |
| 11-Q3 | Double suffix «\ (important) | done | `frontend/app/layout.tsx:31`, `frontend/lib/seo.ts:19` | 6.3 |
| 11-Q4 | robots does not close /me, /b2b, /local/new; they have no noindex (important) | done | `frontend/app/robots.ts:17-22` disallow /me, /b2b, /local/new; noindex on the pages was not checked | 6.3 |
| 12-S2 | No HTTPS: nginx only on :80, Django redirects to a non-existent https (critical) | done | `nginx/templates/server-https.conf.template:3` | 7.1 |
| 01-S9 | No CSP; HSTS in nginx is commented out (important) | done | `nginx/templates/security-headers.conf.template:8-9` HSTS and CSP; CSP_VALUE in `docker-entrypoint.d/15-afy-nginx-setup.sh:72-81` | 7.1 |
| 01-S10 | DEBUG=true in production disables SECURE_* and enables the known SECRET_KEY (important) | done | `core/settings.py:17-18` DEBUG defaults to false; `docker-compose.yml:281,312` DEBUG=false | 7.2 |
| 01-C1 | S3 is configured with settings removed in Django 5.1, media will not go to S3 (important) | done | `core/settings.py:177` STORAGES instead of the removed settings | 7.2 |
| 12-S3 | Next pages have no HSTS, CSP and other security headers (important) | done | `nginx/docker-entrypoint.d/15-afy-nginx-setup.sh:72–81`, `frontend/e2e/security-headers.spec.ts` | 7.1 |
| 12-S4 | .dockerignore lets .claude, pgdata, dump.sql into the image (important) | done | .dockerignore:5,23,25 excludes .claude/, pgdata/, dump.sql | 7.3 |
| 12-S5 | All containers run as root (important) | done | Dockerfile.backend:47 USER app; Dockerfile.frontend:44 USER node | 7.3 |
| 12-S6 | No Postgres backups at all (important) | done | `docker-compose.yml:81-84` backup service with nightly pg_dump | 7.4 |
| 12-S8 | Access logs with a query string (PII) and without rotation, no LOGGING (important) | done | `nginx/templates/default.conf.template:69–71` | 7.2 |
| 12-S9 | Throttling is bypassed by spoofing X-Forwarded-For (no NUM_PROXIES) (important) | done | `nginx/docker-entrypoint.d/15-afy-nginx-setup.sh:92–115` | 1.5 |
| 12-S13 | No error monitoring (Sentry or similar) and alerts (important) | done | `core/monitoring.py:150` (the key is connected by the owner) | 7.6 |
| 12-C1 | Some env variables read by the code are not described in .env*.example (important) | done | `core/tests_env_templates.py:176` | 7.7 |
| 12-C2 | NEXT_PUBLIC_DEMO_MODE is not passed into the Docker build of the frontend (important) | done | `core/tests_env_templates.py:206-208` test: NEXT_PUBLIC_DEMO_MODE is nowhere | 2.6, 7.7 |
| 12-Q1 | deploy.sh does not load .env, no git pull, backup, rollback (important) | done | `deploy.sh:21,247` reads .env, git pull --ff-only, --rollback | 7.5 |
| 12-Q2 | The deploy job is red on every push to main (important) | done | `.github/workflows/ci-cd.yml:495`; main is green | 7.5 |
| 12-Q4 | Incomplete healthchecks, no /healthz (important) | done | `docker-compose.yml:138,171,377` healthcheck on services, /healthz in `docker/entrypoint.sh:10` | 7.3 |
| 12-Q11 | DEPLOY_NOTES.md is outdated (SQLite, dumpdata) (important) | done | `DEPLOY_NOTES.md`: no mentions of SQLite or dumpdata (grep) | 7.5 |

### 2. Security audit (`SECURITY_AUDIT_2026-10-25.md`)

| Item | Essence | Status | Evidence | ROADMAP |
|---|---|---|---|---|
| A1 | extend_schema is separated from the class (no function between them) | done | `pricing/views.py:80` decorator, :136 class CalculateView, no def between them | 3.4 |
| A2 | smtp without a host is not «Налаштовано» in real mode | done | `integrations/email.py:79-88,101-104` _smtp_ok checks EMAIL_HOST | 3.4 |
| A3 | email backoff/retries | done | `core/settings.py:617-619` backoff 60, max 900, retries 6 | 3.4 |
| A4 | NBU rate catches network errors | done | `pricing/tasks.py:11,17` NBU_RETRYABLE includes RETRYABLE_EXCEPTIONS | 3.4 |
| A5 | stub From / noreply@localhost | done | .env.docker.example:129 empty; `integrations/email.py:69-77` _from_ok rejects localhost/example | 3.4 |
| A6 | reset links in demo/logs | done | `integrations/email.py:123-131` body is masked, subject goes to the log; `integrations/checks.py:28-34` E002 Error when DEBUG=False | 3.4 |
| A7 | NBU buttons/test letter without a separate right | done | `integrations/admin.py:88-91` _check_status_perm: superuser and the right to the page | 3.4 |
| A8 | 201 without email_sent | done | `users/views.py:262-267` body['email_sent'] in the 201 response | 3.4 |
| A9 | skipped without record_error | done | `integrations/email.py:141-145` record_error and logger.warning | 3.4 |
| A10 | empty NBU_API_URL | done | `core/settings.py:626-627` os.environ.get(...) or default | 3.4 |
| A11 | rate staleness only by USD/UAH | done | `pricing/calculator.py:679-683` oldest by USD/UAH and USD/EUR | 3.4 |
| A12 | «оновлено» by received rates, without a transaction | done | `pricing/nbu.py:66-67` transaction.atomic and the list of changed rows | 3.4 |
| A13 | rate logic in views | done | `pricing/calculator.py:673` exchange_rate_info; `views.py:247` only calls it | 3.4 |
| A14 | weak _redact | done | `integrations/email.py:53-55` scrub(mask_secrets(text)) | 3.4 |
| A15 | no assertNotIn and no tests for A2/A4 | done | `integrations/tests_email.py:285`, `pricing/tests_rates_provider.py:236` assertNotIn; the mutation was not run | 3.4 |
| B1 | renewal/editing of an expired ad bypasses moderation | done | `local_listings/serializers.py:533-536` edit → PENDING; `services.py:190` EXPIRED in REMODERATED_STATUSES | 4.3 |
| B2 | photos in active without moderation | done | `local_listings/views.py:524,564,576` send_back_to_moderation on add, delete, is_primary | 4.3 |
| B3 | hidden ads in favorites | done | `favorites/views.py:78-81` visibility check before get_or_create, otherwise 404 | 4.4 |
| B4 | listing_id garbage → 500 | done | `favorites/views.py:31-36` serializer, 400; :80 404 for a missing one | 4.4 |
| B5 | filters not validated, mailing fails | done | `saved_searches/serializers.py:12-31,48-52` schema and limit; `saved_searches/tasks.py:33` try per search | 4.4 |
| B6 | price_min=abc → 500 | done | `local_listings/serializers.py:617` DecimalField, validation before the filter (`filters.py:109`) | 2.17 |
| B7 | alert by created_at, not by publication | done | `saved_searches/tasks.py:70-71` published_at=Coalesce(moderated_at, created_at) | 4.4 |
| B8 | reports without throttling/IsEmailVerified/max_length | done | `reports/views.py:16-18` IsEmailVerified and scope reports; `reports/serializers.py:31-33` comment length | 4.13 |
| B9 | reported_user from the client, someone else's pending | done | `reports/serializers.py:21,41` the violator comes from the ad; only ACTIVE is chosen | 4.13 |
| B10 | promote without a status check | done | `local_listings/views.py:771` not ACTIVE or expired → 400 | 4.3 |
| B11 | pending → sold/hidden removes from the queue | done | `local_listings/serializers.py:485-490` from pending only hidden is allowed; sold is not allowed from pending | 4.3 |
| B12 | lists without pagination/limit | done | `favorites/views.py:69-72` pagination; `saved_searches/views.py:17-18` pagination; `serializers.py:52` limit | 4.4 |
| B13 | seller publicly in the lot catalogue | partial (closed by flag) | `listings/serializers.py:18`; lots are off | 3.3 |
| B14 | C2C_ENABLED flag was missing | done | `core/c2c.py` and `core/settings.py` refer to C2C_ENABLED; `core/tests_c2c_flag.py` exists | 6.7 |
| B15 | tests for B1–B6 | done | `local_listings/tests_moderation_notify.py:107`, `tests/test_favorites_notifications_saved_searches.py` | 4.3 |
| C1 | next < 16.4.3 (RCE) | done | `frontend/package.json:23` next 16.4.6, :41 eslint-config-next 16.5.1; the lock file and image rebuild were not checked | 1.16 |
| C2 | bot token in git history | done | file not in git; token reissued by the owner | owner |
| C3 | Pillow 12.2.0 | done | `requirements.txt:6` Pillow==13.0.0 | 1.16 |
| C4 | PyJWT 2.13.0 | done | `requirements.txt:8` PyJWT==2.15.1 | 1.16 |
| C5 | Django/DRF outdated; no audit in CI | done | `requirements.txt:2-3` Django 6.0.11, DRF 3.18.3; `.github/workflows/ci-cd.yml:175-185` pip-audit and npm audit | 1.16 |
| C6 | dump.sql, pgdata, etc. in the image | done | .dockerignore:5,17-18,23,25,27,36 excludes .claude, .env.*, pgdata, dump.sql, private_media, .coverage | 7.3 |
| C7 | no CSP, frame-ancestors; HTTPS commented out | done | `nginx/docker-entrypoint.d/15-afy-nginx-setup.sh:72–81` | 7.1 |
| C8 | root in images, dev-deps in runtime | done | Dockerfile.backend:47 USER app; Dockerfile.frontend:36-44 standalone and USER node | 7.3 |
| C9 | Redis without a password | done | `docker-compose.yml:156-158` redis-server --requirepass ${REDIS_PASSWORD} mandatory | 7.3 |
| C10 | /admin open to the internet | done | `nginx/docker-entrypoint.d/15-afy-nginx-setup.sh:179-181` allow by list and deny all; `locations.conf.template:79-83` limit_req on /admin | 7.1 |
| C11 | no permissions, actions not pinned by SHA, no fingerprint | done | `.github/workflows/ci-cd.yml:11-12` permissions contents read; actions by SHA; :533 fingerprint | 7.5 |
| C12 | dead Dockerfile in the root | done | no root Dockerfile (Glob found only docker/backup/Dockerfile) | 7.3 |
| C13 | weak default DB password | done | .env.docker.example:23 POSTGRES_PASSWORD is empty | 7.3 |
| D1 | password change revokes sessions (admin, changepassword) | done | `users/models.py:106-146` set_password → revoke_all_sessions on save; `admin.py:195-199`; `tests_hardening.py:75-88` | 1.17 |
| D2 | email case at sign-in/registration | done | `users/models.py:44` iexact, :100 UniqueConstraint(Lower('email')), `serializers.py:59` lower(), `views.py:249` iexact | 1.17 |
| D3 | validate_password without user (similarity) | done | `users/serializers.py:65-70` CustomUser(email=…) passed to validate_password | 1.17 |
| D4 | reset letters limit / "account already exists" only by IP | done | `users/throttles.py:4,22` HMAC of the address; `views.py:260` and :356 consume_email_slot | 1.17 |
| D5 | _TESTING by 'test' in argv | done | `core/settings.py:21-29` argv[1:2]==['test'] | 1.17 |
| D6 | staff edits is_superuser/groups etc. | done | `users/admin.py:140-144` PRIVILEGE_FIELDS readonly for non-superuser | 1.17 |
| D7 | phone at registration without validator | done | `users/serializers.py:56` phone validators=[UA_PHONE_VALIDATOR] in RegisterSerializer | 1.17 |
| D8 | race of two pending dealer applications | done | `users/models.py:252-253` UniqueConstraint condition pending; `services.py:53-54` IntegrityError→duplicate | 1.17 |
| D9 | safeguard does not catch connect_ex/sendto | done | `core/test_runner.py:69-81` guarded_connect_ex and guarded_sendto | 1.17 |
| E1 | demo rate at every start | done | `pricing/management/commands/seed_rates.py:138` demo only with force/demo/empty ExchangeRate | 1.18 |
| E2 | get_or_create seeds resurrect deleted rates | done | `seed_rates.py:78,84-88` _should_seed: empty table + exists by key; `seed_auction_fees.py:61-62` | 1.18 |
| E3 | broker marks others' messages as read | done | `messaging/services.py:118-128` incoming_q; :159-167 mark_as_read | 4.7 |
| E4 | dialogue list without pagination, N+1, DoS | done | `messaging/views.py:97-115` Subquery, pagination; :153 portions MESSAGES_PAGE_SIZE | 4.7 |
| E5 | reply to a closed dialogue and to a deleted recipient | done | `messaging/services.py:146–155`, `notifications/services.py:64` | 4.7 |
| E6 | double click «Написати» → 500 | done | `messaging/services.py:103-115` IntegrityError → existing dialogue | 4.7 |
| E7 | mark-read {"id":"abc"} → 500 | done | `notifications/views.py:25` IntegerField(min_value=1), :44 is_valid | 4.7 |
| E8 | watcher sees VIN/photos of someone else's cars | done | `shipments/serializers.py:31-39` explicit fields; `views.py:16-28` _visible_to(watchers) | 2.10 |
| E9 | overlapping auction tiers pass clean() | done | `pricing/models.py:59-71` tiers_overlap; :129-141 clean() ValidationError | 2.17 |
| E10 | calculation_date without a limit (future tariffs) | done | `pricing/serializers.py:55–59` | 2.17 |
| E11 | short strings stored openly in task_ledger | done | `task_ledger/sanitize.py:17-19` SAFE_ARG_NAMES; :60-66 _arg masks everything outside the allowlist | 2.17 |
| E12 | no tests for access to import dialogues | open | the missing test is recorded in ROADMAP | 10.32 |
| F1 | empty LIQPAY_PRIVATE_KEY → callback forgery | done | `payments/liqpay_client.py:106` LiqPayNotConfigured; `payments/views.py:145,153` 503 | 1.15 |
| F2 | amount/listing from the client, someone else's Listing | done | `payments/views.py:70` seller=request.user, :74-78 server price; `payments/services.py:74` seller_id check | 1.15 |
| F3 | callback without atomic, transition from COMPLETED | done | `payments/views.py:164-166` atomic+select_for_update; :180 COMPLETED is terminal | 1.15 |
| F4 | amount/currency/action not compared | done | `payments/views.py:31-35` check; :214 warning, FAILED | 1.15 |
| F5 | server_url/result_url from the client | done | `payments/services.py:20-25` build_liqpay_urls from SITE_URL; `views.py:46` client values are ignored | 1.15 |
| F6 | LIQPAY_SANDBOX defaults to true | done | `core/settings.py:486-488` default 'false'; ImproperlyConfigured branches for not DEBUG were not checked | 1.15 |
| F7 | several CONFIRMED deals on one ad | done | `deals/services.py:124-131` select_for_update, SOLD/CONFIRMED → ValueError | 4.6 |
| F8 | vin/plate in the Opendatabot URL without quote, raw/owners outward | partial (closed by flag) | `integrations/providers.py:233–235`; `VIN_REPORTS_ENABLED=false` | 3.2b |
| F9 | Telegram linking → IntegrityError → 500 | done | `telegram_bot/handlers.py:140-171` atomic, select_for_update, except IntegrityError | 5.5 |
| F10 | Telegram network errors are not retried | done | `integrations/tasks.py:43` autoretry_for OSError/ConnectionError; :97 network failure via ResilientTask | 5.5 |
| F11 | retry swallowed, time.sleep holds the worker | partial | `telegram_bot/tasks.py:98-99` Retry is re-raised; :108 time.sleep(_CHANNEL_THROTTLE_SECONDS) remains | 5.2 |
| F12 | comparison of signature and secret via != | done | `payments/liqpay_client.py:108` compare_digest; `telegram_bot/views.py:105` compare_digest | 1.15, 5.5 |
| F13 | cancel/confirm of deals without a lock | done | `deals/services.py:124,156,174` select_for_update in confirm/cancel | 4.6 |
| F14 | no tests for empty key, someone else's listing, mismatch, rollback from COMPLETED | done | `payments/tests_liqpay_security.py:94–273` | 1.15 |

### 3. Project review (`41_REVIEW_2026-11-11.md`, 30 tasks of stage 10)

| Item | Essence | Status | Evidence | ROADMAP |
|---|---|---|---|---|
| 10.1 | Full total in USD | done | `pricing/calculator.py:265-315` total_usd_full with excise/VAT; `landings/services.py:168`; `frontend/components/calculator/CalcBreakdown.tsx:111,117` «РАЗОМ»; `frontend/components/landing/LandingCalc.tsx:66`; `frontend/app/prigon/[slug]/page.tsx:109` (in ROADMAP the row is at :88, shifted) | 10.1 |
| 10.2 | /ua catalogue without a skeleton in HTML | done | `frontend/app/ua/loading.tsx` is absent (the path does not exist); `ssr.spec.ts` was not run | 10.2 |
| 10.3 | Photos from the public address | done | `frontend/lib/server-api.ts:26` publicMedia(); used in `frontend/app/listings/[id]/page.tsx:25`, `frontend/lib/landings.ts:34` | 10.3 |
| 10.4 | Merge of the branch and the production path | done | PR #38 merged 2026-11-17 | 10.4 |
| 10.5 | Minimum before launch | done | `docs/LAUNCH_CHECKLIST.md:12` «Minimum before launch», :847 «Після запуску» | 10.5 |
| 10.6 | Alerts about leads | done | `leads/tasks.py:329`, commit `1f33b05` | 10.6 |
| 10.7 | Dead ends before the lead | done | `frontend/components/ui/FallbackContact.tsx` exists; the text «Спробувати ще раз» in the file was not checked | 10.7 |
| 10.8 | Trust | done | `site_settings/migrations/0004_trust_fields.py`; `frontend/app/about/page.tsx`; `LeadSuccess.tsx` | 10.8 |
| 10.9 | Links to landings | done | `frontend/components/landing/PopularModels.tsx`, `SimilarModels.tsx`; hasLandings in `frontend/lib/landings.ts`, used by `frontend/app/layout.tsx:49` | 10.9 |
| 10.10 | Landings without thin content | done | `landings/models.py:132` min_text_chars; `landings/services.py:188-194` threshold check | 10.10 |
| 10.11 | Accounting of the commission | waiting for owner | there are no commission fields: `leads/models.py`, `deals/models.py` | 10.11 |
| 10.12 | Lead form in two steps | done | `frontend/components/leads/LeadForm.tsx`, commit `024caac` | 10.12 |
| 10.13 | Duplicate leads | done | `leads/views.py:55-60` Idempotency-Key; `leads/migrations/0012_lead_idempotency_duplicates.py`; `core/settings.py:837` LEAD_DUPLICATE_WINDOW_MINUTES | 10.13 |
| 10.14 | Second chance | waiting for owner | no link to the calculation and no consent text | 10.14 |
| 10.15 | Funnel events | done | `metrics/migrations/0003_funnel_event_keys.py:16` lead_form_start, lead_submit_error | 10.15 |
| 10.16 | API resilience | done | `core/throttles.py:45`, commit `05020b2` | 10.16 |
| 10.17 | Calculator convenience | done | `pricing/migrations/0012_place_names_uk.py`; `frontend/lib/format.ts` (formatUsd/formatUah per ROADMAP); e2e not run | 10.17 |
| 10.18 | Header and mobile details | done | `frontend/lib/plural.ts`, `frontend/lib/labels.ts` exist | 10.18 |
| 10.19 | Backup recipient | done | `leads/migrations/0013_lead_backup_chat_id.py`; `leads/tests_backup_recipient.py` | 10.19 |
| 10.20 | Mandatory alerts | partial | `core/launch.py:140` BACKUP_HEARTBEAT_URL; `docker/backup/backup.sh:199-200` ping only on success; `docs/RUNBOOK.md:43` redis-cli fixed; TLS alert — none | 10.20 |
| 10.21 | Cleanup | done | files "nginx;C" and kompas.html in the root do not exist (Glob) | 10.21 |
| 10.22 | Saved searches | done | `saved_searches/tasks.py:32-41` try/except per record, SoftTimeLimitExceeded separately | 10.22 |
| 10.23 | Phone in the ad | done | `local_listings/serializers.py:267` effective_contact_phone/verified_phone; `telegram_bot/handlers.py:47-60` /unlink; `handlers.py:166-168` reset of verified_phone | 10.23 |
| 10.24 | Catalogue on mobile | done | commit `b723837` | 10.24 |
| 10.25 | Ad submission | done | commit `8e6024a` | 10.25 |
| 10.26 | C2C gate | partial | ready: 4.3a, 4.4, 4.6; remaining `local_listings/views.py:483`, `users/oidc_views.py:139` | 10.26 |
| 10.27 | Cleanup by term | waiting for owner | only anonymous calculations are cleaned (`pricing/tasks.py:49`); the terms are the owner's | 10.27 |
| 10.28 | Axe on public pages | done | `frontend/e2e/a11y.spec.ts`, commit `d9cce8c` | 10.28 |
| 10.29 | Tips and a place for VIN | done | `site_settings/migrations/0005_listing_check_tips.py`; `frontend/components/calculator/PartnerVinLink.tsx:27` place for the VIN check | 10.29 |
| 10.30 | Security review | done | commit `57787ef` | 10.30 |

### 4. Project review (`REVIEW_2026-11-16.md`)

| Item | Essence | Status | Evidence | ROADMAP |
|---|---|---|---|---|
| 1 | expires→expire_seconds in CELERY_BEAT_SCHEDULE | done | `core/settings.py:703-725` only expire_seconds; `core/tests_celery_config.py:7-18` | — |
| 2 | tariff cache reset via on_commit | done | `pricing/cache.py:141-150` _delete_on_commit via transaction.on_commit | — |
| 3 | callback does not move COMPLETED to FAILED | done | `payments/views.py:178-180` COMPLETED is final, non-REVERSED is ignored | — |
| 4 | deleted ad/tariff before the callback: log, no applied_at | done | `payments/services.py:91` logger.error; :172,:188 applied_at is not set | — |
| 5 | ExchangeRate.rate > 0 | done | `pricing/models.py:382` CheckConstraint rate__gt=0 | — |
| 6 | outdated rate: pass exchange_rate_info | done | `pricing/calculator.py:673-691`; `landings/services.py:167` passes it on; no block, only a flag | — |
| 7 | engine_cc=0 for ICE | done | `pricing/serializers.py:64-66` engine_cc<1 for non-EV (EV_FUEL_TYPES `calculator.py:418`); `tests_review_1116.py:68` | — |
| 8 | network errors in the telegram task are re-raised | done | `telegram_bot/tasks.py:89-90` and 100-101 raise | — |
| 9 | telegram signal .delay without on_commit | done | `telegram_bot/signals.py:21` transaction.on_commit | — |
| 10 | time limits and max-tasks-per-child | done | `core/settings.py:699-700`; `docker-compose.yml:277` --max-tasks-per-child | — |
| 11 | saved_searches duplicates with acks_late | done | `saved_searches/tasks.py:94-133` atomic per search, select_for_update:96, cursor:127 | — |
| 12 | expire_listings overwrites a renewed ad | done | `local_listings/tasks.py:85-89` conditional update by status and expires_at | — |
| 13 | previous_tag before up_stack | done | `deploy.sh:443-445` previous_tag is written after smoke | — |
| 14 | ua ?page without normalisation, canonical /ua for page>1 | rejected or outdated | decision 6.3a: `frontend/app/ua/page.tsx:31–35` | — |
| а | disk alert subject «ростуть невдалі завдання» | done | separate subject `DISK_ALERT_SUBJECT` in `core/tasks.py` | — |
| б | alert pause before the channels are checked | done | `core/tasks.py:162-169` channel check before cache.add | — |
| в | publicMedia as a stopgap | rejected or outdated | accepted decision 10.3: `frontend/lib/server-api.ts:26` | — |
| г | LocalListingCard placeholder is not reset | done | `frontend/components/local/LocalListingCard.tsx:25-26` placeholder is tied to the address, reset when src changes | — |
| д | .deploy duplicated in lib-image-tag.sh | done | `scripts/lib-image-tag.sh:18` | — |
| е | tag from .deploy with a foreign COMPOSE_CMD | done | `scripts/lib-image-tag.sh:18` condition with -z COMPOSE_CMD | — |
| ж | ssr.spec.ts test without a 404 | done | `frontend/e2e/ssr.spec.ts:91-95` page.route with status 404 | — |
| з | S3_REGION without format check | open | `core/storage_settings.py:43` region = env.get('S3_REGION') without validation | 10.31 |
| и | used/total in the alert does not account for the ext4 reserve | done | `core/tasks.py:158` | — |
| j | 403 vs 404 reveals others' ads | open | `local_listings/views.py:265-267` and :451-452 BLOCKED gives 403 to anyone; others' ads at :757-758 and :847 give 404 | 10.31 |
| м | id in /local/[id] without a check | done | `frontend/app/local/[id]/page.tsx:25` regex ^/d{1,10}$ | — |
| н | useRequireAuth loses the query | done | `frontend/lib/use-require-auth.ts:20` next includes window.location.search | — |
| о | HeartButton without effect cancellation | done | `frontend/components/favorites/HeartButton.tsx:28-36` cancelled flag and cleanup | — |
| п | gallery thumbnails without onError | done | `frontend/app/local/[id]/LocalListingDetail.tsx:146,167` onError → markFailed | — |
| р | calculator does not reset the result when fields are edited | rejected or outdated | the result is on a separate screen: `frontend/app/calculator/page.tsx:181`, `:283` | — |
| с | calculate_landed_cost mutates the input snapshot | open | `pricing/calculator.py:283-284` rates.pension_fund_rate and rates.meta are assigned | 10.31 |
| т | rounding order of duty/VAT | waiting for owner | the rounding order is checked against the broker's invoices | 9.52 |
| у | USD→UAH and USD→EUR rates from different dates | partial | `pricing/calculator.py:105-106` dates added to the snapshot; eur_to_uah (:245) is computed without a date check | 10.31 |
| ф | overlaps of excise/pension brackets not caught by clean() | done | `pricing/models.py:32` base clean by overlap_key_fields; used by excise (:412) and pension (:430) | — |
| х | date.today() instead of timezone.localdate() | open | `pricing/fee_tables.py:100`; `pricing/management/commands/fetch_nbu_rates.py:37`; `integrations/providers.py:60` | 10.31 |
| ц | validation of PromotionTariff | open | `local_listings/models.py:97-118` no clean(), only MinValueValidator on price | 10.31, 9.16 |
| ч | no deduplication of pending payments | open | `payments/views.py:94` a new PENDING is created without checking existing ones | 10.31 |
| ш | no flock against parallel deploys | done | `deploy.sh:73-76` flock -n 9 and die | — |
| щ | collectstatic --clear gives a 404 window | open | `docker/entrypoint.sh:45` collectstatic --noinput --clear | 10.31 |
| ы | CELERY_TASK_IGNORE_RESULT | open | `core/settings.py`: no search for IGNORE_RESULT (ignore_result only on individual tasks, `metrics/tasks.py:17`) | 10.31 |
| э | queue-length alert with maxmemory 128mb | open | core/: search for maxmemory/llen/queue_len gave no results | 9.34 |
| ю | reset of SENDING without an age check | done | `leads/services.py:426` SENDING_STALE=5 min, :442 filter journal_sending_at__lt | — |

### 5. Frontend audit (`FRONTEND_MODERN_WEB_2026-11.md`)

| Item | Essence | Status | Evidence | ROADMAP |
|---|---|---|---|---|
| 1 | Modal on a div role=dialog, not <dialog> | open | `frontend/components/ui/Modal.tsx:82-83` role/aria-modal, :35-73 own focus trap and Esc | 10.33 |
| 2 | priority on next/image in the details | open | `frontend/app/local/[id]/LocalListingDetail.tsx:144` and `components/listings/ListingDetail.tsx:43` — priority remains; in the cards eager+fetchPriority is done | 10.33 |
| 3 | toLocaleString without a locale, no shared formatter | partial | `frontend/lib/format.ts:13-23` formatNumber added, CalcBreakdown uses it; bare toLocaleString() in `LocalListingDetail.tsx:91`, `LocalListingCard.tsx:34`, `me/local-listings/page.tsx:308` | 10.33 |
| 4 | sellers: date without timeZone | open | `frontend/app/sellers/[id]/page.tsx:135` toLocaleDateString('uk-UA') without timeZone | 10.33 |
| 5 | dates in client components without a shared formatDate | open | `me/calculations/page.tsx:47`, `me/leads/page.tsx:57`, `me/local-listings/page.tsx:315,353`, `me/saved-searches/page.tsx:122`, `components/leads/BrokerLeadCard.tsx:13`, `BrokerLeadList.tsx:16`; `format.ts` has no formatDate | 10.33 |
| 6 | /86400000 for days until the deadline | open | `frontend/app/me/local-listings/page.tsx:36` Math.ceil(... / 86400000) | 10.33 |
| 7 | register: autocomplete of fields | partial | `frontend/app/register/page.tsx:116-120` given-name, tel+inputMode, new-password done; email:117 autoComplete='email', not 'username' | 10.33 |
| 8 | login/password-reset: email autocomplete | open | `frontend/app/login/page.tsx:73` autoComplete="email"; `app/password-reset/page.tsx:50` the same | 10.33 |
| 9 | dealers/apply and the phone in the ad without autocomplete | open | `frontend/app/dealers/apply/page.tsx:99-135` without autoComplete; `components/local/LocalListingForm.tsx` without autocomplete | 10.33 |
| 10 | Enter without an IME check | open | `frontend/app/me/messages/page.tsx:185` no isComposing/keyCode 229; `components/listings/ListingFilters.tsx:61` onKeyDown without a check | 10.33 |
| 11 | type=number for sums/mileage | open | `app/calculator/page.tsx:208-235`; `components/local/LocalListingFilters.tsx:188-268`; `LocalListingForm.tsx:436-478`; `ListingFilters.tsx:46` | 10.33 |
| 12 | :user-invalid for invalid fields | open | :user-invalid is nowhere; noValidate remains in `app/me/profile/page.tsx:76`, `app/calculator/page.tsx:204` | 10.33 |
| 13 | MobileNav: closes only by Esc and by route | open | `components/layout/MobileNav.tsx:55-57` keydown Escape on document; no popover attributes | 10.33 |
| 14 | CookieBanner role=dialog without focus | open | `components/ui/CookieBanner.tsx:85` role="dialog" | 10.33 |
| 15 | focus:outline-none over :focus-visible | partial | done: `app/page.tsx` focus:* removed, HeartButton on focus-visible; OPEN: `app/dealers/apply/page.tsx:99-135`, `app/register/page.tsx:128,177`, `components/listings/ListingCard.tsx:24`, `ListingDetail.tsx:28,64,116,121` | 10.33 |
| 16 | reduced-motion, transition-all, spinner | partial | done: `app/page.tsx` motion-safe, `LeadCta.tsx:10` matchMedia; OPEN: `components/ui/Spinner.tsx:5` animate-spin without motion-safe; `components/shadcn/skeleton.tsx:7` animate-pulse; `app/me/messages/page.tsx:154` smooth without a check; `ListingCard.tsx:25` transition-all | 10.33 |
| 17 | color-scheme | done | `frontend/app/globals.css:9` color-scheme: light, :43 color-scheme: dark; a dark theme already exists (:48) | — |
| 18 | content-visibility on long catalogues | open | content-visibility is not found anywhere in the frontend | 10.33 |

### 6. Bugs found (`BUGS_FOUND.md`)

| Item | Essence | Status | Evidence | ROADMAP |
|---|---|---|---|---|
| B1 | telegram_bot/models.py:12 | open | token = models.UUIDField(default=uuid.uuid4) — stored as plain text, no hash | 10.32 |
| B2 | telegram_bot/models.py:53 unlink does not reset verified_phone | done | `telegram_bot/models.py:55` | — |
| B3 | telegram_bot/phone_verify.py:58 no check of is_banned/deletion | open | `telegram_bot/phone_verify.py:58` | 10.32 |
| B4 | pricing/views.py FORM_DEFAULTS member_type=broker | waiting for owner | grids updated (2.18, 9.51), the auction broker tariff gives the broker; `pricing/views.py:56` | 9.51 |
| B5 | pricing/calculator.py:188 age_offset_years=0 | waiting for owner | setting of the rule `pricing/models.py:478`; the value — by the broker's answer | 2.19 |
| B6 | record_price_change is bypassed by import from Telegram | rejected or outdated | there is no separate import; staff enter data via the admin: `local_listings/admin.py:252–255` | — |
| B7 | Review.text without a contact check | partial | publicly hidden (`local_listings/views.py:681`); the rest is in ROADMAP | 10.32 |
| B8 | ua/loading.tsx skeleton in hidden | done | `frontend/app/ua/loading.tsx` is absent (glob is empty); `listings/loading.tsx` remains (risk per the document, fixme test NOT CHECKED) | — |

### 7. Closed business brainstorm 2026-11 (local owner's document)

| Item | Essence | Status | Evidence | ROADMAP |
|---|---|---|---|---|
| Partner | Accounting of the commission and confirmation of the result by the client | waiting for owner | no commission fields or client survey in the code | 9.49, 10.11 |
| Funnel | Landing visits, weekly report, median response | done | `metrics/reports.py:90`, `metrics/tasks.py:18`, `core/settings.py:723` | 9.50 |
| Rates: cross-check | Cross-check of excise, VAT and pension with the broker | waiting for owner | `pricing/models.py:478` — values are set by the owner | 2.19 |
| Rates: fees | Fee grids with source and date, cross-check command | done | `pricing/models.py:76`, command `check_fee_tables` | 9.51 |
| Rates: range | Range «від–до» in the calculation | open | `calculate_range` in `pricing/` does not exist | 9.51 |
| Rates: logistics | Price list of delivery by US regions | waiting for owner | no regions in `pricing/models.py` | 2.20 |
| Cross-check with actuals | Model of the fact and reference examples | waiting for owner | `DealActual` does not exist in the code; invoices are needed | 9.52 |
| Server | Production server, domain, auto-deploy | partial | EC2 passed 2026-11-16 (`PROGRESS.md`); there is no production server and no domain | 7.5 |
| Trust | «Про нас», response time, «Що далі» | done | `site_settings/migrations/0004_trust_fields.py`, `frontend/app/about/page.tsx` | 10.8 |
| Cases | Client cases | waiting for owner | `ImportCase` does not exist in the code | 9.25, 13.23 |
| Consultations | Lead «консультація» | waiting for owner | no such type in `leads/models.py` | 9.53 |
| SEO: markup | Organization, WebSite, BreadcrumbList, Vehicle and Offer | done | `frontend/lib/jsonld-core.ts:52–82` | 9.54, 12.1 |
| SEO: calculator | Remove `noindex` from `/calculator` | waiting for owner | `frontend/app/calculator/layout.tsx:12`; after the rate cross-check | 9.54 |
| SEO: articles | Articles and guides | open | there are no blog routes in `frontend/app` | 9.31, 13.21 |
| Runbook | Runbook, heartbeat of Celery and backup | done | `core/tasks.py:49`, `docker/backup/backup.sh:199`, `docs/RUNBOOK.md` | 9.55 |
| Alerts | External monitors live | waiting for owner | the owner's accounts are needed | 9.55, 10.20 |
| Email | Letter to the broker without PII | done | `leads/tasks.py:184` | 9.56 |
| Channels | Source field and channel report | done | `local_listings/models.py:307`, `leads/management/commands/channel_report.py` | 9.57 |
| Channels: rules | Paragraph about third-party data | waiting for owner | the paragraph is absent in `frontend/app/rules/page.tsx` | 9.57 |
| E2E | Run script and a single limits flag | done | `scripts/e2e-run.sh` | 9.58 |
| Calculation for oneself | Link to the calculation, «надіслати собі» | waiting for owner | the consent text is needed | 9.24, 10.14 |
| Digests | Mailings and a daily selection to the channel | open | depends on 5.2 and 5.3 | 9.43, 9.44 |
| Legal minimum | Texts of the documents | waiting for owner | owner and lawyer | 9.27 |

### 8. Closed tools brainstorm 2026-11 (local owner's document)

| Item | Essence | Status | Evidence | ROADMAP |
|---|---|---|---|---|
| Restore drill | Restore from a deleted copy | done | `scripts/backup-verify.sh`; EC2 2026-11-16 (`PROGRESS.md`), to be repeated on the production server | 10.20 |
| Uptime and TLS | External monitor and certificate expiry | waiting for owner | checks of the TLS expiry are not in the code; a domain is needed | 10.20 |
| Anti-bot | Turnstile keys and Cloudflare rules | waiting for owner | the code is ready: `integrations/captcha.py:160` | LAUNCH_CHECKLIST |
| OS updates | Automatic security updates | done | `scripts/server-setup.sh:96` | 7.5 |
| Dependabot | Update groups and delay | partial | groups: `.github/dependabot.yml:17`; no `cooldown` | 10.34 |
| Branch protection | Protection of `main` | waiting for owner | a GitHub setting, not visible from the code | LAUNCH_CHECKLIST |
| Lot set | Calculator check on real lots | waiting for owner | invoices are needed | 9.52 |
| Environment files | Ban on agents reading `.env` | open | no ban in `.claude/settings.json` | 10.34 |
| zizmor | Audit of GitHub Actions | open | not in `.github/workflows` | 10.34 |
| Slow queries | Slow-query log | open | not in `docker-compose.yml` | 10.34 |
| First 15 minutes | Short section in the runbook | open | no such section in `docs/RUNBOOK.md` | 10.34 |
| Data incident | Order of actions and deadlines | open | no procedure in `docs/` | 10.34 |
| Rollback | Rollback drill on the server | done | EC2 2026-11-16 (`PROGRESS.md`), `scripts/deploy.sh` | 7.5 |
| Migrations | Rule for backward-compatible migrations | done | `DEPLOY_NOTES.md:113` | 7.5 |
| HSTS | Delete the old `nginx.conf` | done | commit `0a076e6` | 10.21 |
| Parallel tests | Parallel run with the network safeguard | done | `core/test_runner.py:69` | 9.47 |

### 9. Site brainstorm 2026-11 (`2026-11-brainstorm/01–05`, summary and plan)

| Item | Essence | Status | Evidence | ROADMAP |
|---|---|---|---|---|
| CTA | One calculator in the header, a third CTA, the card «Імпорт» | open | `frontend/app/page.tsx:140`, `:229`; code is in PR #109 | 13.2, 13.3 |
| Metrics | `home_visit`, `home_cta_*`, `telegram_click` | open | the keys are absent: `metrics/models.py:4–16`; code is in PR #109 | 13.1 |
| Tracking | Remove the tracking promise | open | `frontend/app/page.tsx:67`; code is in PR #109 | 13.4 |
| Demo badge | Move out of the hero and the footer | open | `frontend/app/page.tsx:126`; code is in PR #109 | 13.5 |
| Mobile header | One line on a narrow screen | open | `Header.tsx:42`, `:96`; code is in PR #109 | 13.6 |
| Headings | H2 with queries, «Детальніше», description | open | `frontend/app/page.tsx:137`, `:183`; code is in PR #109 | 13.7 |
| Catalogue dead end | «Незабаром» without a link | open | `frontend/app/page.tsx:169–175`; code is in PR #109 | 13.8 |
| Sell a car | Page `/sell` | open | no route; code is in PR #109 | 13.9 |
| Contacts | Page `/contacts` | waiting for owner | no route; details are needed | 13.10 |
| Orphans | Unified visible sections and a test | open | `frontend/lib/sections.ts` is absent; code is in PR #109 | 13.11 |
| Header | Menu by intent and avatar | waiting for owner | `MobileNav.tsx:27–36`; item names | 13.12 |
| Footer | Columns by role | open | `Footer.tsx:30–78`; code is in PR #109 | 13.13 |
| Cabinet | Tiles by flags and roles | open | `MeDashboard.tsx:83`; code is in PR #109 | 13.14 |
| Lead | Form to the manager on the home page | open | no `home` source: `leads/models.py:36–39` | 13.15 |
| Hero | Two scenarios in tabs | waiting for owner | `frontend/app/page.tsx:118–124`; the tab and the photo | 13.16 |
| Figures | Strip of figures and a calculation example | partial | the NBU rate exists (`frontend/app/page.tsx:231`), no example | 13.17 |
| Ads | Fresh ads on the home page | waiting for owner | no block; threshold and `[DEMO]` | 13.18 |
| Telegram | Telegram block and cabinet teaser | open | only a link: `Footer.tsx:24` | 13.19 |
| Model hub | Prices «від» in `/prigon` | partial | the list exists (`frontend/app/prigon/page.tsx:45`), no prices | 13.20 |
| Customs clearance | Page «з чого складається сума» | open | no route | 13.21 |
| Viber | Second contact channel | waiting for owner | `leads/models.py:45` exists, not in `site_settings` | 13.22 |
| Reviews | Cases "plan vs fact" | waiting for owner | client consents are needed | 13.23 |
| Budget and EV | Landing pages by budget | waiting for owner | no routes | 13.24 |
| Three prices | Rate, turnkey, market median | waiting for owner | medians are not in the code | 13.25 |
| Makes and cities | Hubs: make, model, city | open | no routes | 9.9 |
| Lots on the home page | Lots and the import catalogue | waiting for owner | lots are off, waiting for 11.1 | 13.26, 11.1 |
| Auction filters | Damage, document, Buy It Now | waiting for owner | no filters; waiting for 11.1 | 11.10 |
| Alert with calculation | The bot immediately sends the turnkey price | waiting for owner | no bot alerts; waiting for 11.1 | 11.10 |
| Calculation by lot | Calculator by link or VIN | waiting for owner | no; legality — 11.1 | 11.17 |
| Price list | Open price list and payment stages | waiting for owner | no page | 13.28 |
| Loan and insurance | Partner services | waiting for owner | no | 9.59 |
| Home page details | Section rhythm, FAQ, terms at the form, «Мої партнери» | open | `frontend/app/page.tsx:102–137`, `MeDashboard.tsx:83` | 13.27 |
| Europe | Mention of the import from Europe | waiting for owner | not in `frontend/app` | 11.6 |
| Content | Landings, FAQ, «Як працює», details | waiting for owner | admin data | LAUNCH_CHECKLIST |
| Search Console | Connect and submit the sitemap | waiting for owner | outside the code | LAUNCH_CHECKLIST |
| Access to delivery | `/me/shipments` closed by a flag | done | `frontend/app/me/shipments/layout.tsx:8` | 13.14 |
| Tab bar | Bottom panel on mobile | waiting for owner | `MobileActionBar.tsx` exists, no panel | 13.12 |
| Dark theme | Enable the dark theme | rejected or outdated | tokens are ready (`frontend/app/globals.css:43–48`), postponed by decision 11.14 | 11.14 |

### 10. Spec of the import catalogue (`SPEC_IMPORT_CATALOG_2026-11.md`)

| Item | Essence | Status | Evidence | ROADMAP |
|---|---|---|---|---|
| A | Sources and parsers | waiting for owner | `integrations/providers.py` has only the old import, disabled | 11.1, 11.2, 11.5, 11.6 |
| B | Collection scheduler | waiting for owner | no collection tasks in `CELERY_BEAT_SCHEDULE` | 11.4 |
| C | Lot lifecycle and freshness check | waiting for owner | fields `last_seen_at`, `unavailable_since` are absent | 11.3, 11.7, 11.8 |
| D | Publication to the channel | waiting for owner | `telegram_bot/tasks.py:79–110` without `message_id` | 5.2, 11.9 |
| E | Site and bot subscriptions | waiting for owner | `saved_searches/` covers only ads in Ukraine | 11.10 |
| F | Best ads | waiting for owner | no | 11.11 |
| G | Ukraine catalogue in the bot | waiting for owner | only lots: `telegram_bot/signals.py:7–17` | 5.3, 11.12 |
| H | Redesign and Storybook | done | `docs/design/DESIGN_SYSTEM.md`, commits `e8d8c09`, `65175fa` | 11.13–11.16 |

### 11. Questions (`QUESTIONS.md`, `ANSWERS.md`)

| Item | Essence | Status | Evidence | ROADMAP |
|---|---|---|---|---|
| Q1–Q14 | Decisions before the work starts | done | answers in `docs/ANSWERS.md`; the values for Q5 wait for the broker (2.19) | — |
| Q15 | Audit log | done | made in WAVE-2 | 1.13 |
| Q16 | B2B board and `/vin-check` | rejected or outdated | frozen by the cross-check with the business plan | 2.9, 3.2b |
| Q17 | LiqPay callback when the section is off | done | `core/middleware.py:84`, test `core/tests_c2c_flag.py:202` | 4.1 |
