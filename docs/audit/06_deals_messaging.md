# Audit: 06 — Deals and messaging (deals, messaging, notifications, payments)

Branch `finish-site` @ `d4cbfab`, 2026-09-25. The code was not changed.

## Composition

### Files (lines)
| Application | File | Lines |
|---|---|---|
| deals | models.py 88, services.py 163, views.py 107, serializers.py 53, urls.py 19, admin.py 29, apps.py 7, tests.py 321 | 787 |
| messaging | models.py 75, services.py 177, views.py 129, serializers.py 117, urls.py 15, admin.py 32, apps.py 7, tests.py 213 | 765 |
| notifications | models.py 33, services.py 16, views.py 38, serializers.py 10, urls.py 9, admin.py 16, apps.py 7 (no tests.py) | 129 |
| payments | models.py 79, liqpay_client.py 119, views.py 182, serializers.py 48, urls.py 8, admin.py 12, apps.py 7, tests.py 66 | 521 |

Migrations:
- `deals/migrations/0001_initial.py` — Deal + Review, UniqueConstraint (listing, buyer).
- `messaging/migrations/0001_initial.py` — Conversation (+ M2M participants) and Message.
- `notifications/migrations/0001_initial.py` — Notification.
- `notifications/migrations/0002_notification_deal_types.py` — added types deal_* / review_received to the choices.
- `payments/migrations/0001_initial.py` — Payment.
- `payments/migrations/0002_local_listing_promote.py` — FK local_listing, tariff, purpose local_listing_promote.

### Models
- `Deal` (deals/models.py:6) — listing→LocalListing, seller, buyer, status proposed/confirmed/cancelled, confirmed_at.
- `Review` (deals/models.py:56) — OneToOne to Deal, author, target, rating 1–5, text.
- `Conversation` (messaging/models.py:6) — initiator, local_listing | imported_listing, participants M2M, last_message_at.
- `Message` (messaging/models.py:56) — conversation, sender, text, read_at. No attachments.
- `Notification` (notifications/models.py:5) — user, type (9 types), title, text, link, is_read.
- `Payment` (payments/models.py:5) — user, listing, local_listing, tariff, order_id, amount/currency, purpose, status, liqpay_*.

### Endpoints (core/urls.py:22-29)
| Method | Path | View |
|---|---|---|
| GET/POST | `/api/v1/deals/` | DealListCreateView (deals/views.py:18) |
| POST | `/api/v1/deals/<pk>/confirm/` | DealConfirmView (deals/views.py:40) |
| POST | `/api/v1/deals/<pk>/cancel/` | DealCancelView (deals/views.py:52) |
| POST | `/api/v1/deals/<pk>/review/` | DealReviewView (deals/views.py:64) |
| GET | `/api/v1/deals/seller-rating/<user_id>/` | SellerRatingView, AllowAny (deals/views.py:83) |
| GET | `/api/v1/deals/listing-buyers/<listing_id>/` | ListingBuyersView (deals/views.py:91) |
| POST | `/api/v1/messages/start/` | StartConversationView, throttle `messages` (messaging/views.py:33) |
| GET | `/api/v1/messages/conversations/` | ConversationListView (messaging/views.py:57) |
| GET/POST | `/api/v1/messages/conversations/<pk>/` | ConversationDetailView (messaging/views.py:78) |
| GET | `/api/v1/messages/unread-count/` | UnreadCountView (messaging/views.py:125) |
| GET | `/api/v1/notifications/` | NotificationListView (notifications/views.py:11) |
| POST | `/api/v1/notifications/mark-read/` | MarkReadView (notifications/views.py:19) |
| GET | `/api/v1/notifications/unread-count/` | UnreadCountView (notifications/views.py:34) |
| POST | `/api/v1/payments/liqpay/checkout/` | LiqPayCheckoutView (payments/views.py:66) |
| POST | `/api/v1/payments/liqpay/callback/` | LiqPayCallbackView, no auth, csrf_exempt (payments/views.py:133) |

Related (not audited, but connected): `POST /api/v1/local/listings/<pk>/promote/` — LocalListingPromoteView (local_listings/views.py:402-455) creates a Payment at the server-side tariff price.
Frontend pages: `frontend/app/me/deals/page.tsx`, `frontend/app/me/messages/page.tsx`, `frontend/app/me/notifications/page.tsx`, `frontend/components/local/PromoteModal.tsx`, `frontend/api/deals.ts`.

## Functions

| Function | State | File:lines | Comment |
|---|---|---|---|
| Seller proposes a deal | partial | deals/services.py:22-61 | No check of the listing status (can be proposed for sold/hidden); after a cancellation the same buyer cannot be offered again (services.py:44 + UniqueConstraint models.py:41) |
| Buyer confirms a deal | partial | deals/services.py:64-90 | No `select_for_update` and no check «the listing already has a confirmed deal» — two buyers can confirm parallel deals; other proposed deals are not cancelled |
| Deal cancellation | partial | deals/services.py:93-113 | Cancelling an already cancelled deal is allowed and sends the notification again |
| Status transitions | partial | deals/services.py | proposed→confirmed (buyer), proposed→cancelled (both sides); confirmed is final. The model has no state machine; the admin can change status arbitrarily (deals/admin.py:14) |
| Review after a deal | done | deals/services.py:116-141 | Only the buyer, once, after confirmed. The seller cannot leave a review about the buyer (by design) |
| Seller rating / badge | done | deals/services.py:144-163 | Threshold from .env `SELLER_BADGE_THRESHOLD` (core/settings.py:316) |
| List of buyers for the seller | done | deals/views.py:91-107 | Returns buyers' emails (see 06-S5) |
| Starting a conversation | done | messaging/services.py:21-70 | local: buyer↔author; imported: buyer↔first is_staff |
| Sending a reply | done | messaging/views.py:100-122 | Participant check exists; no separate spam limit (06-S6) |
| Access only for participants | done | messaging/views.py:25-30, 89-90 | 403 for outsiders; is_staff sees all imported conversations |
| Anti-spam for contacts in messages | partial | messaging/services.py:107-122 | soft/hard/off from .env; in hard mode, at conversation start — 500 (06-Q1) |
| Read / unread counter | done | messaging/services.py:85-104 | mark_as_read is called in GET (side effect) |
| Attachments in messages (photos/files) | missing | messaging/models.py:56-75 | Text only |
| Blocking/reporting the interlocutor in chat | missing | — | Reports exist in `reports/` (not checked whether they cover messages) |
| In-app notifications | done | notifications/* | List (last 50), mark as read, counter |
| Telegram notifications | done | deals/services.py:15-19, messaging/services.py:173-177 | Via Celery `integrations.tasks.send_notification` (integrations/tasks.py:53); without a token — no-op with a log |
| Email notifications about messages/deals | missing | — | Email is sent only in local_listings (moderation), not in this package |
| User notification settings (opt-out by channel) | missing | — | |
| Notification templates | hard-coded | deals/services.py:53-140, messaging/services.py:149-153 | Strings in the code, not in admin |
| Common LiqPay checkout | broken (unsafe) | payments/views.py:66-115 | Amount, purpose, listing_id, result_url, server_url — from the client (issue #24); not used by the frontend |
| LiqPay checkout for promotion | done | local_listings/views.py:402-455 | Price from PromotionTariff (admin); but there is no server_url/result_url (06-C3) |
| LiqPay callback | partial | payments/views.py:137-182 | Signature is checked; amount/currency are not reconciled; an empty key = forgery (06-S1) |
| Callback idempotency | partial | payments/views.py:166-169 | Only completed→completed; no row lock; failed→completed applies the tariff again |
| Sandbox mode | partial | core/settings.py:303, liqpay_client.py:75, 111 | Sandbox is on by default; status `sandbox` counts as a payment also in live mode (06-S4) |
| Refund (reversed) | stub | payments/views.py:171-180 | Status changes, the effect (promotion/unlock) is not rolled back |
| User payment history | missing | — | No endpoint; only the admin sees payments (payments/admin.py) |
| Promotion prices | done | local_listings/models.py:38-56 | PromotionTariff model in admin. There are no prices for listing_unlock/listing_vip anywhere |

## Check against BRIEF.md

**Matches**
- Section 1, C2C: «deals, correspondence, paid promotion» are implemented at the API and page level `/me/deals`, `/me/messages`.
- Section 2: promotion prices — in admin (`PromotionTariff`); LiqPay keys, sandbox mode, anti-spam, message limit, badge threshold — in `.env` (core/settings.py:237, 301-316).
- Section 3: correspondence is closed to outsiders (403, tests `messaging/tests.py` stranger_*); notifications are filtered by `user=request.user` (notifications/views.py:15, 29).
- Section 1 item 3: Telegram notifications to users about messages and deals go through Celery.

**Contradicts**
- Section 2 «external APIs through adapters with real + demo implementation, honest status «не настроено» [not configured]»: LiqPay has no interface/adapter and no demo implementation; with empty keys checkout still returns a link to LiqPay with an empty `public_key` (liqpay_client.py:67-89), and the callback accepts a signature made with an empty key (06-S1). There is no integration status in admin.
- Section 2 «All prices in admin»: for `listing_unlock`/`listing_vip` there is no price at all; the amount comes from the client (payments/serializers.py:18-26, issue #24).
- Section 3 «only the owner sees email and phone»: the counterparty's email is returned in deals, correspondence, the buyers list and in the notification text (06-S5).
- Section 3 «Roles buyer/dealer/broker/admin»: there is no broker role (users/models.py:25-28); dialogues on imported lots go to «the first is_staff» (messaging/services.py:17-18, 63), and all is_staff see them (messaging/views.py:62-65).

**Missing**
- Section 3 «account deletion / data export»: Deal, Review, Message, Conversation — `on_delete=CASCADE` to the user (deals/models.py:20,26; messaging/models.py:16,64) — deleting one side's account wipes the deal and message history of the other side. There is no export of deals/messages/payments.
- Section 3 «401/403 test for each endpoint with personal data»: there are no 403 tests for someone else's confirm/cancel/review via API, for `listing-buyers` by an outsider, for payments; there is no `notifications/tests.py` (the tests are in `tests/test_favorites_notifications_saved_searches.py`).
- Section 5 «Playwright tests»: there is not one for deals, correspondence, notifications, payment (frontend/e2e/*.spec.ts does not contain these scenarios).
- Section 2 `docs/LAUNCH_CHECKLIST.md` — the file is missing (docs/ does not contain it); the variables LIQPAY_*, THROTTLE_MESSAGES_RATE, ANTISPAM_MODE, SELLER_BADGE_THRESHOLD are not collected anywhere.
- An email channel for notifications about new messages/deals.

## Security and personal data

| ID | Level | Problem | File:line | How to fix |
|---|---|---|---|---|
| 06-S1 | critical | With an empty `LIQPAY_PRIVATE_KEY` (default `''`) the signature = `sha1(data)` — anyone can forge the callback and move any payment to completed (free promotion/unlock) | payments/liqpay_client.py:44-46, 98-103; core/settings.py:302 | If the key is not set — the callback answers 503 «не настроено» [not configured], checkout is unavailable |
| 06-S2 | critical | Common checkout: amount from the client, `purpose=listing_unlock` + someone else's `listing_id` without an ownership check; after paying 0.01, `unlock_listing` changes the status of any `Listing` to in_stock (issue #24) | payments/serializers.py:24-26, 41-48; payments/views.py:74-97; payments/models.py:76-79 | Server-side price (model in admin) by purpose, rights check on the listing; until then — disable the endpoint (the frontend does not use it) |
| 06-S3 | important | The callback does not reconcile `amount`/`currency`/`action` from the LiqPay data with the Payment | payments/views.py:154-179 | Compare decoded amount/currency with the payment; on a mismatch — status failed + log |
| 06-S4 | important | LiqPay status `sandbox` counts as a payment also when `LIQPAY_SANDBOX=false` | payments/liqpay_client.py:111 | Accept `sandbox` only when sandbox mode is on |
| 06-S5 | important | The counterparty's email is exposed: DealUserSerializer, ParticipantSerializer, the buyers list, the notification text (also goes to Telegram); the frontend shows it | deals/serializers.py:13-17; messaging/serializers.py:9-12; deals/views.py:101-104; deals/services.py:57; frontend/app/me/deals/page.tsx:102 | Return only id + display name; email — only to the owner/admin |
| 06-S6 | important | Spam limit only at conversation start; replies in an existing conversation are limited only by the general `user` 300/hour | messaging/views.py:35-36, 100; core/settings.py:215, 237 | Attach ScopedRateThrottle `messages` (or a separate scope) to the POST of the detail |
| 06-S7 | important | `result_url` and `server_url` are set by the client — an open redirect through LiqPay and redirecting the callback to another server | payments/serializers.py:33-34; payments/views.py:80-81 | Build both URLs on the server from `SITE_URL`/a separate env |
| 06-S8 | important | Race/idempotency of the callback: no `select_for_update`; the transition completed→failed→completed applies the tariff again; reversed does not roll back the effect | payments/views.py:158-179 | Transaction + row lock, apply the effect once (flag applied_at) |
| 06-S9 | important | All is_staff see and receive notifications about all dialogues on imported lots, including the text of correspondence; there is no broker role | messaging/views.py:62-65; messaging/services.py:157-161; users/models.py:25-28 | Introduce a broker role and limit access to it/admin |
| 06-S10 | desirable | Signature comparison with `!=`, not constant-time | payments/liqpay_client.py:99 | `hmac.compare_digest` |
| 06-S11 | desirable | Deleting a user cascades to delete the deals/messages/reviews of the other side; there is no data export | deals/models.py:20,26,64; messaging/models.py:16,64 | SET_NULL/anonymisation + export in the cabinet |
| 06-S12 | desirable | `SellerRatingView` is AllowAny for any user_id — enumeration of users (only counters leak) | deals/views.py:83-88 | Return the rating only for sellers with public listings |
| 06-S13 | desirable | The callback response reveals order_id and the signature error text to the external caller | payments/views.py:149, 162 | A short neutral answer, details — to the log |

## Readiness for configuration

| ID | What is hard-coded / stub | File:line | Where to move it |
|---|---|---|---|
| 06-C1 | No price for `listing_unlock` / `listing_vip` — amount from the client | payments/serializers.py:18-26 | Tariff model in admin (analogue of PromotionTariff) |
| 06-C2 | LiqPay without an adapter/demo implementation and without a «not configured» status; empty keys do not block checkout | payments/liqpay_client.py:33-40; local_listings/views.py:435 | PaymentProvider interface (real/demo), switch in .env, status in admin |
| 06-C3 | Promotion checkout does not pass `server_url`/`result_url` — the callback will not arrive if the LiqPay cabinet is not configured; the user does not return to the site | local_listings/views.py:436-441 | Build from `SITE_URL` (core/settings.py:414) / a new env `LIQPAY_SERVER_URL` |
| 06-C4 | LiqPay URLs are hard-coded | payments/liqpay_client.py:19-20 | Acceptable (API constants); if needed — .env |
| 06-C5 | Notification texts (deals, messages) hard-coded in the code | deals/services.py:53-140; messaging/services.py:149-153 | A notification template model in admin (or at least i18n) |
| 06-C6 | Anti-spam warning text | messaging/views.py:118-121 | Acceptable; if needed — settings in admin |
| 06-C7 | Limit of 50 notifications in the list | notifications/views.py:15 | DRF pagination |
| 06-C8 | Recipient of imported dialogues — «the first is_staff by pk» | messaging/services.py:17-18 | Setting/broker role in admin |
| 06-C9 | Default currency of Payment `USD`, CURRENCIES list in the code | payments/models.py:48; payments/serializers.py:7 | Acceptable; the currency should come from the tariff |
| 06-C10 | Variables LIQPAY_*, THROTTLE_MESSAGES_RATE, ANTISPAM_MODE, SELLER_BADGE_THRESHOLD are not described in LAUNCH_CHECKLIST (the file is missing); .env.example has no THROTTLE_MESSAGES_RATE/ANTISPAM_MODE/SELLER_BADGE_THRESHOLD | core/settings.py:237, 301-316; .env.example:47-49 | docs/LAUNCH_CHECKLIST.md + .env.example |

## Code quality

| ID | Level | Problem | File:line |
|---|---|---|---|
| 06-Q1 | important | In `ANTISPAM_MODE=hard` `_add_message` raises PermissionError, while StartConversationView catches only ValueError → 500 | messaging/services.py:116-117; messaging/views.py:41-49 |
| 06-Q2 | important | confirm_deal without a lock and without a check of other confirmed deals for the listing; other proposed deals are not cancelled | deals/services.py:64-80 |
| 06-Q3 | important | propose_deal does not check the listing status (sold/hidden/expired) | deals/services.py:31-45 |
| 06-Q4 | important | A deal cannot be offered again to the buyer after a cancellation (the existence check includes cancelled + UniqueConstraint) | deals/services.py:44; deals/models.py:41-44 |
| 06-Q5 | important | Notification exceptions are swallowed by `except Exception: pass` without logging | deals/services.py:13-19; messaging/services.py:171-177 |
| 06-Q6 | important | N+1: `get_other_participant` does `.exclude().first()` bypassing the prefetch — a query for each conversation; the list loads all messages of all conversations (prefetch messages__sender) without pagination | messaging/serializers.py:63-77; messaging/views.py:69-72 |
| 06-Q7 | desirable | Celery `.delay()` inside `@transaction.atomic` — `transaction.on_commit` is needed | deals/services.py:17, 22; messaging/services.py:21, 175 |
| 06-Q8 | desirable | A non-numeric `listing_id` in POST /deals/ and `id` in mark-read → ValueError → 500 (listing_id is not in the serializer) | deals/views.py:31-32; notifications/views.py:27-29 |
| 06-Q9 | desirable | Race when creating a Conversation (filter→create), IntegrityError → 500 | messaging/services.py:39-46, 55-62 |
| 06-Q10 | desirable | Duplication of get_subject_title/get_subject_url in two serializers | messaging/serializers.py:44-61, 90-107 |
| 06-Q11 | desirable | mark_as_read in GET — a side effect; staff who open an imported dialogue mark it as read | messaging/views.py:97 |
| 06-Q12 | desirable | cancel_deal allows cancelling an already cancelled deal (repeated notification) | deals/services.py:98-102 |
| 06-Q13 | desirable | No composite index (user, is_read) on Notification; no pagination of messages in details | notifications/models.py:17-27; messaging/serializers.py:84 |
| 06-Q14 | desirable | `unlock_listing` in the model — business logic outside the service layer; `_apply_local_listing_promote` in views | payments/models.py:76-79; payments/views.py:20-50 |
| 06-Q15 | desirable | Mixed languages in verbose_name (Russian/Ukrainian) | payments/models.py:7-16 |
| 06-Q16 | desirable | Import inside the function `ReviewSerializer` | deals/views.py:79 |

## Tests

**Covered**
- `deals/tests.py` — 31 tests: services propose/confirm/cancel/review/rating + API happy path and 401 on the list.
- `messaging/tests.py` — 23 tests: creating/repeating a conversation, self-message, inactive listing, 401, 403 for outsiders on reading and sending, reading, counter.
- `payments/tests.py` — 8 tests: checkout validation.
- `tests/test_e2e.py:276-405` — 11 LiqPay tests: checkout, callback with a correct/incorrect signature, unlock, idempotency of a duplicate.
- `local_listings/tests.py:676-820` — 10 tests of promote + callback (renew/bump/top, duplicate).
- `tests/test_favorites_notifications_saved_searches.py:50-142` — 12 notification tests (service, API, 401, strangers do not see, mark-read, creation on moderation/message).

**Not covered**
- API 403 for outsiders on confirm/cancel/review; 403 on `listing-buyers` for outsiders; email leak in responses.
- Parallel confirmation of two deals; propose for a sold listing; repeated offer after a cancellation.
- Antispam hard/soft in messages (06-Q1); message throttle.
- Callback: empty key (06-S1), amount mismatch (06-S3), sandbox status in live mode (06-S4), failed→completed, reversed.
- Checkout of listing_unlock for someone else's listing (06-S2); mark-read of someone else's notification by id; an incorrect id → 400.
- Absence of the broker role, staff access to imported dialogues.
- There is not a single Playwright scenario for this package.

**Django tests needed**: all «not covered» items above, plus a check that the Telegram task is queued via on_commit (mock of `send_notification.delay`).

**Playwright scenarios needed**
- The buyer writes to the seller → the seller sees the dialogue and replies → unread counters; an attempt to open someone else's `/me/messages?conv=<id>` → access error.
- The seller marks «продано» [sold] → chooses the buyer → the buyer confirms → review → badge/rating; the buyer cancels → status «скасовано» [cancelled].
- Notifications: bell, mark as read, «прочитать все» [read all].
- Promotion: choice of tariff → redirect to LiqPay (sandbox, mock) → return → listing in TOP; payment error → status does not change.

## Summary (≤15 lines)

Readiness of the package ~60%: deals, correspondence and in-app/Telegram notifications work at the API and cabinet-page level, access to dialogues is closed by the 403 check. The main risk is payments.
Critical: 06-S1 — with an empty LIQPAY_PRIVATE_KEY (default) the callback signature can be forged, any payment can be moved to completed; 06-S2 (issue #24) — the common checkout accepts the amount, purpose and someone else's listing_id from the client, paying 0.01 changes the status of any Listing (the frontend does not use this endpoint — it can be disabled).
Important: the callback does not reconcile amount and currency (06-S3); status `sandbox` counts also in live mode (06-S4); the counterparty's email is visible in deals, chat and notifications (06-S5); replies in chat have no separate spam limit (06-S6); result_url and server_url are set by the client (06-S7); no row lock in the callback, reversed does not roll back the effect (06-S8); all is_staff see imported dialogues, there is no broker role (06-S9).
Functions: no attachments, email channel, notification settings and payment history; notification texts are hard-coded (06-C5); LiqPay has no adapter, demo mode and «not configured» status (06-C2); promote does not pass server_url (06-C3).
Errors: with ANTISPAM_MODE=hard the start of a dialogue fails with 500 (06-Q1); a race when confirming two deals (06-Q2); a deal can be offered for a sold listing (06-Q3); N+1 in the list of dialogues (06-Q6).
Tests: 95 Django tests for the package, 0 Playwright, no negative tests for payments and 403 for deals.
