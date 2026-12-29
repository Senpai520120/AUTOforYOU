# 20 — End-to-end scenarios (phase C)

Branch `finish-site` @ `d4cbfab`. The code was not changed. Basis: the reports `00_MAP`, `01`…`13` and a spot check of the code (grep and reading of functions). Not run in a browser: the Playwright stack does not start on Windows (12-Q14).

States: **works**, **partial** (the step passes, but with a defect that affects the result), **breaks** (the step exists, but the scenario stops at it), **missing** (the function does not exist).

New findings of this report have IDs `20-G*`. Their summary is at the end.

---

## 1. Registration → email confirmation → sign-in → password reset → account deletion

| # | Step | Frontend | Backend | State | Where it breaks and why | ID |
|---|---|---|---|---|---|---|
| 1 | Registration with consent | `frontend/app/register/page.tsx:16-36` (`apiFetch` → `/login?registered=1`, `:28`) | `POST /api/v1/auth/register/` → `RegisterView` `users/views.py:40-44`, `RegisterSerializer` `users/serializers.py:8-37` | partial | It works. There is no captcha. The `dealer` role can be chosen by oneself; the cabinet shows «Перекупник» without verification (`frontend/app/me/page.tsx:42`). The login page does not read the `registered=1` parameter. The existence of an email is revealed | 01-S5, 08-S4, 01-Q3, 08-Q10, 01-S11 |
| 2 | Email confirmation | — | — (the field `is_email_verified` `users/models.py:40` is not set anywhere) | **missing** | There are no letters, links, endpoint and page. Without confirmation all actions are available | 01-S4, 08-S4 |
| 3 | Sign-in | `frontend/app/login/page.tsx:15-26`, `frontend/lib/auth-context.tsx:80-92` | `POST /api/v1/auth/token/` (SimpleJWT) `users/urls.py:27` | partial | Sign-in passes, but the tokens lie in localStorage (`auth-context.tsx:88-89`). After 15–30 minutes the session breaks: `api/client.ts:3-15` does not save the rotated refresh (with `ROTATE_REFRESH_TOKENS` + `BLACKLIST_AFTER_ROTATION`, `core/settings.py:350-351`), and parallel 401s from the header lead to a race. Any error (429, 500) is shown as «Невірний email або пароль» (`auth-context.tsx:86`). There is no limit of attempts per account | 01-S1, 08-S1, 08-Q1, 08-S8, 01-S2 |
| 3a | Sign-out | `auth-context.tsx:28-33` | `POST /api/v1/auth/token/logout/` `users/views.py:25-37` (the frontend does not call it) | partial | Only localStorage is cleared; the refresh stays valid for 7 days | 08-S2, 01-S13 |
| 4 | Password reset by email | no link «Забули пароль?» (`login/page.tsx:49-51`) | no endpoint (`users/urls.py:25-36`) | **missing** | There are neither endpoints nor pages. There is also no password change in the cabinet and no revocation of all sessions. SMTP by default writes to the console (`core/settings.py:335-338`), so even after implementation the letter would not be sent without configuration | 01-S3, 08-S5, 01-C7 |
| 5 | Account deletion (and data export) | not in `frontend/app/me/page.tsx:17-28` | no endpoint | **missing** | There is no mechanism. The privacy policy promises this right. Deleting a user through the admin cascades and erases the deals and the correspondence of the other side (`deals/models.py:20,26`, `messaging/models.py:16,64`) | 01-S6, 08-S6, 11-S2, 06-S11 |

**The scenario passes up to step 1.** Step 3 (sign-in) is available even without step 2, but the session does not live longer than 15–30 minutes.
What is needed for it to pass in full: email confirmation with a captcha (01-S4, 01-S5, 08-S4), a stable session in an httpOnly cookie with the refresh fixed (01-S1, 08-S1, 08-Q1, 08-S2), password reset and change with revocation of sessions and a configured SMTP (01-S3, 08-S5, 01-C7), account deletion and export with anonymization instead of a cascade (01-S6, 08-S6, 11-S2, 06-S11), a limit of sign-in attempts (01-S2).

---

## 2. Calculator → request → notification to the broker → the broker's work with the status

| # | Step | Frontend | Backend | State | Where it breaks and why | ID |
|---|---|---|---|---|---|---|
| 1 | Calculation of the turnkey price | `frontend/app/calculator/page.tsx:37-51` → `pricingApi.calculate` (`frontend/api/pricing.ts:16-17`) | `POST /api/v1/pricing/calculate/` → `CalculateView` `pricing/views.py:144`, the pure function `pricing/calculator.py` | partial | On the seed tariffs it calculates. The EV excise is always 0 (there is no battery field). The pension contribution is chosen by the auction price. 422 «no tariffs» and 500 are shown as raw JSON (`page.tsx:47`). An anonymous user with an expired token is thrown to `/login` (`api/client.ts:31-38`) | 02-Q2, 02-Q3, 09-Q4, 09-Q6, 09-S5, 09-Q7 |
| 2 | The result and the mark «примерно» (approximately) | `frontend/components/calculator/CalcBreakdown.tsx:14-56`, `DemoBanner.tsx:4` | `is_estimate` is a constant `pricing/views.py:335,341`; `Calculation` is written with `user`, if the user is signed in (`pricing/views.py:329`) | partial | The breakdown is shown. The demo banner depends on the build flag, not on the data. There is no delivery within Ukraine and no broker services. The labels «Пошлина 10%» and «НДС 20%» are hardcoded | 02-C2, 09-C3, 09-Q5, 09-C2 |
| 3 | Request (name, phone, contact method, parameters, consent) | none: `CalcBreakdown.tsx:51-53` ends with the calculation number and `warning` | no model, serializer or endpoint (grep for `Lead`/`Inquiry`/`contact_method` is empty) | **missing** | The scenario is cut off here | 02-Q1, 09-Q1 |
| 4 | Instant notification to the broker (Telegram + admin) | — | none. There are no broker messages in `telegram_bot/`. The broker's chat_id is set neither in `.env` nor in the admin | **missing** | There is nothing to send. The recipient is not defined | 07-Q2, 07-C1 |
| 5 | The broker works with the request statuses | no broker cabinet (`frontend/app/me/page.tsx:17-28`, `lib/types.ts:9`) | no role `broker` (`users/models.py:25-28`), no status model | **missing** | — | 01-S7, 02-S6, 08-Q8 |

**The scenario passes up to step 2** (calculation and showing the result). The main business scenario of the brief does not start at step 3.
What is needed for it to pass in full: a request model and API with a snapshot of the calculation and consent, a form after `CalcBreakdown` (02-Q1, 09-Q1); the role broker and rights for requests (01-S7, 02-S6); the setting of the broker's chat_id in the admin and sending through Telegram with `on_commit` (07-Q2, 07-C1); the broker's cabinet or admin with statuses (08-Q8). For correct figures in the request: 02-Q2, 02-Q3/09-Q4, 09-Q6.

---

## 3. UA ad: submission → moderation → publication → search → phone → correspondence → deal → promotion

| # | Step | Frontend | Backend | State | Where it breaks and why | ID |
|---|---|---|---|---|---|---|
| 1 | Submission with photos | `frontend/app/local/new/page.tsx`, `frontend/components/local/LocalListingForm.tsx:137-181` (create, then photo upload) | `POST /api/v1/local/listings/` `local_listings/views.py:124-138` (at once `pending`), photos `views.py:266-310` | partial | It is created. The errors of `description` (hard anti-spam), `contact_phone` and `detail` (limit, 429) are not shown, the form silently does not save. If the photos did not upload, the error is covered by the success screen. Photos without a format check and without removal of EXIF (stored XSS, GPS) | 10-Q4, 10-Q5, 05-S1, 05-S2 |
| 2 | Moderation | admin `local_listings/admin.py:45-80,144-196` | `approve_listing` / `reject_listing` `local_listings/services.py:19-38` | partial | It works for any staff. No one notifies the moderators about a new `pending`. A status change in the admin form bypasses the service (there is no `moderated_by`, no notification) | 05-Q9, 05-Q14 |
| 3 | Publication and notification to the owner | `frontend/app/me/local-listings/page.tsx` (statuses) | `services.py:41-78` (email + in-app + Telegram), the catalog shows only `active` | partial | It works. The lifetime is counted from the creation, not from the approval: `expires_at` is set in `LocalListing.save()` at creation (`local_listings/models.py:189-193`), `approve_listing` does not move it, so the time in the moderation queue eats the term. The owner will not open their own `pending`/`rejected` ad by `/local/<id>` (anonymous SSR → 404) | **20-G2**, 10-Q8 |
| 4 | Search and filters in `/ua` | `frontend/app/ua/page.tsx:35-74`, `LocalListingFilters.tsx:14-67`, `SaveSearchButton.tsx` | `local_listings/filters.py:9-96` | partial | It works. Prices are compared without regard to the currency. `price_min=abc` gives 500. Saved searches lose the ads approved after the task was launched, and fall on a broken filter | 05-Q3, 05-Q4, 05-Q1, 05-Q2 |
| 5 | Showing the phone | `frontend/app/local/[id]/LocalListingDetail.tsx:52-67` | `GET .../contact/` `local_listings/views.py:364-378` (auth, throttle 20/hour, only `active`) | partial | It works for a signed-in user. But after any edit of the ad the phone is erased: the edit form loads the public detail with `contact_phone=None` (`local_listings/serializers.py:133-134`), and PATCH sends `''` (`LocalListingForm.tsx:90,147`). After that `/contact/` returns `null`. There is no view log | 10-Q1, 05-S6 |
| 6 | Correspondence | `frontend/components/messaging/WriteSellerButton.tsx:28-40` → `/me/messages?conv=` (`frontend/app/me/messages/page.tsx:71-77`) | `POST /api/v1/messages/start/` `messaging/views.py:33`, replies `messaging/views.py:100-122` | partial | It works. The «owner» on the frontend is determined by a name match (`LocalListingDetail.tsx:38`), so the button can be hidden for a namesake. With `ANTISPAM_MODE=hard` starting a dialog gives 500. The interlocutor's email is visible. On mobile the layout breaks | 10-Q2, 06-Q1, 06-S5, 08-Q5 |
| 7 | Deal | «Продано» (Sold) → choice of the buyer `frontend/app/me/local-listings/page.tsx:72-84`; confirmation in `frontend/app/me/deals/page.tsx` | `listing-buyers` `deals/views.py:91-107`, `propose_deal` / `confirm_deal` `deals/services.py:21-90` (`confirm` sets `sold`) | partial | It passes. The buyer is chosen only from those who wrote (this is intended). A race of two confirmations. A deal can be proposed for a sold or hidden ad. After a cancellation, one cannot propose again to the same buyer. The buyers' emails are given to the seller | 06-Q2, 06-Q3, 06-Q4, 06-S5, 13-S1 |
| 8 | Promotion with payment | `frontend/components/local/PromoteModal.tsx:43-56` → redirect to `checkout_url` | `POST .../promote/` `local_listings/views.py:402-452` → `LiqPayClient.create_checkout` without `server_url`/`result_url` (`payments/liqpay_client.py:54-89`); the effect — `payments/views.py:20-50` in the callback | **breaks** (in production) | The checkout is built, the price is server-side. But `server_url` is not passed: the callback will come only if the URL is set in the LiqPay cabinet, and the user does not return to the site. There is no HTTPS, and with `DEBUG=false` Django redirects to https, so an external POST callback will not arrive. With an empty `LIQPAY_PRIVATE_KEY` the callback can be forged. The status `sandbox` is counted as a payment and in the production mode. A promotion can be bought for an invisible ad. The SANDBOX banner is hardcoded | 06-C3, 12-S2, 06-S1, 06-S4, 05-Q5, 10-C1, 06-C2 |

**The scenario passes up to step 7** (the deal is confirmed, the ad becomes `sold`) with reservations on steps 1, 5 and 6. Step 8 works in dev (sandbox, callback manually or from tests). In production the effect of the payment will not apply without a manual setup of the callback in the LiqPay cabinet and without HTTPS.
What is needed for it to pass in full: safe photo upload (05-S1, 05-S2); visible form errors (10-Q4, 10-Q5); not erasing the phone on editing (10-Q1) and not sending for re-moderation on insignificant edits (10-Q3); notification of the moderators (05-Q9); the lifetime from publication (20-G2); `is_owner` from the API (10-Q2); a fix for the 500 under hard anti-spam (06-Q1); a lock on deal confirmation (06-Q2, 06-Q3); `server_url`/`result_url` from `SITE_URL` (06-C3), HTTPS (12-S2), refusal of the callback with an empty key (06-S1, 06-S4), promotion only for `active` (05-Q5).

---

## 4. Dealer: request → verification → B2B board

| # | Step | Frontend | Backend | State | Where it breaks and why | ID |
|---|---|---|---|---|---|---|
| 1 | Dealer request with consent | `frontend/app/dealers/apply/page.tsx:46-69`; entry from the header `frontend/components/layout/Header.tsx:51` | `POST /api/v1/dealers/apply/` `users/views.py:124-138` → `apply_for_dealer` `users/services.py:20-37` | partial | It is created. Server errors (409 «already has a request», field errors) are not shown: the page reads `err.detail`, while the client puts the response into `err.data` (`page.tsx:64`, `api/client.ts:43`). The current status of the request is not checked; a verified dealer sees the form again | 09-Q8, 09-Q9 |
| 2 | Notification of the admin or broker about a new request | — | `apply_for_dealer` only creates a record (`users/services.py:28-37`), neither email, nor Telegram, nor in-app | **missing** | The manager learns about the request only by opening the admin. On the success screen the user is promised «Менеджер розгляне її» (`page.tsx:35`) | **20-G1** |
| 3 | Verification in the admin | admin `users/admin.py:65-99` (action «Одобрить») | `approve_application` `users/services.py:40-63` → `is_verified_dealer=True`, `role='dealer'` | partial | It works through the action. If one sets `status=approved` in the form, the service is bypassed and the flag is not set. There is no `transaction.atomic`. There is no revocation of verification | 01-Q2, 04-Q6, 01-Q10, 04-S7 |
| 4 | Letter to the dealer about the decision | — | `send_mail(..., fail_silently=True)` with a hardcoded sender `users/services.py:67-74` | partial | Without a configured SMTP the letter silently goes to the console. There is no Telegram notification (TODO) | 01-C3, 01-C7, 01-C5 |
| 5 | Access to `/b2b` | link in the header by `is_verified_dealer \|\| is_staff` (`Header.tsx:48`); the page checks `user.role === 'admin'` (`frontend/app/b2b/page.tsx:17`) | `GET /api/v1/b2b/board/` `listings/views.py:97-107`, `IsVerifiedDealerOrAdmin` `listings/permissions.py:4-19` | works | It works for a verified dealer. For staff without the role admin the page shows «Доступ обмежено» (Access restricted) | 09-S2, 04-S6 |
| 6 | Board content | `b2b/page.tsx:23` (only the 1st page, without `catch`) | wholesale listings appear only by a manual change of `channel` in `ListingAdmin` (`listings/admin.py`), the import always creates retail (`integrations/importer.py:62-70`) | partial | By default the board is empty. The errors 403 and 500 look like «there are no lots». There is no pagination and no filters. An expired urgent buyout stays at the top | 04-C3, 09-Q10, 04-Q3 |
| 7 | Open a wholesale lot | the card leads to `/listings/<id>` (`frontend/components/listings/ListingCard.tsx:26`), SSR requests anonymously (`frontend/app/listings/[id]/page.tsx:14`) | `ListingDetailView` `listings/views.py:76-77` gives an anonymous user only retail | **breaks** | Any wholesale lot opens as 404 | 09-Q2 |

**The scenario passes up to step 6** (the dealer gets to the board). At step 7 it breaks: a lot cannot be opened from the board.
What is needed for it to pass in full: show the request errors and its status (09-Q8, 09-Q9); notification of the manager about a new request (20-G1); approval only through the service (01-Q2, 04-Q6); a configured mail or Telegram for the decision (01-C3, 01-C7); a check of `is_staff` on `/b2b` (09-S2); a way to set wholesale lots (04-C3) and pagination of the board (09-Q10); a card of the wholesale lot available to the dealer: client-side or authorized SSR (09-Q2, linked to 01-S1).

---

## 5. Container: creation → status changes → notifications to the client

| # | Step | Frontend | Backend | State | Where it breaks and why | ID |
|---|---|---|---|---|---|---|
| 1 | Creation of a container | — (admin only) | `ShipmentAdmin` `shipments/admin.py:14-33` | works | It is created in the admin. The initial `TrackingEvent` is not written at creation (`save_model` fires only on `change`, `admin.py:29`). There is no broker role, any staff works | 01-S7 |
| 2 | Linking of the client (watchers) | `frontend/app/me/shipments/page.tsx:46-50` («Зверніться до менеджера» — Contact the manager) | `filter_horizontal = ('vehicles', 'watchers')` `shipments/admin.py:19` | partial | Only manually. There is no link to the client's request, deal or calculation. The client does not get a notification that they were added to the container | **20-G3** |
| 3 | Status change | — | `ShipmentAdmin.save_model` `shipments/admin.py:26-33` creates `TrackingEvent` | partial | The status changes, the event is written. `VALID_TRANSITIONS` are not checked: `advance_status()` (`shipments/models.py:65-75`) is not called anywhere. An event from the inline plus the automatic event gives a duplicate | 04-Q2 |
| 4 | Notification to the client (in-app, Telegram, email) | — | none. `Notification.Type` has no type for a container (`notifications/models.py:6-15`); there are no mentions of `Shipment` in `notifications/`, `telegram_bot/`, `integrations/` | **missing** | The client learns about the status only if they open the cabinet themselves | 04-Q2 |
| 5 | The client looks at the status | `frontend/app/me/shipments/page.tsx:32-35` → `meApi.shipments` | `GET /api/v1/auth/me/shipments/` `users/views.py:76-85` (watchers) | partial | A list with a progress bar exists. There is no history of events, photos or ETA (the details API `shipments/views.py:51` is not used by the frontend). There is no `catch`, an error looks like an empty list. The port is shown as a raw code. Tracking photos are public via `/media/` | 04-Q9, 09-Q18, 08-Q6, 04-S4 |

**The scenario passes up to step 3** (the status changes in the admin). Step 4 is absent.
What is needed for it to pass in full: a status change service with a check of transitions, which the admin calls (04-Q2); the notification type «container» and a mailing to the watchers in-app and via Telegram through `send_notification` (04-Q2); linking the client to the container from a request or deal with a notification (20-G3, depends on 02-Q1); a details page with the history (04-Q9); the role broker (01-S7); private tracking photos (04-S4).

---

## 6. Bot: commands, notifications, publication to the channel

| # | Step | Frontend | Backend | State | Where it breaks and why | ID |
|---|---|---|---|---|---|---|
| 1 | Linking of the account | `frontend/app/me/telegram/page.tsx:31-56` | `GET /api/v1/telegram/link-token/` `telegram_bot/views.py:21-44`; `/start link_<uuid>` `telegram_bot/handlers.py:105-134` | partial | It works. If the `telegram_id` is already linked to another account, `IntegrityError` gives 500 and repeats of the update. Old tokens are not invalidated. The bot name on the page is hardcoded. Without `TELEGRAM_BOT_USERNAME` the API returns `link: null`, and the page silently shows nothing (`page.tsx:35-36`) | 07-Q1, 07-S6, 08-C4, **20-G5** |
| 2 | Commands `/start`, `/help`, `/latest` | — | `telegram_bot/handlers.py:14-100` | partial | They work, are covered by tests. `make` and `model` without `html.escape`: with `<` or `&` `/latest` falls (in the webhook this is 500 and repeats) | 07-S3, 07-Q6 |
| 3 | Notifications to users | — | `integrations/tasks.py:47-104` (`send_notification`), calls from deals, messaging, local_listings, saved_searches | partial | They arrive through the Celery worker. Errors are swallowed. If the user has blocked the bot, the task fails and the link is not reset. Autoretry does not catch network errors. `.delay` inside a transaction | 07-Q13, 03-Q5, 06-Q5, 06-Q7 |
| 4 | Request to the broker in Telegram | — | none | **missing** | There is no request model, role or broker chat_id | 07-Q2, 07-C1 |
| 5 | Publication of an imported lot to the channel | — | signal `telegram_bot/signals.py:5-13` → `post_listing_to_channel` `telegram_bot/tasks.py:19-117` | partial | It is published on creation of a `Listing`. Any signed-in user via `POST /api/v1/listings/create/` publishes to the channel without moderation. Wholesale without a B2B channel goes to the public channel. There is no `on_commit`, no `message_id` (the post cannot be deleted or updated when sold) | 07-S1, 04-S1, 07-S2, 07-Q5, 07-Q4 |
| 6 | Publication of a C2C ad to the channel | — | none (the signal is only on `listings.Listing`) | **missing** | — | 07-Q3, 05-Q11 |
| 7 | Production mode (webhook) | — | `TelegramWebhookView` `telegram_bot/views.py:63-114`, `set_webhook`; the service `bot` in `docker-compose.yml` → `docker/bot_entrypoint.sh:8` → `run_bot` | **breaks** | Compose always starts the bot in polling, and `run_bot` on each start calls `delete_webhook(drop_pending_updates=True)` (`run_bot.py:45`). There is no mode switch. A webhook set by `set_webhook` is removed by any restart of the `bot` container (`restart: unless-stopped`). Telegram's webhook needs HTTPS, and there is none. `set_webhook` allows installation without a secret | **20-G4**, 12-S2, 07-C4, 07-Q9 |

**The scenario passes up to step 3** (linking, commands, notifications to users work in polling mode). Steps 4 and 6 are absent, step 7 breaks.
What is needed for it to pass in full: requests to the broker (07-Q2, 07-C1, depends on 02-Q1); publication of C2C after moderation (07-Q3) and auto-posting only after approval (07-S1, 04-S1); `message_id` and updating of posts (07-Q4); `html.escape` and a webhook answering 200 (07-S3, 07-Q6, 07-Q1); choosing polling or webhook mode with one `.env` variable and disabling the `bot` service in webhook mode (20-G4); HTTPS (12-S2); handling of a blocked bot (07-Q13); a clear message for `link: null` (20-G5).

---

## Summary

| Scenario | Passes up to step | First break |
|---|---|---|
| 1. Account | 1 of 5 | step 2: no email confirmation (01-S4); reset and deletion are also missing |
| 2. Calculator → broker | 2 of 5 | step 3: no request (02-Q1, 09-Q1) |
| 3. C2C full cycle | 7 of 8 | step 8: the payment callback will not arrive in production (06-C3, 12-S2) |
| 4. Dealer → B2B | 6 of 7 | step 7: the wholesale lot gives 404 (09-Q2) |
| 5. Container | 3 of 5 | step 4: no notifications to the client (04-Q2) |
| 6. Bot | 3 of 7 | step 4: no requests to the broker (07-Q2); step 7: the webhook is removed by the polling service (20-G4) |

### New findings

| ID | Level | Problem | File:line | How to fix |
|---|---|---|---|---|
| 20-G1 | important | No one is notified about a new dealer request (neither the admin, nor the broker): neither email, nor Telegram, nor in-app. Meanwhile the user is promised consideration | `users/services.py:20-37`; `frontend/app/dealers/apply/page.tsx:35` | After creating the request, notify the manager (the same channel as for requests to the broker, 07-C1) through `on_commit` |
| 20-G2 | desirable | The lifetime of a C2C ad is counted from creation (`pending`), not from publication. The time in the moderation queue eats the term; a long-moderated ad is removed by `expire_listings` right after approval | `local_listings/models.py:189-193`; `local_listings/services.py:19-27`; `local_listings/tasks.py:54-58` | Set `expires_at` in `approve_listing` (and when returning to `active` after re-moderation) |
| 20-G3 | important | Linking the client to a container is only manual (watchers in the admin). There is no link to the client's request, deal or calculation, no notification «your car was added to the container» | `shipments/admin.py:19`; `shipments/models.py:47-50`; `frontend/app/me/shipments/page.tsx:49` | Link watchers from a request or deal (after 02-Q1), a notification when added |
| 20-G4 | important | The production mode of the bot is contradictory: the `bot` service in compose always starts polling, and `run_bot` on each start removes the webhook with `drop_pending_updates=True`. A webhook set by `set_webhook` disappears on a container restart, updates are lost. There is no mode switch | `docker-compose.yml` (service `bot`); `docker/bot_entrypoint.sh:8`; `telegram_bot/management/commands/run_bot.py:45` | `TELEGRAM_MODE=polling\|webhook` in `.env`: in webhook mode the `bot` service does not start polling, and the entrypoint calls `set_webhook` from `SITE_URL` |
| 20-G5 | desirable | Without `TELEGRAM_BOT_USERNAME` the link token returns `link: null`, and `/me/telegram` silently shows nothing: there is no honest status «bot is not configured» | `telegram_bot/views.py:35-42`; `frontend/app/me/telegram/page.tsx:35-36` | Return `configured: false` and show a clear message |

No discrepancies with reports 01–13 were found when checking the code. The facts on which the breaks rest (10-Q1, 06-C3, 09-Q2, 09-Q8, 04-Q2, 02-Q1) are confirmed by reading the code.
