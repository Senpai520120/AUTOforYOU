# Traceability: finding → task

Note: the column "Task" will be filled by the main agent in phase D.

Source: reports `docs/audit/01_*.md` … `13_*.md`. The register includes all S- and Q-findings of the level «critical» and «important», as well as C-findings to which the report explicitly gave the level «important» in the section «Итог» (Summary) (01-C1, 03-C1, 09-C1…C3, 12-C1, 12-C2). Brief stage: 0 — test environment; 1 — security/accounts/personal data/roles; 2 — calculator, request, lots, containers, B2B; 3 — adapters of external APIs; 4 — C2C, deals, correspondence, payments; 5 — Telegram bot; 6 — UX/SEO/accessibility/mobile; 7 — deployment, HTTPS, backups, monitoring, CI. The column "Дубль с" (Duplicate of) lists other findings of the register about the same problem; the groups are at the end of the file.

| ID | Level | Package | Summary | File:line | Stage | Duplicate of | Task |
|---|---|---|---|---|---|---|---|
| 12-Q8 | important | 12 | Two venvs, no celery in venv/: manage.py test fails | `venv/; .venv/; core/__init__.py:1` | 0 | — | 0.1 |
| 12-Q14 | important | 12 | CRLF in entrypoint.sh, no .gitattributes: backend in a restart loop on Windows | `docker/entrypoint.sh; deploy.sh; Dockerfile.backend:31` | 0 | — | 0.1 |
| 13-S9 | important | 13 | Tests without a mock of a paid API: with a key in .env there will be real requests | `integrations/tests.py:582-585,452-462; tests/test_e2e.py:555-567` | 0 | — | 0.2 |
| 13-Q1 | important | 13 | Falsely green e2e "form is not sent without consent" | `frontend/e2e/register.spec.ts:22-34` | 0 | — | 0.3 |
| 13-Q2 | important | 13 | Falsely green e2e "empty form" of the calculator | `frontend/e2e/negative.spec.ts:136-143` | 0 | — | 0.3 |
| 13-Q5 | important | 13 | Falsely green test_phone_not_in_list_response | `local_listings/tests.py:112-119,847-850` | 0 | — | 0.3 |
| 13-Q6 | important | 13 | TestAuctionFeeBoundary does not check the tier boundaries | `pricing/tests.py:523-543` | 0 | — | 0.3 |
| 13-Q13 | important | 13 | The tariff cache survives a transaction rollback: a hidden dependency on order | `pricing/tests.py:576-579,645-649; tests/test_e2e.py:157-161` | 0 | — | 0.2 |
| 13-Q18 | important | 13 | No authorised e2e, no mobile project, no Firefox/WebKit | `frontend/playwright.config.ts:10-46` | 0 | — | 0.4, 0.5 |
| 01-S1 | critical | 01 | JWT access/refresh (7 days) in localStorage, no httpOnly cookie | `frontend/lib/auth-context.tsx:60-61,88-89; users/urls.py:27-28; core/settings.py:220-222` | 1 | 08-S1, 08-S3, 09-S1, 10-S2, 11-S5 | 1.3 |
| 01-S2 | critical | 01 | No limit of login attempts per account and no temporary block | `core/settings.py:214,229-235; users/urls.py:27` | 1 | — | 1.5 |
| 05-S1 | critical | 05 | Photo type only by the client's content-type: stored XSS via /media/ | `local_listings/views.py:251,292,303-307; nginx/nginx.conf:24-27` | 1 | 03-S5, 04-S4, 05-S2, 13-S8 | 1.10 |
| 05-S2 | critical | 05 | EXIF/GPS is not removed from ad photos | `local_listings/views.py:301-310` | 1 | 03-S5, 04-S4, 05-S1, 13-S8 | 1.10 |
| 08-S1 | critical | 08 | access and refresh JWT in localStorage | `frontend/lib/auth-context.tsx:29-30,60-61,88-89; frontend/api/client.ts:4,13,22,71` | 1 | 01-S1, 08-S3, 09-S1, 10-S2, 11-S5 | 1.4 |
| 08-Q1 | critical | 08 | Refresh does not save the rotated token and races: logs out after 15–30 min | `frontend/api/client.ts:3-15,31-38` | 1 | — | 1.4 |
| 11-S1 | critical | 11 | The owner of personal data is not named (name, EDRPOU code, address), issue #10 | `frontend/app/privacy/page.tsx:18-22; frontend/components/layout/Footer.tsx:9-10` | 1 | — | 1.12 |
| 11-S2 | critical | 11 | Rights to deletion/export are declared in privacy, there is no mechanism | `frontend/app/privacy/page.tsx:67-78; users/urls.py:26-40` | 1 | 01-S6, 08-S6 | 1.8 |
| 12-S1 | critical | 12 | Real Telegram bot token in the public repository | `.claude/settings.local.json:58` | 1 | — | 1.1 |
| 13-S1 | critical | 13 | listing-buyers returns buyers' email/full name, no tests at all | `deals/views.py:91-107; deals/urls.py:18` | 1 | 06-S5, 10-S3 | 1.9 |
| 01-S3 | important | 01 | No password reset/change and no revocation of all sessions | `users/urls.py:25-36` | 1 | 08-S5 | 1.7 |
| 01-S4 | important | 01 | Email is not confirmed, is_email_verified is not used | `users/models.py:40-41; users/serializers.py:33-37` | 1 | 01-S5, 08-S4 | 1.6 |
| 01-S5 | important | 01 | No CAPTCHA/anti-bot on registration, login, dealer application | `users/views.py:40-44; users/urls.py:27` | 1 | 01-S4, 08-S4 | 1.6 |
| 01-S6 | important | 01 | No account deletion and data export | `—` | 1 | 08-S6, 11-S2 | 1.8 |
| 01-S7 | important | 01 | No broker role | `users/models.py:25-28; core/settings.py:272` | 1 | 02-S6, 06-S9, 08-Q8 | 1.2 |
| 01-S8 | important | 01 | DEFAULT_PERMISSION_CLASSES = AllowAny globally | `core/settings.py:223-225` | 1 | — | 1.2 |
| 01-Q1 | important | 01 | No cleanup of token_blacklist (flushexpiredtokens/clearsessions) | `core/settings.py:373-394` | 1 | — | 1.7 |
| 01-Q2 | important | 01 | Approving a dealer through the admin form bypasses the service | `users/admin.py:88-99` | 1 | — | 1.2 |
| 01-Q3 | important | 01 | The role is chosen at registration and is decorative: two sources of truth about rights | `users/serializers.py:15-18; users/services.py:49-51; users/models.py:35-36` | 1 | 09-S2 | 1.2 |
| 02-S6 | important | 02 | Requests cannot be seen by role: there is no broker role | `users/models.py:25-28` | 1 | 01-S7, 06-S9, 08-Q8 | 1.2, 2.4 |
| 04-S4 | important | 04 | Photos of VehicleImage/TrackingEvent: no EXIF cleaning, no limit, no safe names; tracking photos are public | `vehicles/models.py:42; shipments/models.py:87; nginx/nginx.conf:24` | 1 | 03-S5, 05-S1, 05-S2, 13-S8 | 1.10 |
| 05-S3 | important | 05 | owner_name reveals the local part of the email in the public list and in SSR | `local_listings/serializers.py:92-95` | 1 | 10-S1 | 1.9 |
| 06-S5 | important | 06 | The counterparty's email in deals, chat, buyers' list, notifications | `deals/serializers.py:13-17; messaging/serializers.py:9-12; deals/views.py:101-104` | 1 | 10-S3, 13-S1 | 1.9 |
| 06-S9 | important | 06 | Every is_staff sees dialogues on import lots; no broker role | `messaging/views.py:62-65; messaging/services.py:157-161` | 1 | 01-S7, 02-S6, 08-Q8 | 1.2 |
| 08-S2 | important | 08 | Logout does not revoke the refresh (token/logout is not called) | `frontend/lib/auth-context.tsx:28-33` | 1 | — | 1.4 |
| 08-S3 | important | 08 | No CSRF infrastructure for cookie authentication | `frontend/api/client.ts:23-27` | 1 | 01-S1, 08-S1, 09-S1, 10-S2, 11-S5 | 1.3 |
| 08-S4 | important | 08 | Registration without email confirmation and without CAPTCHA | `frontend/app/register/page.tsx:24-28` | 1 | 01-S4, 01-S5 | 1.6 |
| 08-S5 | important | 08 | No UI for password reset/change and logout from all devices | `frontend/app/login/page.tsx:49-51; frontend/app/me/page.tsx:17-28` | 1 | 01-S3 | 1.7 |
| 08-S6 | important | 08 | No UI for account deletion and data export | `frontend/app/me/page.tsx:17-28` | 1 | 01-S6, 11-S2 | 1.8 |
| 08-Q2 | important | 08 | apiFetch redirects to /login on any 401, including for a guest | `frontend/api/client.ts:22,31-38` | 1 | 09-Q7 | 1.4 |
| 08-Q8 | important | 08 | No broker role and no broker cabinet with request statuses | `frontend/lib/types.ts:9; frontend/app/me/page.tsx:17-28,42` | 1 | 01-S7, 02-S6, 06-S9 | 2.4 |
| 08-Q9 | important | 08 | No profile editing (name, phone), although the API exists | `frontend/app/me/page.tsx` | 1 | — | 1.8 |
| 09-S1 | important | 09 | JWT in localStorage (import front end) | `frontend/api/client.ts:4,13,22,71` | 1 | 01-S1, 08-S1, 08-S3, 10-S2, 11-S5 | 1.4 |
| 09-Q7 | important | 09 | An expired token throws a guest out of the calculator to /login | `frontend/api/client.ts:31-38` | 1 | 08-Q2 | 1.4 |
| 10-S1 | important | 10 | owner_name with part of the email gets into SSR-HTML and the catalogue | `frontend/app/local/[id]/LocalListingDetail.tsx:145; local_listings/serializers.py:92-95` | 1 | 05-S3 | 1.9 |
| 10-S2 | important | 10 | Tokens in localStorage for all calls of the C2C package | `frontend/api/client.ts:4,22,71` | 1 | 01-S1, 08-S1, 08-S3, 09-S1, 11-S5 | 1.4 |
| 10-S3 | important | 10 | listing-buyers gives the seller the buyers' email | `frontend/api/deals.ts:23-26; deals/views.py:102` | 1 | 06-S5, 13-S1 | 1.9 |
| 11-S3 | important | 11 | The list of collected data in privacy does not match the models | `frontend/app/privacy/page.tsx:26-33` | 1 | — | 1.12 |
| 11-S4 | important | 11 | Third-party recipients and cross-border transfer are not named | `frontend/app/privacy/page.tsx:55-64` | 1 | — | 1.12 |
| 11-S5 | important | 11 | The cookie page fixes storing JWT in localStorage | `frontend/app/cookies/page.tsx:87-110` | 1 | 01-S1, 08-S1, 08-S3, 09-S1, 10-S2 | 1.4 |
| 11-S6 | important | 11 | No retention period for personal data and no right to complain to the Ombudsman | `frontend/app/privacy/page.tsx:85,67-78` | 1 | — | 1.12 |
| 13-S2 | important | 13 | me/calculations, me/shipments, me/trusted-shops, dealers/application without 401/isolation tests | `users/urls.py:32-35,40; users/views.py:63-111,147-151` | 1 | — | 1.11 |
| 13-S3 | important | 13 | confirm/cancel/review of deals by outsiders via the API are not checked | `deals/tests.py:236-321` | 1 | — | 1.11 |
| 13-S4 | important | 13 | mark-read with someone else's id, someone else's saved search, DELETE telegram/link without 401/403 tests | `tests/test_favorites_notifications_saved_searches.py:99-112,236-240; telegram_bot/views.py:47-60` | 1 | — | 1.11 |
| 13-S7 | important | 13 | No tests for the requirements of §3 (cookie/CSRF, password reset, login limit, etc.) | `—` | 1 | — | 1.11 |
| 13-S8 | important | 13 | No tests for the size limit, content substitution, EXIF on photo upload | `local_listings/views.py:280-295; local_listings/tests.py:506-510` | 1 | 03-S5, 04-S4, 05-S1, 05-S2 | 1.10 |
| 02-Q1 | critical | 02 | No request after the calculation, no broker notification and statuses | `frontend/components/calculator/CalcBreakdown.tsx:51-53` | 2 | 07-Q2, 09-Q1 | 2.1 |
| 04-S1 | critical | 04 | listings/create is open to any logged-in user: publication of any lot without moderation | `listings/views.py:84-86; listings/serializers.py:34-45` | 2 | 07-S1 | 2.8 |
| 07-Q2 | critical | 07 | There are no requests to the broker in Telegram: no model, role, chat_id | `—` | 2 | 02-Q1, 09-Q1 | 2.2 |
| 09-Q1 | critical | 09 | No request after the calculation: neither a form, nor an endpoint, nor a model | `frontend/components/calculator/CalcBreakdown.tsx:14-56; frontend/api/pricing.ts:15-21` | 2 | 02-Q1, 07-Q2 | 2.1, 2.3 |
| 09-Q2 | critical | 09 | Lots from the B2B board open as 404 (the lot's SSR is anonymous) | `frontend/components/listings/ListingCard.tsx:26; frontend/app/listings/[id]/page.tsx:14` | 2 | — | 2.9 |
| 02-S1 | important | 02 | The 500 response of the calculator gives str(exc) to the client | `pricing/views.py:279-280` | 2 | — | 2.6 |
| 02-S2 | important | 02 | Anonymous /calculate/ writes a Calculation without a separate throttle and cleanup | `pricing/views.py:144,328-336; core/settings.py:214,229-235` | 2 | — | 2.6 |
| 02-Q2 | important | 02 | The pension contribution bracket is chosen by the auction price, not by the base | `pricing/views.py:239-251; pricing/calculator.py:213-214` | 2 | — | 2.5 |
| 02-Q3 | important | 02 | EV/PHEV excise is always 0: no battery_capacity_kwh | `pricing/serializers.py:19; pricing/calculator.py:189-190; frontend/app/calculator/page.tsx:71-74` | 2 | 09-Q4 | 2.5 |
| 02-Q4 | important | 02 | When tariff periods overlap, an old/random record wins, no validation | `pricing/views.py:180-200,76-87; pricing/models.py:6-11` | 2 | — | 2.5 |
| 02-Q5 | important | 02 | The rate fallback takes the newest rate, not the previous one | `pricing/views.py:202-224` | 2 | — | 2.5 |
| 02-Q6 | important | 02 | Tariff selection is in the view, not in the service (CLAUDE.md §1) | `pricing/views.py:160-251` | 2 | — | 2.5 |
| 02-Q7 | important | 02 | Customs value without delivery to the UA border (not legally checked) | `pricing/calculator.py:182-183` | 2 | — | 2.5 |
| 04-S2 | important | 04 | /api/v1/vehicles/ publicly returns the VIN of wholesale and container cars | `vehicles/views.py:11-23; vehicles/serializers.py:12-17` | 2 | 13-S5 | 2.8 |
| 04-S3 | important | 04 | Legacy /api/calculate/ is public, hard-coded rates, float, without is_estimate | `cars/views.py:26-54; core/urls.py:34` | 2 | — | 2.8 |
| 04-Q1 | important | 04 | max_price=abc takes down the public catalogue with 500 | `listings/views.py:29-33` | 2 | 05-Q4 | 2.8 |
| 04-Q2 | important | 04 | No notifications about container status; the admin bypasses VALID_TRANSITIONS | `shipments/models.py:62-75; shipments/admin.py:26-33` | 2 | — | 2.10 |
| 04-Q3 | important | 04 | An expired urgent buyout stays at the top of the B2B board | `listings/views.py:103; listings/serializers.py:26-31` | 2 | — | 2.9 |
| 09-S2 | important | 09 | B2B on the client is checked by the self-chosen role, not by is_staff | `frontend/app/b2b/page.tsx:17` | 2 | 01-Q3 | 1.2 |
| 09-S3 | important | 09 | Copart/IAAI photos are proxied and go to og:image without attribution (#11) | `frontend/components/listings/ListingCard.tsx:22; frontend/next.config.ts:31-33` | 2 | — | 2.11 |
| 09-C1 | important | 09 | Calculator reference data (auctions, ports, locations, fuel) is hard-coded in the front end | `frontend/app/calculator/page.tsx:71-74,86-87,94-96,103-104,111-112` | 2 | — | 2.6 |
| 09-C2 | important | 09 | Labels "Duty 10%", "VAT 20%" are hard-coded in the front end | `frontend/components/calculator/CalcBreakdown.tsx:35-36` | 2 | — | 2.6 |
| 09-C3 | important | 09 | The demo banner is switched by the build flag NEXT_PUBLIC_DEMO_MODE, not by data | `frontend/components/ui/DemoBanner.tsx:4` | 2 | 12-C2 | 2.6 |
| 09-Q3 | important | 09 | "Calculate cost" substitutes the retail price as the USD auction price | `frontend/components/listings/ListingDetail.tsx:110; frontend/app/calculator/page.tsx:25` | 2 | — | 2.6 |
| 09-Q4 | important | 09 | No battery capacity field: EV excise is always 0 | `frontend/app/calculator/page.tsx:68-75; frontend/api/pricing.ts:4-13` | 2 | 02-Q3 | 2.5 |
| 09-Q5 | important | 09 | The breakdown has no UA delivery, broker services, rate dates and tariffs | `frontend/components/calculator/CalcBreakdown.tsx:29-37; frontend/lib/types.ts:84-89` | 2 | — | 2.7 |
| 09-Q6 | important | 09 | Calculator errors as raw JSON, 422 is not turned into "not configured" | `frontend/app/calculator/page.tsx:45-48` | 2 | — | 2.6 |
| 09-Q8 | important | 09 | The dealer application reads err.detail instead of err.data: 409/field errors are not visible | `frontend/app/dealers/apply/page.tsx:64; frontend/api/client.ts:43` | 2 | 10-Q6 | 2.9 |
| 09-Q10 | important | 09 | B2B: 403/500 errors are shown as "no lots", no pagination and filters | `frontend/app/b2b/page.tsx:23,53,64-67` | 2 | 08-Q6, 10-Q7 | 2.9 |
| 13-S5 | important | 13 | No test for the VIN leak via /api/v1/vehicles/ | `vehicles/views.py:11-23; vehicles/tests.py:1-2` | 2 | 04-S2 | 2.8 |
| 20-G1 | important | 20 | Nobody is notified about a new dealer application | `users/services.py:20-37`; `frontend/app/dealers/apply/page.tsx:35` | 2 | — | 2.9 |
| 20-G3 | important | 20 | The client is linked to a container only manually, without notification | `shipments/admin.py:19` | 2 | 04-Q2 | 2.10 |
| 03-S1 | critical | 03 | The Opendatabot key leaks into the JSON response and the DB cache via the httpx error text | `integrations/providers.py:209,212-219; integrations/views.py:173-183` | 3 | — | 1.1 |
| 03-S2 | important | 03 | The raw registry response (raw, owners) is given to all logged-in users and stored indefinitely | `integrations/providers.py:236-238; integrations/views.py:183` | 3 | — | 3.2 |
| 03-S3 | important | 03 | VIN/number without regex: the URL of the request to the external API can be changed | `integrations/views.py:45-47,96-101,146-158; integrations/providers.py:80,203-205` | 3 | — | 3.2 |
| 03-S5 | important | 03 | upload_lot_photos: no size limit, no type check, no EXIF removal | `integrations/management/commands/upload_lot_photos.py:59-71` | 3 | 04-S4, 05-S1, 05-S2, 13-S8 | 1.10 |
| 03-C1 | important | 03 | Placeholders in .env.example include the real mode with a wrong key | `.env.example (External APIs / LiqPay)` | 3 | — | 3.1 |
| 03-Q1 | important | 03 | RegistryReport caches errors and demo responses forever | `integrations/views.py:163-181` | 3 | — | 3.2 |
| 03-Q2 | important | 03 | A repeated import of a lot creates a second ad for the same Vehicle | `integrations/importer.py:62-70` | 3 | — | 3.3 |
| 03-Q3 | important | 03 | A non-numeric year/engine/mileage in a lot gives 500 | `integrations/providers.py:293-297; integrations/views.py:218` | 3 | — | 3.3 |
| 03-Q4 | important | 03 | VinReportView mixes real Opendatabot data with a stub under demo:true | `integrations/views.py:50-71` | 3 | — | 3.2 |
| 03-Q5 | important | 03 | autoretry_for does not catch httpx errors: retries do not work | `integrations/tasks.py:12,50` | 3 | — | 3.2 |
| 03-Q6 | important | 03 | Apify without a token gives 400 "VIN is required" instead of "not configured" | `integrations/providers.py:338-344; integrations/views.py:223-229` | 3 | — | 3.3 |
| 06-S1 | critical | 06 | With an empty LIQPAY_PRIVATE_KEY the callback is forged, the payment → completed | `payments/liqpay_client.py:44-46,98-103; core/settings.py:302` | 4 | — | 4.1 |
| 06-S2 | critical | 06 | Checkout: the sum and someone else's listing_id come from the client; a 0.01 payment changes the status (#24) | `payments/serializers.py:24-26,41-48; payments/views.py:74-97` | 4 | 13-S6 | 4.1 |
| 10-Q1 | critical | 10 | Editing an ad erases the seller's phone | `frontend/app/local/[id]/edit/page.tsx:24; LocalListingForm.tsx:90,147` | 4 | — | 4.2 |
| 05-S4 | important | 05 | Moderation bypass: editing an expired ad + RENEW makes the ad active at once | `local_listings/serializers.py:259-266; payments/views.py:33-38` | 4 | — | 4.3 |
| 05-S5 | important | 05 | Hard deletion of an ad cascades to delete deals, reviews and reports | `local_listings/views.py:146-148; deals/models.py:12-15; reports/models.py:26-31` | 4 | — | 4.3 |
| 05-S6 | important | 05 | Showing the phone is not logged, mass collection of numbers cannot be detected | `local_listings/views.py:364-378; core/settings.py:238` | 4 | — | 4.5 |
| 05-S7 | important | 05 | Favourites reveal non-public (pending/hidden) ads | `favorites/views.py:31-38; favorites/serializers.py:25-67` | 4 | — | 4.4 |
| 05-Q1 | important | 05 | A saved search loses ads approved after the task was launched | `saved_searches/tasks.py:27-31,43` | 4 | — | 4.4 |
| 05-Q2 | important | 05 | Broken JSON of a saved search filter breaks the whole mailing task | `saved_searches/serializers.py:6-10; saved_searches/tasks.py:60-88` | 4 | — | 4.4 |
| 05-Q3 | important | 05 | Filter and sorting by price compare different currencies | `local_listings/filters.py:41-50,88-94` | 4 | — | 4.4 |
| 05-Q4 | important | 05 | price_min=abc gives 500 (ValidationError is not caught) | `local_listings/filters.py:41-50` | 4 | 04-Q1 | 4.4 |
| 05-Q5 | important | 05 | A promotion can be paid for a pending/hidden/sold ad | `local_listings/views.py:405-417` | 4 | — | 4.3 |
| 05-Q6 | important | 05 | Renewal of an expired ad is only paid, there is no free one (question to the owner) | `local_listings/tasks.py:66; payments/views.py:33-38` | 4 | — | 4.3 |
| 05-Q7 | important | 05 | The owner cannot return a hidden ad to the catalogue | `local_listings/serializers.py:243-248` | 4 | — | 4.3 |
| 05-Q8 | important | 05 | Favourites: an invalid listing_id gives 500, no CHECK "exactly one FK" | `favorites/views.py:26-58,66-75; favorites/models.py:27-36` | 4 | — | 4.4 |
| 05-Q9 | important | 05 | No notifications about reports, new pending ads and hiding by report | `reports/views.py:6-8; reports/admin.py:8-18` | 4 | — | 4.5 |
| 05-Q10 | important | 05 | The front end determines the owner by owner_name, the API does not return is_owner | `frontend/app/local/[id]/LocalListingDetail.tsx:38` | 4 | 10-Q2 | 4.2 |
| 06-S3 | important | 06 | The callback does not check amount/currency against Payment | `payments/views.py:154-179` | 4 | — | 4.1 |
| 06-S4 | important | 06 | Status sandbox is counted as a payment in production mode | `payments/liqpay_client.py:111` | 4 | — | 4.1 |
| 06-S6 | important | 06 | No anti-spam limit on replies in an existing dialogue | `messaging/views.py:35-36,100; core/settings.py:215,237` | 4 | — | 4.7 |
| 06-S7 | important | 06 | result_url/server_url are set by the client: open redirect, diversion of the callback | `payments/serializers.py:33-34; payments/views.py:80-81` | 4 | — | 4.1 |
| 06-S8 | important | 06 | The callback has no row lock: the effect is applied repeatedly, reversed does not roll back | `payments/views.py:158-179` | 4 | — | 4.1 |
| 06-Q1 | important | 06 | ANTISPAM_MODE=hard: starting a dialogue fails with 500 | `messaging/services.py:116-117; messaging/views.py:41-49` | 4 | — | 4.7 |
| 06-Q2 | important | 06 | confirm_deal without a lock: two deals on one ad can be confirmed | `deals/services.py:64-80` | 4 | — | 4.6 |
| 06-Q3 | important | 06 | propose_deal does not check the ad status (sold/hidden/expired) | `deals/services.py:31-45` | 4 | — | 4.6 |
| 06-Q4 | important | 06 | A deal cannot be proposed again after cancellation | `deals/services.py:44; deals/models.py:41-44` | 4 | — | 4.6 |
| 06-Q5 | important | 06 | Notification errors are swallowed by except Exception: pass | `deals/services.py:13-19; messaging/services.py:171-177` | 4 | — | 4.7 |
| 06-Q6 | important | 06 | N+1 and loading of all messages in the dialogue list without pagination | `messaging/serializers.py:63-77; messaging/views.py:69-72` | 4 | — | 4.7 |
| 10-Q2 | important | 10 | The owner is determined by the match of owner_name | `frontend/app/local/[id]/LocalListingDetail.tsx:38,181-202` | 4 | 05-Q10 | 4.2 |
| 10-Q3 | important | 10 | Any saving of an active ad sends it to moderation | `LocalListingForm.tsx:141-152` | 4 | — | 4.2 |
| 10-Q4 | important | 10 | Errors of description, contact_phone, detail, 429 are not shown in the form | `LocalListingForm.tsx:168-177` | 4 | — | 4.2 |
| 10-Q5 | important | 10 | A photo upload error after creation is lost behind the success screen | `LocalListingForm.tsx:157-165,187-199` | 4 | — | 4.2 |
| 10-Q6 | important | 10 | ReportButton reads err.detail instead of err.data: the reasons for refusal are not visible | `ReportButton.tsx:46; frontend/api/client.ts:43` | 4 | 09-Q8 | 4.2 |
| 10-Q8 | important | 10 | The owner does not see their own pending/hidden ad, a sold one gives 404 | `frontend/app/local/[id]/page.tsx:10-18,40` | 4 | — | 4.3 |
| 13-S6 | important | 13 | Tests fix the checkout sum from the client (#24) | `payments/tests.py:30-35; tests/test_e2e.py:291-298` | 4 | 06-S2 | 4.1 |
| 07-S1 | critical | 07 | Any Listing is published at once to the official channel without moderation | `telegram_bot/signals.py:5-13` | 5 | 04-S1 | 5.2 |
| 05-Q11 | important | 05 | C2C ads are not published to the Telegram channel | `telegram_bot/signals.py:5` | 5 | 07-Q3 | 5.3 |
| 07-S2 | important | 07 | Wholesale lots go to the public channel when the B2B channel is empty | `telegram_bot/tasks.py:45-49` | 5 | — | 5.2 |
| 07-S3 | important | 07 | make/model without html.escape in HTML messages: 500 and substitution of markup | `telegram_bot/handlers.py:75,95-100; telegram_bot/tasks.py:58-63` | 5 | — | 5.1 |
| 07-Q1 | important | 07 | A busy telegram_id: IntegrityError, webhook 500 and update repeats | `telegram_bot/handlers.py:121-123; telegram_bot/views.py:99` | 5 | — | 5.1 |
| 07-Q3 | important | 07 | C2C ads are not published to the channel | `telegram_bot/signals.py:5` | 5 | 05-Q11 | 5.3 |
| 07-Q4 | important | 07 | No message_id of the post: it cannot be deleted, updated, protected from duplicates | `telegram_bot/signals.py:7-8; telegram_bot/tasks.py:79-98` | 5 | — | 5.2 |
| 07-Q5 | important | 07 | .delay() in post_save without on_commit; in eager mode sleep(3) inside the request | `telegram_bot/signals.py:13; telegram_bot/tasks.py:115` | 5 | — | 5.2 |
| 07-Q6 | important | 07 | The webhook is synchronous, without deduplication of update_id; an exception gives 500 and repeats | `telegram_bot/views.py:97-100` | 5 | — | 5.1 |
| 20-G4 | important | 20 | The polling bot from compose removes the webhook at every restart | `telegram_bot/management/commands/run_bot.py:45`; `docker/bot_entrypoint.sh:8` | 5 | 12-S2 | 5.1 |
| 08-Q4 | important | 08 | The mobile header has no burger menu, navigation is hidden | `frontend/components/layout/Header.tsx:41,57-91` | 6 | — | 6.1 |
| 08-Q5 | important | 08 | Messages are not adaptive: the dialogue list has a fixed width | `frontend/app/me/messages/page.tsx:143-145` | 6 | — | 6.1 |
| 08-Q6 | important | 08 | API errors in the cabinet are disguised as an empty state | `frontend/app/me/*/page.tsx (9 pages)` | 6 | 09-Q10, 10-Q7 | 6.2 |
| 08-Q7 | important | 08 | Optimistic changes on error, create/delete without try/catch | `frontend/app/me/saved-searches/page.tsx:38-46 and others` | 6 | — | 6.2 |
| 10-Q7 | important | 10 | C2C empty and error states are silent or render null | `LocalListingForm.tsx:107; frontend/app/local/[id]/edit/page.tsx:24` | 6 | 08-Q6, 09-Q10 | 6.2 |
| 11-Q1 | important | 11 | The sitemap takes only the first page of each list | `frontend/app/sitemap.ts:10-13,19` | 6 | — | 6.3 |
| 11-Q2 | important | 11 | Lot URLs in the sitemap do not match the canonical | `frontend/app/sitemap.ts:45; frontend/app/listings/[id]/page.tsx:43` | 6 | — | 6.3 |
| 11-Q3 | important | 11 | Double suffix «\| AUTOforYOU» in the title of legal pages | `frontend/app/privacy/page.tsx:5; frontend/app/layout.tsx:14` | 6 | — | 6.3 |
| 11-Q4 | important | 11 | robots does not close /me, /b2b, /local/new; they have no noindex | `frontend/app/robots.ts:10-11; frontend/app/layout.tsx:25-28` | 6 | — | 6.3 |
| 12-S2 | critical | 12 | No HTTPS: nginx only on :80, Django redirects to a non-existent https | `nginx/nginx.conf:10,35,54-61; core/settings.py:423,429` | 7 | — | 7.1 |
| 01-S9 | important | 01 | No CSP; HSTS in nginx is commented out | `core/settings.py:418-431; nginx/nginx.conf:61` | 7 | 12-S3 | 7.1 |
| 01-S10 | important | 01 | DEBUG=true in production disables SECURE_* and enables the known SECRET_KEY | `core/settings.py:25-27,419; docker-compose.yml:36` | 7 | — | 7.2 |
| 01-C1 | important | 01 | S3 is configured with settings removed in Django 5.1, media will not go to S3 | `core/settings.py:174-191` | 7 | — | 7.2 |
| 12-S3 | important | 12 | Next pages have no HSTS, CSP and other security headers | `nginx/nginx.conf:9-62; frontend/next.config.ts:12-36` | 7 | 01-S9 | 7.1 |
| 12-S4 | important | 12 | .dockerignore lets .claude, pgdata, dump.sql into the image | `Dockerfile.backend:25; .dockerignore:1-20` | 7 | — | 7.3 |
| 12-S5 | important | 12 | All containers run as root | `Dockerfile.backend:13-33; Dockerfile.frontend:24-34` | 7 | — | 7.3 |
| 12-S6 | important | 12 | There are no Postgres backups at all | `docker-compose.yml:4-23; DEPLOY_NOTES.md:7-20,146-149` | 7 | — | 7.4 |
| 12-S8 | important | 12 | Access logs with a query string (personal data) and without rotation, no LOGGING | `docker/entrypoint.sh:32; nginx/nginx.conf; docker-compose.yml` | 7 | — | 7.2 |
| 12-S9 | important | 12 | Throttling is bypassed by substituting X-Forwarded-For (no NUM_PROXIES) | `nginx/nginx.conf:34,45; core/settings.py:219-240` | 7 | — | 1.5 |
| 12-S13 | important | 12 | No error monitoring (Sentry or similar) and no alerts | `requirements.txt:1-25; core/settings.py` | 7 | — | 7.6 |
| 12-C1 | important | 12 | Part of the env variables read by the code is not described in .env*.example | `core/settings.py:312 and others; .env.example; .env.docker.example` | 7 | — | 7.7 |
| 12-C2 | important | 12 | NEXT_PUBLIC_DEMO_MODE is not passed into the Docker build of the front end | `Dockerfile.frontend:15-19; docker-compose.yml:59-62` | 7 | 09-C3 | 2.6, 7.7 |
| 12-Q1 | important | 12 | deploy.sh does not load .env, no git pull, no backup, no rollback | `deploy.sh:8-19,63-75` | 7 | — | 7.5 |
| 12-Q2 | important | 12 | The deploy job is red on every push to main | `.github/workflows/ci-cd.yml:178-192` | 7 | — | 7.5 |
| 12-Q4 | important | 12 | Incomplete healthchecks, no /healthz | `docker-compose.yml:26-28,46-51,55-67,85-140` | 7 | — | 7.3 |
| 12-Q11 | important | 12 | DEPLOY_NOTES.md is outdated (SQLite, dumpdata) | `DEPLOY_NOTES.md:7-20,38-53,144-171,224-233` | 7 | — | 7.5 |

## Summary counts

Total in the register: **166** (critical 21, important 145).

### By package

| Package | Critical | Important | Total |
|---|---|---|---|
| 01 | 2 | 12 | 14 |
| 02 | 1 | 9 | 10 |
| 03 | 1 | 10 | 11 |
| 04 | 1 | 6 | 7 |
| 05 | 2 | 16 | 18 |
| 06 | 2 | 13 | 15 |
| 07 | 2 | 7 | 9 |
| 08 | 2 | 12 | 14 |
| 09 | 2 | 13 | 15 |
| 10 | 1 | 10 | 11 |
| 11 | 2 | 8 | 10 |
| 12 | 2 | 15 | 17 |
| 13 | 1 | 14 | 15 |
| **Total** | **21** | **145** | **166** |

### By brief stages

| Stage | Critical | Important | Total |
|---|---|---|---|
| 0 | 0 | 9 | 9 |
| 1 | 10 | 36 | 46 |
| 2 | 5 | 25 | 30 |
| 3 | 1 | 10 | 11 |
| 4 | 3 | 32 | 35 |
| 5 | 1 | 8 | 9 |
| 6 | 0 | 9 | 9 |
| 7 | 1 | 16 | 17 |
| **Total** | **21** | **145** | **166** |

### Findings «desirable» (not included in the register)

Only the S- and Q-findings with the level «desirable» in the tables of the reports were counted.

| Package | Desirable |
|---|---|
| 01 | 16 |
| 02 | 11 |
| 03 | 12 |
| 04 | 11 |
| 05 | 14 |
| 06 | 14 |
| 07 | 14 |
| 08 | 18 |
| 09 | 11 |
| 10 | 14 |
| 11 | 10 |
| 12 | 12 |
| 13 | 16 |
| **Total** | **173** |

The other C-findings (configuration) have no level in the reports and are not included in the register. Caveat: in the report 08 the counter «important» 15 is 3 more than the number of important S/Q (12), that is, three C-findings 08-C* were counted as important, but the report does not specify which ones (by the "Итог" these are candidates from 08-C1…C5). In the report 09 the counter «desirable» 14 includes 09-C4…C6.

## Duplicate groups

- **G1. JWT in localStorage instead of httpOnly cookie (+CSRF, text of the cookie page):** 01-S1, 08-S1, 08-S3, 09-S1, 10-S2, 11-S5
- **G2. No request to the broker after the calculation (the main scenario):** 02-Q1, 07-Q2, 09-Q1
- **G3. No broker role:** 01-S7, 02-S6, 06-S9, 08-Q8 (related outside the register: 06-C8)
- **G4. No account deletion and data export:** 01-S6, 08-S6, 11-S2 (related outside the register: 06-S11)
- **G5. No password reset/change and session revocation:** 01-S3, 08-S5
- **G6. No email confirmation and CAPTCHA:** 01-S4, 01-S5, 08-S4
- **G7. Photo upload: type, size, EXIF, names:** 03-S5, 04-S4, 05-S1, 05-S2, 13-S8 (related outside the register: 12-S7)
- **G8. Counterparties' email / listing-buyers:** 06-S5, 10-S3, 13-S1 (related outside the register: 08-S11)
- **G9. owner_name reveals part of the email:** 05-S3, 10-S1
- **G10. The owner of a C2C ad is determined on the front end by name:** 05-Q10, 10-Q2 (related outside the register: 10-S4)
- **G11. Any logged-in user creates a Listing → publication without moderation (site and channel):** 04-S1, 07-S1 (related outside the register: 13-S12, 02-S5)
- **G12. VIN of all cars via the public /api/v1/vehicles/:** 04-S2, 13-S5
- **G13. EV excise always 0 (no battery capacity):** 02-Q3, 09-Q4
- **G14. Checkout: the sum from the client (issue #24):** 06-S2, 13-S6 (related outside the register: 06-C1)
- **G15. C2C ads are not published to the Telegram channel:** 05-Q11, 07-Q3
- **G16. No CSP and security headers:** 01-S9, 12-S3 (related outside the register: 08-S9)
- **G17. Non-numeric price filter → ValidationError → 500:** 04-Q1, 05-Q4
- **G18. The front end reads err.detail instead of err.data:** 09-Q8, 10-Q6
- **G19. Any 401 redirects a guest to /login:** 08-Q2, 09-Q7
- **G20. API errors disguised as an empty state:** 08-Q6, 09-Q10, 10-Q7
- **G21. Demo flag — the build variable NEXT_PUBLIC_DEMO_MODE:** 09-C3, 12-C2 (related outside the register: 02-C2, 02-C3, 08-C2, 11-C11)
- **G22. The self-chosen role is used as a sign of rights:** 01-Q3, 09-S2 (related outside the register: 04-S6, 05-Q22)

Total duplicate groups: **22**.

## Desirable

Added at step 11 (part 2). The rows of the register above were not changed. Here are all findings of the level «desirable» from the reports 01–13 (173) and C-findings without a level (109), in total 282. The detailed "essence – decision – where" for each finding is in `docs/audit/31_LEFTOVERS.md`, section 6. A finding with two tasks is listed in both rows; its main place is the first one in 31_LEFTOVERS. Stage 9 — "After launch"; "not doing" — the reason in one phrase in 31_LEFTOVERS, 6.3–6.4.

Result: into a task — 255, stage 9 — 14, not doing — 13.

### Into task X.Y

| Task | Findings |
|---|---|
| 0.2 | 13-Q10, 13-Q15, 13-C1, 13-C2 |
| 0.3 | 13-Q3, 13-Q4, 13-Q7, 13-Q8, 13-Q9, 13-Q10 |
| 0.4 | 13-S10, 13-C4, 13-C5 |
| 0.5 | 08-S7, 10-S7 |
| 0.6 | 13-Q11, 13-Q12, 13-Q17, 13-Q19, 13-C3 |
| 1.1 | 03-S6, 12-Q13 |
| 1.2 | 01-Q10, 04-S6, 05-Q22, 01-C12 |
| 1.3 | 01-S13, 01-Q7, 01-C9 |
| 1.4 | 08-S7, 08-S12, 08-Q3, 08-Q16, 10-S7 |
| 1.5 | 01-S16, 08-S8, 12-S10 |
| 1.6 | 01-S11, 08-Q10, 01-C6 |
| 1.7 | 01-S12, 01-Q4, 01-C6 |
| 1.8 | 01-S17, 06-S11 |
| 1.9 | 06-S12, 08-S11, 10-S4 |
| 1.10b | 12-S7, scenario 23-P53 |
| 1.12 | 11-S7 (client part — Н-32), 11-S8, 08-C1, 11-C1, 11-C2, 11-C3, 11-C4, 11-C5 |
| 2.2 | 07-C1, 07-C2, 07-C3 |
| 2.5 | 02-S4, 02-Q9, 02-Q10, 02-Q14, 02-Q15, 13-Q14, 02-C6, 02-C7, 02-C14 |
| 2.6 | 02-S3, 02-Q8, 09-S5, 09-Q11, 02-C1, 02-C2, 02-C3, 02-C4, 02-C5, 02-C11, 02-C13, 09-C5, 09-C6, 04-C2 |
| 2.8 | 02-S5, 04-S5, 04-Q8, 09-S4, 13-S12, 04-C1 |
| 2.9 | 01-Q11, 04-S6, 04-S7, 04-Q6, 09-Q9 |
| 2.10 | 04-Q4, 04-Q5, 04-Q9, 09-Q18 |
| 2.11 | 08-S10, 07-Q8, 08-C8, 04-C5 |
| 3.1 | 03-Q12, 03-C4, 03-C5, 03-C9, 01-C7, 07-C5 |
| 3.2 | 05-S8, 03-S7, 03-Q8, 03-Q9, 03-Q10, 03-C3, 03-C6, 03-C7 |
| 3.3 | 03-Q7, 03-Q11, 03-Q13, 03-Q15, 03-C2, 03-C8, 04-C3 |
| 3.4 | 02-Q13, 03-S4, 03-Q14, 07-S9, 02-C8, 02-C12, 03-C10, 04-C4, 01-C3, 06-C2 |
| 4.1 | 06-S10, 06-S13, 06-Q14, 06-C1, 06-C3, 10-C1, 05-C1, 05-C2, 05-C7 |
| 4.2 | 10-S5, 10-S6, 10-Q12, 10-Q15, 10-Q16, 10-C2, 10-C3 |
| 4.3 | 05-S9, 05-Q13, 05-Q14, 10-Q18, 05-C4, 10-C7 |
| 4.4 | 05-Q15, 05-Q21, 09-Q13, 09-Q16, 10-Q13, 10-Q14, 10-Q17, 10-C4, 10-C5, 10-C6, 05-C5 |
| 4.5 | 05-S10, 05-Q16, 05-Q17, 05-Q18, 05-Q20, 13-S11, 05-C3 |
| 4.6 | 06-Q8, 06-Q12 |
| 4.7 | 06-Q7, 06-Q9, 06-Q11, 06-Q13, 06-C5, 06-C7, 06-C8 (dependency 4.7 ← 1.2) |
| 5.1 | 07-S4, 07-S8, 07-Q9, 07-C4 |
| 5.2 | 07-Q7, 07-Q10, 07-Q14, 07-C6, 07-C7, 07-C8 |
| 5.4 | 07-S5, 07-S6, 07-S7, 07-Q11, 07-Q12, 07-Q13, 08-C4 |
| 6.1 | 09-Q15, 10-Q9 |
| 6.2 | 08-Q18, 08-Q20 |
| 6.3 | 05-Q19, 09-Q14, 10-Q11, 11-Q5, 11-Q6, 11-Q8, 11-Q12, 13-Q16 |
| 6.4 | 06-Q15, 08-Q12, 01-C4, 01-C14, 08-C2, 08-C3, 08-C5, 08-C7, 09-C4, 11-C6, 11-C7, 11-C8, 11-C9, 11-C10, 11-C11 |
| 6.5 | 08-Q11, 08-Q13, 08-Q14, 08-Q19, 09-Q12, 10-Q10 |
| 7.1 | 01-S18, 08-S9, 12-Q12, 01-C10, 12-C3 |
| 7.2 | 01-S14, 01-S15, 01-Q9, 01-C2, 01-C8, 01-C13, 12-C5, 12-C6 |
| 7.3 | 12-S12, 12-Q3, 12-Q5, 12-Q6, 12-Q7, 12-Q10, 12-C10 |
| 7.5 | 12-S11, 12-Q9, 12-C4, 12-C7 |
| 7.6 | 08-Q17 |
| 7.7 | 06-C10, 05-C6, 12-C9 |

Note: secondary assignments (for example 07-C1 in 5.4 together with 2.2, and 03-S4 and 07-S9 in 7.2 together with 3.4) are listed in 31_LEFTOVERS, section 6; the table above counts by the main assignment. Rows were added to the task files 1.2, 1.3, 1.4, 1.7, 1.9, 2.5, 2.6, 2.8, 2.9, 2.11, 3.2, 4.1, 4.2, 4.4, 4.5, 4.7, 6.3, 6.4, 7.2, 7.7.

### Stage 9

01-Q5, 02-Q11, 02-Q12, 04-Q7, 05-Q12 (Н-14: E5 and E9.1), 06-Q10, 08-Q15, 09-Q17, 11-Q7 (Н-12), 11-Q9 (Н-35), 11-Q10 (Н-35), 11-Q11 (with Н-32), 01-C5, 01-C11.

### Not doing

01-Q6, 01-Q8, 04-Q10, 04-Q11, 06-Q16, 02-C9 and 02-C10 (values are entered by the owner in the admin), 08-C6, 04-C6, 12-C8, 06-C4, 06-C6, 06-C9.

## Benchmark items of the level «Launch»

Added at step 14. Here are all benchmark items whose "Priority" column reads «Launch» in the reports `docs/audit/31_PARITY_A_B.md` … `39_PARITY_Q_R.md`. Packages: E1 — A, B; E2 — C, D; E3 — E, F; E4 — G, H; E5 — I, J; E6 — K, L; E7 — M, N; E8 — O, P; E9 — Q, R. The numbers of the new tasks Н-NN are taken from section 2 in `docs/audit/32_NEW_TASKS_INDEX.md`; the decisions on "Growth" are taken from `docs/ANSWERS.md`. Discrepancies with the general table of Н-items: F2.3, E9.1 and G5.x are marked "Growth" in the reports, so they are not in this section (their collection from the launch is handled by 8.8 and 4.4).

Counts: total items **207**; in tasks of stages 0–8 — **203**; moved to stage 9 by ANSWERS (Growth) — **2** (I4, P4.3); with status "present" (no task needed) — **2** (C5.1, C6.1). By package: E1 — 19, E2 — 20, E3 — 15, E4 — 23, E5 — 18, E6 — 28, E7 — 26, E8 — 27, E9 — 31.

| Item | Package | Status | Task |
|---|---|---|---|
| A1.1 | E1 | missing | 8.1 |
| A2.2 | E1 | missing | 8.3 |
| A3.1 | E1 | partial | 8.2 |
| A3.2 | E1 | missing | 8.2 |
| A4.3 | E1 | already in task | 4.4 |
| A4.4 | E1 | already in task | 3.4 |
| A5.1 | E1 | partial | 4.2 |
| A5.2 | E1 | already in task | 3.2 |
| A5.6 | E1 | partial | 4.2 |
| B2.1 | E1 | partial | 3.2 |
| B3.2 | E1 | missing | 8.3 |
| B3.3 | E1 | missing | 8.3 |
| B4.1 | E1 | partial | 4.2, 8.4 |
| B4.3 | E1 | missing | 8.4 |
| B4.4 | E1 | already in task | 1.10 |
| B5.1 | E1 | missing | 8.5 |
| B5.2 | E1 | partial | 8.5 |
| B6.2 | E1 | partial | 4.2, 6.4 |
| B7.2 | E1 | missing | 8.5 |
| C1.1 | E2 | partial | 1.2 |
| C1.3 | E2 | partial | 4.5 |
| C1.4 | E2 | already in task | 2.8, 5.2 |
| C2.1 | E2 | partial | 8.5 |
| C3.3 | E2 | already in task | 4.5 |
| C4.1 | E2 | partial | 4.2, 4.3 |
| C4.2 | E2 | already in task | 4.3 |
| C4.3 | E2 | already in task | 4.3 |
| C4.4 | E2 | missing | 4.2, 4.3 |
| C5.1 | E2 | present | —present |
| C5.2 | E2 | partial | 4.5, 1.2 |
| C6.1 | E2 | present | —present |
| C6.4 | E2 | missing | 1.13 |
| C7.1 | E2 | missing | 1.13 |
| C7.2 | E2 | missing | 1.13, 1.12 |
| C8.1 | E2 | missing | 8.6 |
| D1.1 | E2 | partial | 8.6 |
| D2.1 | E2 | already in task | 1.6 |
| D2.4 | E2 | already in task | 1.2 |
| D3.1 | E2 | partial | 8.6, 1.9 |
| E1.1 | E3 | partial | 4.4, 8.3 |
| E1.8 | E3 | missing | 8.3 |
| E2.1 | E3 | partial | 4.4, 8.3 |
| E3.3 | E3 | already in task | 4.4 |
| E4.2 | E3 | partial | 6.3 |
| E4.3 | E3 | partial | 6.3 |
| E6.1 | E3 | partial | 8.3 |
| E7.1 | E3 | already in task | 4.4 |
| E7.2 | E3 | partial | 4.4 |
| F2.2 | E3 | missing | 8.3 |
| F3.2 | E3 | missing | 1.6, 4.5 |
| F3.3 | E3 | already in task | 4.5 |
| F5.2 | E3 | partial | 6.3 |
| F6.1 | E3 | partial | 4.3 |
| F6.2 | E3 | partial | 4.3 |
| G1.3 | E4 | missing | 4.3 |
| G1.4 | E4 | already in task | 4.3 |
| G2.1 | E4 | already in task | 4.3 |
| G2.2 | E4 | already in task | 4.3 |
| G2.3 | E4 | partial | 4.3, 4.7 |
| G2.4 | E4 | missing | 4.3 |
| G2.5 | E4 | missing | 4.3 |
| G2.6 | E4 | partial | 4.3 |
| G4.1 | E4 | already in task | 4.2, 4.3 |
| G4.2 | E4 | partial | 4.3 |
| G4.3 | E4 | partial | 4.3 |
| G4.4 | E4 | already in task | 4.3 |
| G4.5 | E4 | already in task | 4.3 |
| H1.2 | E4 | partial | 4.3 |
| H2.3 | E4 | already in task | 4.4 |
| H4.3 | E4 | missing | 4.9 |
| H5.1 | E4 | already in task | 1.7 |
| H5.3 | E4 | already in task | 1.8 |
| H5.6 | E4 | already in task | 1.8 |
| H5.7 | E4 | already in task | 1.8 |
| H6.1 | E4 | missing | 4.9 |
| H6.2 | E4 | already in task | 4.1 |
| H7.2 | E4 | already in task | 2.1, 2.3, 2.4 |
| I1.6 | E5 | partial | 4.1 |
| I1.7 | E5 | already in task | 4.3, 4.1 |
| I3.1 | E5 | already in task | 4.1 |
| I3.2 | E5 | already in task | 4.1 |
| I3.3 | E5 | already in task | 4.1 |
| I3.4 | E5 | already in task | 4.1, 3.4 |
| I3.5 | E5 | partial | 4.1 |
| I3.8 | E5 | already in task | 3.4, 4.1 |
| I3.9 | E5 | partial | 7.7 |
| I4 | E5 | missing | 9.17 (Growth per ANSWERS) |
| J1.2 | E5 | already in task | 1.2 |
| J1.3 | E5 | already in task | 2.9 |
| J1.4 | E5 | already in task | 1.2, 8.6 |
| J1.5 | E5 | partial | 3.4 |
| J1.6 | E5 | already in task | 2.9 |
| J2.1 | E5 | missing | 8.6 |
| J4.1 | E5 | already in task | 2.9 |
| J4.2 | E5 | already in task | 2.9, 1.4, 1.2 |
| K1.4 | E6 | already in task | 2.7 |
| K1.5 | E6 | already in task | 2.7 |
| K1.6 | E6 | already in task | 2.6, 2.3 |
| K3.1 | E6 | already in task | 2.1, 2.3 |
| K3.2 | E6 | already in task | 2.1 |
| K3.3 | E6 | missing | 2.1, 2.2, 2.3, 2.4 |
| K3.4 | E6 | already in task | 2.1 |
| K4.1 | E6 | already in task | 2.4 |
| K4.4 | E6 | already in task | 2.4 |
| K5.1 | E6 | already in task | 2.2 |
| K5.2 | E6 | missing | 2.12 |
| K5.3 | E6 | partial | 2.12 |
| K6.1 | E6 | partial | 2.3, 2.4 |
| K6.2 | E6 | already in task | 2.10 |
| K6.4 | E6 | already in task | 2.10 |
| K6.5 | E6 | already in task | 2.10 |
| K7.1 | E6 | missing | 2.13 |
| K7.2 | E6 | missing | 2.13 |
| L1.3 | E6 | already in task | 2.2, 4.7, 5.4 |
| L2.1 | E6 | partial | 3.4, 2.12 |
| L3.1 | E6 | already in task | 1.6 |
| L3.2 | E6 | already in task | 1.7 |
| L3.3 | E6 | already in task | 4.5, 3.4 |
| L3.4 | E6 | partial | 4.3 |
| L3.6 | E6 | partial | 4.4 |
| L4.1 | E6 | already in task | 5.4 |
| L4.2 | E6 | already in task | 5.4 |
| L4.3 | E6 | already in task | 5.4 |
| M1.1 | E7 | already in task | 1.5 |
| M1.2 | E7 | already in task | 1.6, 1.7 |
| M1.3 | E7 | partial | 4.5 |
| M1.4 | E7 | partial | 4.7 |
| M1.5 | E7 | partial | 2.1, 2.6 |
| M1.6 | E7 | partial | 4.5 |
| M2.2 | E7 | already in task | 4.5 |
| M2.3 | E7 | partial | 1.9, 2.8 |
| M2.4 | E7 | partial | 4.2, 4.7 |
| M3.2 | E7 | partial | 4.7 |
| M4.1 | E7 | partial | 7.2, 1.12 |
| M4.2 | E7 | already in task | 7.2, 7.6, 1.1 |
| M5.1 | E7 | partial | 1.1 |
| M5.2 | E7 | already in task | 1.1 |
| M5.3 | E7 | already in task | 1.1, 7.2 |
| N1.1 | E7 | partial | 6.4 |
| N1.2 | E7 | partial | 6.4 |
| N2.1 | E7 | already in task | 1.12 |
| N2.2 | E7 | already in task | 1.12 |
| N3.2 | E7 | partial | 1.12 |
| N4.1 | E7 | partial | 1.14 |
| N4.2 | E7 | partial | 1.14 |
| N4.3 | E7 | partial | 1.14 |
| N4.4 | E7 | partial | 1.12, 0.5, 1.14 |
| N5.1 | E7 | missing | 1.14 |
| N6.1 | E7 | partial | 8.5 |
| O1.1 | E8 | partial | 6.3 |
| O1.2 | E8 | partial | 6.3 |
| O1.3 | E8 | partial | 6.3 |
| O1.5 | E8 | partial | 6.3 |
| O1.6 | E8 | partial | 6.3 |
| O2.1 | E8 | missing | 2.1, 2.2, 2.3, 2.4 |
| O2.2 | E8 | missing | 2.14 |
| O2.3 | E8 | missing | 2.14 |
| O3.1 | E8 | partial | 1.14, 3.5 |
| O3.2 | E8 | missing | 3.5 |
| O3.4 | E8 | missing | 3.5, 1.12 |
| O6.1 | E8 | missing | 6.5 |
| O6.2 | E8 | partial | 8.4, 2.11, 6.5 |
| O6.4 | E8 | partial | 7.1, 6.5 |
| P1.2 | E8 | missing | 8.7, 2.6 |
| P1.4 | E8 | partial | 8.7 |
| P2.2 | E8 | already in task | 2.2, 5.4 |
| P2.3 | E8 | partial | 1.12, 2.13 |
| P2.5 | E8 | already in task | 2.13 |
| P3.1 | E8 | partial | 1.2, 2.4 |
| P3.2 | E8 | partial | 1.2, 1.11 |
| P3.3 | E8 | partial | 1.2 |
| P3.4 | E8 | already in task | 1.13 |
| P4.3 | E8 | missing | 9.33 (Growth per ANSWERS) |
| P5.1 | E8 | already in task | 3.1 |
| P5.2 | E8 | already in task | 3.1, 3.2, 3.3, 3.4, 7.7 |
| P5.3 | E8 | partial | 3.1, 1.6, 7.6, 3.5 |
| Q1.1 | E9 | already in task | 7.4 |
| Q1.2 | E9 | already in task | 7.4 |
| Q1.3 | E9 | already in task | 7.4 |
| Q1.4 | E9 | already in task | 7.4 |
| Q2.1 | E9 | already in task | 7.6 |
| Q2.2 | E9 | already in task | 7.3 |
| Q2.3 | E9 | partial | 7.6, 7.3, 7.7 |
| Q2.4 | E9 | partial | 7.6, 2.12 |
| Q2.5 | E9 | already in task | 7.2 |
| Q3.1 | E9 | partial | 2.12, 3.4, 8.9 |
| Q3.2 | E9 | missing | 8.9 |
| Q3.5 | E9 | partial | 4.3, 2.12 |
| Q3.6 | E9 | partial | 1.7, 2.6, 4.5, 7.2, 1.13 |
| Q3.7 | E9 | already in task | 7.3 |
| Q4.1 | E9 | missing | 4.1, 1.12, 6.4 |
| Q5.2 | E9 | already in task | 7.5 |
| Q5.3 | E9 | already in task | 0.1 |
| Q5.4 | E9 | already in task | 7.5 |
| R1.1 | E9 | partial | 6.1 |
| R1.2 | E9 | already in task | 0.4, 6.1 |
| R1.3 | E9 | missing | 7.7, 6.5 |
| R2.1 | E9 | already in task | 6.1 |
| R2.2 | E9 | missing | 6.6 |
| R3.1 | E9 | partial | 6.2 |
| R3.2 | E9 | already in task | 6.2 |
| R3.4 | E9 | partial | 7.6, 7.1, 7.5 |
| R4.1 | E9 | already in task | 6.5 |
| R4.2 | E9 | partial | 6.5 |
| R4.3 | E9 | already in task | 6.5 |
| R4.4 | E9 | partial | 6.5 |
| R6.1 | E9 | partial | 6.4, 1.12 |

## Changes after reconciliation with the business plan (prompt 02, step 2, 2026-10-12)

Tasks in the column "Task" of the main table were not renamed: the files remained. The wave labels change. The critical and important findings of the freeze are closed by a flag; the full fix — when unfreezing.

| Finding | Task | New status | How it is closed / why it is not needed in WAVE-1 |
|---|---|---|---|
| 09-Q2, 04-Q3, 09-Q8, 09-Q10, 20-G1 | 2.9 | FROZEN | B2B board and dealers: 404 via `B2B_ENABLED`/`DEALERS_ENABLED` (task 2.8), not in navigation and sitemap |
| 04-Q2, 20-G3 | 2.10 | FROZEN | `SHIPMENTS_ENABLED=false`, `/me/shipments` removed (2.8) |
| 09-S3 | 2.11 | FROZEN | lot photos in `off` mode, lots behind `LOTS_ENABLED` (2.8) |
| 03-Q2, 03-Q3, 03-Q6 | 3.3 | FROZEN | lot import is off; 3.4a no longer depends on 3.3 |
| 03-S2, 03-S3, 03-Q1, 03-Q4, 03-Q5 | 3.2a | WAVE-1 (narrowed) | NHTSA + stub forbidden on production; Opendatabot/real carVertical in `off` mode behind a flag (03-S2, 03-Q1, 03-Q4 — in part of the register and reports closed by the flag `VIN_REPORTS_ENABLED`, fully — when unfreezing; 03-S3 in the part for NHTSA and 03-Q5 (`autoretry_for`) are done in 3.2a) |
| 23-P25, 23-P26 | 3.2b | FROZEN | `/vin-check` is not built |
| 07-S1 | 5.2 → WAVE-2 | channel signal off | the signal of publication to the channel does not fire at `LOTS_ENABLED=false` (2.8) |
| 07-S2, 07-Q4, 07-Q5 | 5.2 → WAVE-2 | moved | there is no publication to the channel in WAVE-1; it is built on C2C together with 5.3 |
| 05-S6, 10-Q1, 05-Q10, 10-Q2, 10-Q3, 10-Q4, 10-Q5, 10-Q6 | 4.2, 4.5a | WAVE-2 | seeding (decision after prompt 02): ads are entered by staff via the admin, the phone in WAVE-1 only for authorised users, for a guest — 4.5a in WAVE-2; 05-S6 does not arise in WAVE-1 while the phone is hidden from guests (6.7) |
| 05-Q9 | 4.5b | WAVE-2 | reports closed by the flag (6.7) |
| 06-S6, 06-Q1, 06-Q5, 06-Q6, 06-Q2, 06-Q3, 06-Q4, 05-S7, 05-Q1, 05-Q2, 05-Q8 | 4.4, 4.6, 4.7 | WAVE-2, closed by flag | in the seeding (6.7) correspondence, deals, favourites and saved searches are closed with 404 until `C2C_PUBLIC_POSTING_ENABLED=true` |
| 05-Q3, 05-Q4 | 4.4 (minimum — 6.7) | WAVE-1 in 6.7 | public catalogue search: 400 for a non-numeric filter, price in one currency |
| Н-46 (R2.2) | 6.6 | WAVE-2 | in WAVE-1 there is no lot card; the mobile panel of SEO pages — in 2.16 |

The benchmark items "Launch" linked to 2.9, 2.10, 2.11, 3.2b, 3.3, 5.2 and 6.6 (in the section below) remain linked to these tasks: for the frozen ones they are not required for the launch of WAVE-1.

New BP tasks (they do not close audit findings): 2.15 (request log), 2.16 (SEO pages), 4.10, 4.11, 4.12.

## Check by script (step 14, 2026-10-04)

Command: `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe docs/audit/check_traceability.py .`

```
Tasks (files 0–8 + stage 9 in ROADMAP): 115
Critical/important findings in reports 01–13: 161; rows in the main table: 169
Benchmark items «Launch» in 31–39: 204; rows in the traceability section: 207
Beyond those recognised in the reports (check manually): J4.2, O3.2, Q3.2
Errors: 0
```

204 against 207: in the rows J4.2, O3.2, Q3.2 of reports 35/38/39 the text contains an unescaped `|`, the parser does not recognise them. All three are in the table above (J4.2 → 2.9, O3.2 → 3.5, Q3.2 → 8.9), the priority «Launch» was checked manually. 169 rows of the main table against 161 recognised findings: the register additionally contains cross-cutting findings 20-G* and C-findings of the level «important».
