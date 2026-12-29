# Audit: 07 Telegram bot (`telegram_bot/`)

Branch `finish-site` @ `d4cbfab`, date 2026-09-25. The code was not changed, tests of the package were not run. Everything below is based on reading the code.

## Composition

**Files (lines):**

| File | Lines | Purpose |
|---|---|---|
| `telegram_bot/__init__.py` | 0 | — |
| `telegram_bot/apps.py` | 10 | AppConfig, connects `signals` in `ready()` |
| `telegram_bot/models.py` | 29 | `TelegramLinkToken` |
| `telegram_bot/admin.py` | 11 | Admin of linking tokens |
| `telegram_bot/dispatcher.py` | 22 | One `Dispatcher` per process (`lru_cache`) |
| `telegram_bot/handlers.py` | 134 | Handlers: `/start`, `/start link_<uuid>`, `/help`, `/latest` |
| `telegram_bot/middleware.py` | 37 | `UserBindingMiddleware`: `telegram_id` → Django user |
| `telegram_bot/signals.py` | 13 | `post_save` on `listings.Listing` → auto-post to the channel |
| `telegram_bot/tasks.py` | 117 | Celery `post_listing_to_channel` |
| `telegram_bot/urls.py` | 9 | 3 routes |
| `telegram_bot/views.py` | 114 | link-token, unlink, webhook |
| `telegram_bot/management/commands/run_bot.py` | 52 | polling for dev |
| `telegram_bot/management/commands/set_webhook.py` | 45 | webhook setup (+ `--delete`) |
| `telegram_bot/management/commands/unset_webhook.py` | 45 | webhook removal |
| `telegram_bot/tests.py` | 515 | 41 tests |
| `telegram_bot/migrations/0001_initial.py` | 34 | creates `TelegramLinkToken` |

**Models:** `TelegramLinkToken` (`token` UUID4 unique, `user` FK → `AUTH_USER_MODEL` CASCADE, `expires_at`, `used`, `created_at`), see `telegram_bot/models.py:8-29`. The field `CustomUser.telegram_id` (BigInteger, unique, nullable) is in `users/models.py:37`.

**Endpoints** (prefix `api/v1/telegram/`, `core/urls.py:30`):

| Method and path | View | Access |
|---|---|---|
| `GET /api/v1/telegram/link-token/` | `TelegramLinkTokenView` (`views.py:21-44`) | `IsAuthenticated` |
| `DELETE /api/v1/telegram/link/` | `TelegramUnlinkView` (`views.py:47-60`) | `IsAuthenticated` |
| `POST /api/v1/telegram/webhook/` | `TelegramWebhookView` (`views.py:63-114`) | csrf_exempt, secret in a header |

**Management commands:** `run_bot`, `set_webhook <url> [--delete]`, `unset_webhook`.

**Frontend page (related):** `frontend/app/me/telegram/page.tsx` (link generation and unlinking).

**Bot commands:**

| Command | What it does | File |
|---|---|---|
| `/start` | Greeting and the list of commands `/help`, `/latest` | `handlers.py:26-33` |
| `/start link_<uuid>` | Links Telegram to the site account | `handlers.py:14-18`, `105-134` |
| `/start <other payload>` | Greeting with a hint about linking | `handlers.py:19-23` |
| `/help` | List of commands (HTML) | `handlers.py:38-46` |
| `/latest` | Up to 5 fresh retail listings with status `in_stock` or `in_transit` and a button «Переглянути» [View] | `handlers.py:51-100` |
| Any other text | Ignored, no reply (no handler; test `tests.py:148-150`) | (no handler) |

There are no `/stop`, `/unlink`, `/settings` commands and no command menu via `set_my_commands`.

## Functions

| Function | State | File:lines | Comment |
|---|---|---|---|
| Account linking via deep link | done | `views.py:29-44`, `handlers.py:105-134` | UUID4, valid 30 min, single use. No handling of an already taken `telegram_id` (07-Q1) and no lock during the check (07-S4) |
| Unlinking on the site | done | `views.py:54-60` | Does not invalidate issued unused tokens (07-S6). No tests |
| Unlinking from the bot or when the user blocks the bot | missing | — | No `/stop` and `/unlink`. `send_notification` does not handle `TelegramForbiddenError` (`integrations/tasks.py:95-99`) |
| Notifications to users | partial | `integrations/tasks.py:47-104` (outside the package) | Sent as text only, without handling delivery errors. Called from deals, messaging, local_listings, saved_searches. There are no settings «which notifications to receive» |
| Leads for the broker in Telegram | **missing** | — | The project has no lead model, no `broker` role (`users/models.py:25-28`: only buyer/dealer/admin) and no broker chat_id setting. Neither in `.env` nor in admin. The main business scenario of the brief is not covered (07-Q2) |
| Auto-post to the channel | partial | `signals.py:5-13`, `tasks.py:13-117` | Only `listings.Listing` on creation. No moderation and no admin decision (07-S1). C2C `LocalListing` is not published to the channel (07-Q3). No re-posting, editing or deletion (07-Q4) |
| B2B channel for express buyout | partial | `tasks.py:45-49` | If the B2B channel is not set, the post goes to the public channel (07-S2) |
| Webhook mode | done | `views.py:71-114`, `dispatcher.py:9-22` | Secret is mandatory, 503 without a secret, 403 for a wrong one. Handler errors lead to 500 and retries from Telegram (07-Q1, 07-Q6) |
| Polling for dev | done | `run_bot.py:17-52` | Before start it removes the webhook with `drop_pending_updates=True`: messages that arrived while the bot was down are lost (07-Q9) |
| Setting and removing the webhook | partial | `set_webhook.py:21-45`, `unset_webhook.py` | `set_webhook` allows installing without a secret, although the view then answers 503 (07-C4). `--delete` duplicates `unset_webhook` |
| Behaviour without a token | done | `run_bot.py:18-30`, `views.py:72-74`, `tasks.py:28-31`, `docker/bot_entrypoint.sh:2-5` | The site does not crash. The admin has no status «Telegram not configured» (07-C5) |
| `UserBindingMiddleware` | stub in meaning | `middleware.py:7-37`, `dispatcher.py:21` | `telegram_user` and `is_linked` are not used by any handler. An extra SQL query on each message |
| Message texts | hard-coded | `handlers.py:20-23,28-32,40-44,84,91,130-134`, `tasks.py:57,75` | Not editable in admin (07-C2) |
| Token admin | done | `admin.py:6-11` | Shows the whole token (07-S7) |

## Check against BRIEF.md

**Matches:**
- Sect. 1, item 3 and stage 5: notifications to users, publication to the channel, bot commands and webhook mode for production exist (with the caveats above).
- Sect. 2 «honest status»: without `TELEGRAM_BOT_TOKEN` the site works. `run_bot` prints a clear message (`run_bot.py:19-30`), the webhook answers 503 (`views.py:73-74`), tasks return `reason: 'no token'` (`tasks.py:29-31`).
- Sect. 3 «secrets only in .env»: token, username, channels and the webhook secret are read from env (`core/settings.py:399-411`). In tests the token is forcibly empty (`core/settings.py:406-407`, test `tests.py:500-515`).
- Sect. 5, item 3: the bot has Django tests with mocks of the Telegram API (`tests.py:95-133`).

**Contradicts:**
- Sect. 1, «Main business scenario»: a lead must instantly reach the broker in Telegram. There is no such function at all (07-Q2).
- Sect. 2, «texts for the broker are edited in Django Admin»: all bot texts are hard-coded (07-C2). The broker's chat_id has nowhere to be set (07-C1).
- Sect. 2, «external APIs through adapters, real + demo, switch with one variable»: Telegram is called directly via `aiogram.Bot` in three places (`tasks.py:72`, `views.py:109`, `integrations/tasks.py:88`). There is no interface and no demo implementation (07-C3).
- Sect. 2, «admin sees the integration status»: there is no status (07-C5).
- Sect. 1, item 2, C2C with moderation: auto-posting works not for C2C listings but for `listings.Listing`, and bypasses moderation (07-S1, 07-Q3).
- Sect. 3, «Roles … broker — provide for»: there is no broker role; the recipient of leads is not defined.

**Missing:**
- Leads for the broker: a model, the broker's chat_id (or group) in admin, a text template, a «take to work» button.
- Deletion or a «sold» mark on channel posts when a listing is withdrawn. Storage of `message_id`.
- Managing publication from admin: publish or not, repeat, delete.
- Handling the case when a user has blocked the bot (automatic unlinking).
- Add Telegram to `docs/LAUNCH_CHECKLIST.md`. The file is not in `docs/` yet, `ls docs` does not show it.

## Security and personal data

| ID | Level | Problem | File:line | How to fix |
|---|---|---|---|---|
| 07-S1 | critical | Any authenticated user can create a `Listing` (`listings/views.py:84-86`, `IsAuthenticated`; the serializer has fields `channel`, `status`, `is_express_buyout`). This immediately publishes a post to the official channel without moderation: the signal fires on any creation | `telegram_bot/signals.py:5-13` | Publish only after approval by an admin (a flag or an admin action, moderation status) and only from verified sellers |
| 07-S2 | important | Wholesale listings with express buyout, which only verified dealers see on the site (`listings/views.py:76-77,97-99`), go to the public channel when `TELEGRAM_B2B_CHANNEL_ID` is empty. This is a leak of B2B prices | `telegram_bot/tasks.py:45-49` | Without a B2B channel do not publish wholesale at all |
| 07-S3 | important | `make` and `model` are inserted into the message with `parse_mode='HTML'` without `html.escape`. Characters `<` and `&` in import or user data break the sending. In `/latest` the exception reaches the webhook and gives 500 and retries. Substitution of markup and links in the channel post is possible | `handlers.py:75,95-100`, `tasks.py:58-63` | `html.escape()` for all user fields |
| 07-S4 | desirable | The token check and the `used` marking are done without `select_for_update` and without a transaction. Two parallel `/start link_<uuid>` can both pass `is_valid()` | `handlers.py:112-125` | `transaction.atomic()` + `select_for_update()` or a conditional `update(used=True)` with `filter(used=False)` |
| 07-S5 | desirable | Whoever got the deep link (forwarded, screenshot) can link their own Telegram to someone else's account and will receive its notifications: texts of messages and deals. The user does not learn about it | `handlers.py:121-123` | After linking, send an email or show «linked @username» in the cabinet. Confirmation in the bot by a button |
| 07-S6 | desirable | When a new token is issued, the old ones are not invalidated. Unlinking also does not invalidate unused tokens: for 30 minutes after unlinking, the old link links the account again. GET creates a DB record on each call, there is no separate limit | `views.py:29-33`, `views.py:54-60` | On issue and unlinking mark the previous tokens `used=True`, make the endpoint POST, add a separate throttle |
| 07-S7 | desirable | The admin shows active tokens in full (`list_display`). They can be edited: `user`, `expires_at`, `used` are writable, the admin can issue a token for any user | `admin.py:8-10` | Mask the token, make all fields read-only, forbid adding |
| 07-S8 | desirable | The webhook secret is compared with `!=`, not in constant time | `views.py:87-88` | `hmac.compare_digest` |
| 07-S9 | desirable | The log writes `telegram_id` together with `user pk` (`integrations/tasks.py:103`, outside the package). The brief requires logging without personal data | `integrations/tasks.py:103` | Write only `user pk` |

Checked, no problems: the webhook without a secret is disabled (503), a wrong or missing `X-Telegram-Bot-Api-Secret-Token` header gives 403 (`views.py:76-90`, tests `tests.py:480-497`). The webhook path is fixed (`/api/v1/telegram/webhook/`), without a secret in the URL. Link-token and unlink are closed by `IsAuthenticated`. A UUID4 token has 122 bits of entropy. `CASCADE` deletes the tokens together with the account.

## Readiness for configuration

| ID | What is hard-coded / stub / TODO / placeholder / demo data | File:line | Where to move it |
|---|---|---|---|
| 07-C1 | No broker chat_id (or broker group) for leads. The setting is absent | — | A settings model in admin (`BrokerNotificationSettings`: chat_id, enabled) or `.env` `TELEGRAM_BROKER_CHAT_ID` overridable in admin |
| 07-C2 | All bot and channel post texts are hard-coded in Ukrainian: greeting, `/help`, linking replies, «ТЕРМІНОВИЙ ВИКУП» [URGENT BUYOUT], button labels | `handlers.py:20-23,28-32,40-44,84,91,130-134`, `tasks.py:57-63,75`, `views.py:43` | A message template model in admin (key → text) with defaults in a migration |
| 07-C3 | No Telegram adapter (interface, real and demo). `aiogram.Bot` is created directly in three places | `tasks.py:72`, `views.py:109`, `integrations/tasks.py:88` | A `TelegramProvider` adapter + `TELEGRAM_MODE=real|demo` in `.env` (demo writes to the log or to admin) |
| 07-C4 | `set_webhook` allows setting the webhook without a secret (`or None`). After that the view answers 503 to all updates | `set_webhook.py:27,41` | The command should fail with `CommandError` if `TELEGRAM_WEBHOOK_SECRET` is empty. Take the URL by default from `SITE_URL` |
| 07-C5 | No integration status «Telegram not configured» for the admin: token, channel, B2B channel, webhook | — | An integration status page in admin (common task of stage 3) |
| 07-C6 | The default `SITE_URL='https://autoforyou.ua'` is duplicated in three places. If `SITE_URL` is not set in production, links lead to a foreign or non-existent domain | `handlers.py:87`, `tasks.py:56`, `core/settings.py:414` | Only `.env`, no default in production (a `check` error when the value is empty and `DEBUG=False`) |
| 07-C7 | The 3-second pause between posts and the retry parameters are hard-coded | `tasks.py:10,16` | Celery `rate_limit` on the task, the value from settings |
| 07-C8 | Channels are set only in `.env`. The rules «what to publish» (retail, express, C2C) are built into the signal | `signals.py:9-11`, `core/settings.py:409-410` | Publication flags in the settings model in admin |

## Code quality

| ID | Level | Problem | File:line |
|---|---|---|---|
| 07-Q1 | important | If this `telegram_id` is already linked to another account, `user.save()` fails with `IntegrityError` (`users/models.py:37`, `unique=True`). The exception is not caught: the webhook returns 500, Telegram repeats the update, the user gets no reply | `handlers.py:121-123`, `views.py:99` |
| 07-Q2 | critical | There are no leads for the broker in Telegram (see «Functions»). The main business scenario of the brief | — |
| 07-Q3 | important | C2C listings (`local_listings.LocalListing`) are not published to the channel. The brief (sect. 1, item 3) says «publication of listings to the channel» | `signals.py:5` |
| 07-Q4 | important | `message_id` of the post is not stored. Therefore a post cannot be deleted or marked when a listing is sold or withdrawn, the price cannot be updated, duplicates cannot be prevented, and the post cannot be re-published. The signal works only on `created` | `signals.py:7-8`, `tasks.py:79-98` |
| 07-Q5 | important | `post_listing_to_channel.delay()` is called directly in `post_save`, without `transaction.on_commit`. With a real worker the task can start before the commit and get «listing not found». With `DEBUG=True` or without Redis the tasks are eager (`core/settings.py:358-365`): creating a listing waits for a network request to Telegram and `time.sleep(3)` | `signals.py:13`, `tasks.py:115` |
| 07-Q6 | important | The update is processed synchronously in the HTTP request, without deduplication by `update_id`. Any handler exception (07-Q1, 07-S3) gives 500, and Telegram sends the same update again. The webhook should answer 200 and log the error | `views.py:97-100` |
| 07-Q7 | desirable | `self.retry()` on `TelegramRetryAfter` raises `Retry` (a subclass of `Exception`), and the outer `except Exception` on line 110 catches it, and the task returns `posted: False`. Whether a retry is queued depends on the Celery mode: not verified. `autoretry_for=(OSError, ConnectionError)` almost never fires, because the errors are swallowed inside | `tasks.py:99-100,108-112` |
| 07-Q8 | desirable | N+1: `v.images.filter(is_primary=True).first()` ignores `prefetch_related` and gives up to 2 queries per listing. In `/latest` `photo_url` is built but used nowhere (dead code). The photo is taken only from `source_url`; uploaded files (`VehicleImage.image`, `vehicles/models.py:42`) do not get into the channel | `handlers.py:63,69-72,78`, `tasks.py:38,64-65` |
| 07-Q9 | desirable | `run_bot` calls `delete_webhook(drop_pending_updates=True)`: messages accumulated while the bot was not running (including the linking deep link) are silently lost | `run_bot.py:45` |
| 07-Q10 | desirable | An error of `send_photo` is swallowed by `except Exception: pass` without a log entry | `tasks.py:90-91` |
| 07-Q11 | desirable | `UserBindingMiddleware` makes an SQL query on each message, but its result is used by no handler | `middleware.py:28-35`, `dispatcher.py:21` |
| 07-Q12 | desirable | `set_webhook --delete` duplicates `unset_webhook` and at the same time requires a positional `webhook_url` | `set_webhook.py:11-19,37-39` |
| 07-Q13 | desirable | `send_notification` (outside the package) does not handle `TelegramForbiddenError`/`TelegramBadRequest`: the task fails, `telegram_id` is not reset | `integrations/tasks.py:95-99` |
| 07-Q14 | desirable | Mass import of lots (`integrations/importer.py:62-69` creates retail `in_transit`) publishes each lot as a separate post with a 3-second pause per post. The worker is blocked, the channel is flooded | `signals.py:10-13`, `tasks.py:115` |

## Tests

**Covered:** `telegram_bot/tests.py`, 41 tests in 13 classes.
- Token model: 3 tests (`tests.py:28-45`).
- Link-token API: 401 without authorization and token issue, 2 tests (`tests.py:50-65`).
- Bot runtime through a real webhook, `Dispatcher` and filters, with only `Bot.__call__` replaced (`tests.py:95-133`): commands (4), `/latest` (4), account linking (7: valid, reuse, expired, used, broken, unknown, other payload). Regression «Router is already attached» (`tests.py:152-161`).
- Middleware: 3 tests. `run_bot`: without a token and with a shared dispatcher, 2 tests.
- `send_notification`: 4 tests. The task itself is outside the package; sending is mocked via `asyncio.run`.
- `post_listing_to_channel`: 3 tests, only early exits (no token, no listing, no channel).
- Auto-post signal: 4 tests. Webhook secret: 4 tests. Safety net «token is empty in tests»: 1 test.

**The `Update.event_type` trap:** `self.addCleanup(Update.event_type.fget.cache_clear)` is in `BotRuntimeTestCase.setUp` (`tests.py:109-114`), so all classes that parse `Update` are protected. `TelegramWebhookSecretTest` sends `'{}'`, but it is rejected before parsing. Risk: a new test that parses `Update` outside the subclasses of `BotRuntimeTestCase` will again get segfault 139 in CI. Recommendation: move the cleanup to `tearDownModule` or to a common base class, and in the safety-net test check that the cache is empty.

**Not covered:**
- `TelegramUnlinkView` (`DELETE /api/v1/telegram/link/`): not a single test, not even 401.
- `link-token` without `TELEGRAM_BOT_USERNAME` (`link: None`), 405 on POST.
- Linking a `telegram_id` already taken by another account (07-Q1).
- The success path of `post_listing_to_channel`: `send_photo`, fallback to text, `TelegramRetryAfter`, choice of the B2B channel and fallback to the public one (07-S2). HTML escaping (07-S3).
- `set_webhook`, `unset_webhook` (per `docs/BACKEND_TESTS.md:150-152` not covered).
- Invalid JSON in the webhook (400), a handler exception on the webhook.

**Django tests needed:** unlink (401, 400 «не привязан» [not linked], 200 with reset of `telegram_id`). Taken `telegram_id` (a clear answer, not 500). Token race (two updates). Invalidation of old tokens. HTML escaping in `/latest` and in the post. Wholesale without a B2B channel is not published. Auto-post only after moderation. `on_commit`. Deletion of the post on `sold`. A lead for the broker goes to the chat_id from admin, and without the setting gives an honest status. `set_webhook` without a secret gives `CommandError`. `send_notification` on `TelegramForbiddenError`.

**Playwright scenarios needed** (`frontend/e2e/`, there are currently no Telegram tests): page `/me/telegram`. Success: an authenticated user gets a link `t.me/...?start=link_...`; for a linked user the status and the button «Відв'язати» [Unlink] are visible, unlinking works. Error or bypass: an unauthenticated user is redirected to `/login`; with `link: null` (bot not configured) a clear message is shown, not a broken link. A request from the calculator creates a record for the broker in admin (when the function appears).

## Summary (≤15 lines)

Readiness of the package about 55%. Commands (`/start`, `/help`, `/latest`), linking via deep link, webhook with mandatory secret, polling and work without a token are done and covered by tests (41). But of the three bot functions promised by the brief, only notifications to users work fully.
- **07-Q2 (critical):** there are no leads for the broker in Telegram at all: no lead model, no broker role and no broker chat_id (07-C1). The main business scenario of the brief.
- **07-S1 (critical):** any authenticated user creates a `Listing`, and it is immediately published to the official channel without moderation.
- **07-S2 (important):** wholesale lots with express buyout go to the public channel when the B2B channel is empty (leak of B2B prices).
- **07-S3 and 07-Q1 (important):** HTML is not escaped, and a taken `telegram_id` gives `IntegrityError`. In both cases the webhook answers 500 and Telegram repeats the update (07-Q6).
- **07-Q3, 07-Q4, 07-Q5 (important):** C2C is not published to the channel. There is no `message_id`, so there is no deletion, update or re-publication. There is no `on_commit`; in eager mode creating a listing waits for `sleep(3)`.
- Configuration: texts are hard-coded (07-C2), there is no real/demo adapter (07-C3) and no integration status in admin (07-C5). `set_webhook` allows setting the webhook without a secret (07-C4).
- Tests: there are no tests for unlink, successful posting, `set_webhook`/`unset_webhook`. The `Update.event_type` trap is closed in the base class, but not globally.
