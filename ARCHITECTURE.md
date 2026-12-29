# AUTOforYOU — Architecture (decision log, July 2026)

> **This is history, not a description of the site today.** The entries were made at the start of the project; much has changed since then.
> How it works now: applications and rules — `CLAUDE.md`, launch and features — `README.md`, API addresses —
> `openapi.yaml`, sections and flags — `core/modules.py`, what blocks the launch — `docs/LAUNCH_CHECKLIST.md`,
> what is done — `ROADMAP.md` and `PROGRESS.md`.

## Free preparation for launch (2026-07-05)

### Security and configuration changes

| Component | What was changed |
|---|---|
| `core/settings.py` — SECRET_KEY | In production (DEBUG=False) without SECRET_KEY → `ImproperlyConfigured`; the dev fallback is kept |
| `core/settings.py` — Email | Added EMAIL_HOST/PORT/USE_TLS/HOST_USER/HOST_PASSWORD from env; default — console backend |
| `core/settings.py` — SPECTACULAR | ENUM_NAME_OVERRIDES extended for 10+ enum types; ENUM_GENERATE_CHOICE_DESCRIPTION=False |
| `.env.example` | Command to generate SECRET_KEY; Email section with an SMTP comment |
| `.env.docker.example` | SMTP comment in the Email section |

### Regions (seed_regions)

The command `python manage.py seed_regions` was extended: 25 regions + the city of Kyiv + ~300+ cities.

A bug was fixed: Rivne was moved from Volyn region → Rivne region.

The full KATOTTG needs the official CSV from the Ministry of Digital Transformation.

### Swagger/OpenAPI warnings

After the fixes of `@extend_schema_field`, 5 non-critical warnings remain:
- enum collision for fuel_type (3 different sets of values: Vehicle 4, LocalListing 5+gas, CustomsExcise 5+phev)
- 3x status collision (hard to resolve without @extend_schema on views)
- 1x operationId collision on /messages/conversations/ — the same name for GET list and GET detail

### Telegram bot — CONFIGURED (2026-07-05)

| Parameter | Value |
|---|---|
| Bot | @AUTO_F_Y_bot (AUTO_FOR_YOU) |
| Channel | @AUTO_F_Y |
| Token | set in .env (TELEGRAM_BOT_TOKEN) |
| Webhook | cleared (deleteWebhook OK) |
| Start | `python manage.py run_bot` (polling) |
| Docker | a separate service `bot` in docker-compose.yml |

The bot was checked via the Telegram API: `getMe` → @AUTO_F_Y_bot; `getChat @AUTO_F_Y` → the channel is available.

### Note for tests (local development)

.env contains a docker hostname for DATABASE_URL and REDIS_URL. For running tests locally:
```
DATABASE_URL="" REDIS_URL="" TELEGRAM_BOT_TOKEN="" python manage.py test
```
Result: **365 tests — OK**

---

## Docker Compose — full stack (prompt 15)

### Services (`docker-compose.yml`)
| Service | Image | Role |
|---|---|---|
| `db` | postgres:16-alpine | PostgreSQL + health-check |
| `redis` | redis:7-alpine | Cache + Celery broker |
| `backend` | Dockerfile.backend | Gunicorn + migrations + collectstatic |
| `frontend` | Dockerfile.frontend | Next.js production (`npm start`) |
| `bot` | Dockerfile.backend | Telegram polling (exit 0 without a token) |
| `celery_worker` | Dockerfile.backend | Celery worker |
| `celery_beat` | Dockerfile.backend | Celery beat (DatabaseScheduler) |
| `nginx` | nginx:alpine | Reverse proxy, port 80 on the host |

### nginx routing
- `/static/` → Docker volume `static` (collectstatic output)
- `/media/` → Docker volume `media` (user uploads), `X-Content-Type-Options: nosniff`, non-images — `Content-Disposition: attachment`; `/media/tracking_photos/` — 404
- `/protected-media/` → `internal`, Docker volume `private_media`; only via `X-Accel-Redirect` from Django after the rights check (task 1.10)
- `/api/*`, `/admin/*` → `backend:8000` (Gunicorn)
- `/` → `frontend:3000` (Next.js)

### SSR and the Docker network
- Browser JS: `NEXT_PUBLIC_API_URL=http://localhost` (baked at build, via nginx)
- Next.js SSR: `INTERNAL_API_URL=http://backend:8000` (runtime, Docker internal network)
- Three server components updated: `local/[id]/page.tsx`, `listings/[id]/page.tsx`, `sitemap.ts`

### Launch
```bash
cp .env.docker.example .env          # or keep the defaults
docker compose up --build            # first run (slow — builds the images)
# Site: http://localhost
# API:  http://localhost/api/v1/
# Admin: http://localhost/admin/
docker compose down                  # stop (data in volumes is kept)
docker compose down -v               # stop + delete the DB data
```

### Limitations of local Docker
- Bot without `TELEGRAM_BOT_TOKEN`: exit 0, does not restart, the rest of the stack works
- LiqPay sandbox: needs a public URL for the webhook (ngrok in dev)
- SSL: TLS is set via `TLS_MODE` in `.env`; the config is built from `nginx/templates/`

---

## ✅ C2C block DONE (C2C prompts 1–7)

C2C functionality is fully implemented. Blockers before launch:
1. **Legal review** — `/rules`, `/terms`, `/privacy`, `/cookies` are marked «Шаблон» (template). A lawyer is needed.
2. **Real tariff prices** — `PromotionTariff` in the DB contains placeholders. Set them before production.
3. **Real logistics tariffs** — `UsLandRoute`, `OceanFreight`, `EuToUa` — quotes from the broker.
4. **Paid API keys** — Carfax/BidFax (accidents/auctions), Apify (lot import), real LiqPay keys.

---

## Deals + reviews + seller ratings (C2C prompt 7)

### deals app

#### Deal
```
listing FK(LocalListing), seller FK(CustomUser), buyer FK(CustomUser)
status: proposed | confirmed | cancelled
confirmed_at (DateTimeField, nullable)
UniqueConstraint(listing, buyer)
clean(): seller_id != buyer_id
```

#### Review
```
deal OneToOneField(Deal, related_name='review')
author FK(CustomUser, related_name='reviews_written')
target FK(CustomUser, related_name='reviews_received')
rating PositiveSmallIntegerField (1–5)
text TextField (blank=True)
clean(): author_id == deal.buyer_id (anti-inflation)
```

### Services (deals/services.py)
- `propose_deal(listing, seller, buyer_id)` — the owner of the ad proposes a deal; the buyer must be a participant of at least one dialog about the ad; notification `deal_proposed`.
- `confirm_deal(deal, buyer)` — only the buyer; `status → confirmed`, `listing.status → sold`, `confirmed_at = now()`; notification `deal_confirmed`.
- `cancel_deal(deal, user)` — either party; only from `proposed`; notification `deal_cancelled`.
- `create_review(deal, author, rating, text)` — only the buyer; `deal.status == confirmed`; one review (`OneToOneField`); notification `review_received`.
- `seller_rating(seller_id)` → `{confirmed_deal_count, review_count, avg_rating, has_badge, badge_threshold}`.

### Badge «✓ Verified seller»
- `SELLER_BADGE_THRESHOLD = 3` (env, `core/settings.py`).
- `seller_has_badge`: `Deal.objects.filter(seller=owner, status='confirmed').count() >= threshold`.
- Computed in the serializer on each request (no cache — the value is current).
- Shown in `LocalListingCard` and `LocalListingDetail` (the seller's blue panel).

### Endpoints `/api/v1/deals/`
```
GET/POST  /api/v1/deals/                        # my deals / propose
POST      /api/v1/deals/<id>/confirm/           # buyer confirms
POST      /api/v1/deals/<id>/cancel/            # either party cancels
POST      /api/v1/deals/<id>/review/            # buyer leaves review
GET       /api/v1/deals/seller-rating/<user_id>/ # public seller rating
GET       /api/v1/deals/listing-buyers/<listing_id>/ # seller: who to propose to
```

### Legal pages
- `/rules` — Listing rules (8 sections). Section 6 = C2C disclaimers: «Платформа є посередником, а не стороною угоди» (the platform is an intermediary, not a party to the deal).
- All legal texts are marked «Шаблон — потребує перевірки юристом» (template — needs a lawyer's review) and `robots: {index: false}`.
- Footer: `/rules` between `/terms` and `/privacy`.
- `LocalListingForm.tsx`: the agreement checkbox → a real link to `/rules`.

---

## Protection of contacts / Complaints / Bans / Anti-spam (C2C prompt 6)

### Contact protection
- `contact_phone` is NOT returned in any public serializer (list, detail, owner — always `null`).
- `GET /api/v1/local/listings/<id>/contact/` — the only way to get the phone; authorized users only.
- Rate-limit scope `contact`: 20/hour (env `THROTTLE_CONTACT_RATE`). It protects against scripted collection.
- Frontend: button «Показати телефон» (show phone) → GET /contact/ → shows the number, or leads to /login for anonymous users.

### Anti-spam (`local_listings/antispam.py`)
- `detect_contacts(text)` → list of types: `phone`, `url`, `messenger`. An empty list = clean.
- **What counts as a contact**: `+380...` / `0XX-XXX-XX-XX` (UA format), `http(s)://` / `www.` / a domain with a TLD, `telegram/viber/whatsapp + @username`.
- **Does NOT trigger on**: a year (4 digits), mileage/price/volume without a phone pattern.
- Mode (env `ANTISPAM_MODE`, default `soft`):
  - `soft` — the ad is marked with the flag `has_contact_in_text=True` (stays pending, goes to review); in messages — the reply contains `warning`, but the message is sent.
  - `hard` — ValidationError on ad creation; the message is not sent.
  - `off` — detection is disabled.

### reports app
- `Report(reporter FK, listing nullable FK, reported_user nullable FK, reason, comment, status[new|reviewed|dismissed])`.
- Unique active complaint: one `reporter` — one `new` complaint per object.
- `POST /api/v1/reports/` — authorized users only. Validation: only listing OR reported_user, not both.
- Django Admin (`ReportAdmin`): filter by status/reason, three actions:
  - **«Сховати оголошення»** (hide the ad) → `listing.status = hidden` + complaint `reviewed`.
  - **«Забанити користувача»** (ban the user) → `is_banned=True`, `is_active=False`, active ads → `hidden` + complaint `reviewed`.
  - **«Відхилити»** (reject) → complaint `dismissed`.

### User ban
- `CustomUser.is_banned` (bool) + `is_active=False` on ban. Django/JWT automatically rejects inactive users.
- Users Admin: bulk actions `ban_users` / `unban_users`.
- On ban: all `active`/`pending` ads → `hidden`.
- `CustomUser.is_email_verified` — a placeholder for email verification; the full implementation — separately.

---

## Favorites / Notifications / Saved Searches (C2C prompt 4)

### favorites app
- `Favorite(user, local_listing nullable FK, imported_listing nullable FK, created_at)`. UniqueConstraint on (user, local_listing) and (user, imported_listing).
- API: GET/POST/DELETE `/api/v1/favorites/` + GET `/api/v1/favorites/status/`
- Frontend: `HeartButton` on the details of local/imported ads. The list is at `/me/favorites`.

### notifications app
- `Notification(user, type, title, text, link, is_read, created_at)`.
- Types: `new_message`, `listing_approved`, `listing_rejected`, `listing_expiring` (placeholder C2C-5), `saved_search_match`.
- `create_notification(user_id, type, title, text, link)` — a service function; called from messaging and local_listings.
- API: GET `/api/v1/notifications/`, POST `mark-read/`, GET `unread-count/`
- Frontend: bell in the Header with a badge (polling every 30 s). Page `/me/notifications`.

### saved_searches app
- `SavedSearch(user, name, filters JSON, notify bool, last_notified_at, created_at)`.
- API CRUD: `/api/v1/saved-searches/` + `<id>/`
- Celery beat task `check_saved_searches` daily at 10:00: for each SavedSearch(notify=True) it finds LocalListing.created_at > last_notified_at → `create_notification()` + `send_notification.delay()`. Idempotent — it updates last_notified_at after processing.
- Frontend: `SaveSearchButton` on `/ua` (visible only with active URL filters). The list is at `/me/saved-searches`.

---

## Messaging — non-realtime messenger (C2C prompt 3)

### Models
- `Conversation`: initiator FK, local_listing FK (nullable), imported_listing FK (nullable), participants M2M, last_message_at, created_at. UniqueConstraint on (initiator, local_listing) and (initiator, imported_listing).
- `Message`: conversation FK, sender FK, text, created_at, read_at (nullable).

### Business logic (messaging/services.py)
- `get_or_create_conversation(initiator, listing_type, listing_id, first_text)` — one dialog per pair (buyer, ad); a repeated start opens the same one.
- Local ad → participants: buyer + author. Writing to yourself is forbidden.
- Imported ad → participants: buyer + the first admin. All admins see it via the queryset.
- `mark_as_read(user, conv)` — marks incoming messages as read when the dialog is opened.
- `unread_count_for_user(user)` — for the badge.
- `_add_message` → `_notify_recipients`: triggers `send_notification.delay` for all recipients.
- `# Anti-spam (phone/link filter) — full implementation in C2C prompt 6` — a placeholder in the code.

### Endpoints (messaging/urls.py → /api/v1/messages/)
```
POST /api/v1/messages/start/                   # start/open a dialog
GET  /api/v1/messages/conversations/           # my dialogs
GET  /api/v1/messages/conversations/<id>/      # read + mark as read
POST /api/v1/messages/conversations/<id>/      # send a message
GET  /api/v1/messages/unread-count/            # badge
```
Throttle scope `messages`: 30/hour (env `THROTTLE_MESSAGES_RATE`).

### Frontend
- `app/me/messages/` — split-pane messenger: list of dialogs (left) + thread + input field (right). Polling every 15 s, no WebSocket.
- `components/messaging/WriteSellerButton.tsx` — a modal with the first message → redirect to the thread.
- Button «Написати продавцю» (write to the seller) on `/local/[id]` (not the owner, status active).
- Button «Написати менеджеру» (write to the manager) on `/listings/[id]` (imported ad).
- Unread badge in the Header (polling every 30 s).

### Real-time — a possible 2nd iteration
WebSocket/SSE — not implemented. The current non-realtime version: new messages appear when the dialog is opened/refreshed or via polling.

---

## C2C module (C2C prompt 1)

### Decision: LocalListing — a separate app, not an extension of Listing

The existing `listings.Listing` = the import catalog (cars from the USA, Copart/IAAI). It stays unchanged.
`local_listings.LocalListing` = local ads from users (Auto.ria style). This is a **separate Django app** with its own models, serializers, URLs and filters.

**Why a separate app:** the data is of a different nature (import vs. C2C), with different status logic and different endpoints; future moderation/monetization does not intersect with the import catalog.

### C2C models

#### local_listings.Region / City (reference)
```
Region: name (unique), slug
City:   region FK, name, slug  # unique_together (region, slug)
```
- Seeded by the command `seed_regions` (25 regions + 96 cities, KATOTTG-lite)
- # Incomplete reference: fill the rest from the full KATOTTG

#### local_listings.LocalListing
```
owner FK (CustomUser), make, model, year, mileage_km, engine_cc (nullable)
fuel_type: petrol/diesel/electric/hybrid/gas
transmission: auto/manual/cvt/robot
body_type: sedan/suv/hatchback/wagon/coupe/minivan/pickup/convertible/other
condition: new/used/damaged
price (Decimal), currency (UAH/USD/EUR), price_type (fixed/negotiable)
region FK, city FK
description (text), status, seller_type, contact_phone (private!)
status: draft/active/pending*/rejected*/expired*/sold/hidden
        * TODO: C2C prompt 2 (moderation), C2C prompt 5 (validity period)
contact_phone — NOT part of the public list; detailed protection — C2C prompt 6
```
- DB indexes: status, make, year, price, region, fuel_type

#### local_listings.LocalListingImage
```
listing FK, image (ImageField, nullable), source_url, is_primary
```

### C2C URL space (v1)
```
GET/POST  /api/v1/local/listings/              # list of active / create
GET       /api/v1/local/listings/<id>/         # detail
PATCH     /api/v1/local/listings/<id>/         # edit (owner only)
DELETE    /api/v1/local/listings/<id>/         # delete (owner only)
GET       /api/v1/local/vin-prefill/<vin>/     # NHTSA vPIC autofill (free)
GET       /api/v1/local/regions/               # list of regions
GET       /api/v1/local/regions/<id>/cities/   # cities by region
```

### LocalListing filters
make, model, year_min/max, price_min/max, fuel_type, transmission, body_type,
region, city, mileage_max, search (make/model/description), ordering (-created_at/created_at/price/-price)

### Ad limit
`LOCAL_LISTING_MAX_ACTIVE` (env, default 10) — checked on POST. Full anti-spam — C2C prompt 6.

### Moderation (C2C prompt 2) — done

**Status machine**: `pending` → `active` (approve) or `rejected` (reject + reason).
The owner can withdraw (`hidden`) or mark as sold (`sold`).

**Re-moderation**: a substantial edit of an `active` ad → returns it to `pending`.
Substantial fields: `{make, model, year, price, description}`.
Any edit of a `rejected` ad → returns it to `pending` (the owner fixed it).

**Agreement to the rules**: `agreed_to_rules` + `agreed_to_rules_at`. Without agreement → 400.
The text of the rules is a placeholder; the full version is in C2C prompt 7.

**Service** (`local_listings/services.py`):
- `approve_listing(listing, admin)` → active + email + Telegram
- `reject_listing(listing, admin, reason)` → rejected + saving the reason + email + Telegram

**Admin**:
- `PendingLocalListingProxy` → a separate section «Черга модерації» (moderation queue) (only pending, sorted by created_at)
- Action «Одобрить» (approve) — mass, no form
- Action «Відхилити» (reject) → an intermediate HTML form with a rejection-reason field

**API**: `GET /api/v1/local/my-listings/` — all ads of the owner (all statuses).
`rejection_reason` is visible only to the owner and the admin.

### What's next (next C2C prompts)
- C2C prompt 3: messages between buyer and seller
- C2C prompt 4: dealer verification (LocalListing.seller_type=dealer)
- C2C prompt 5: ad validity period (expired), renewal
- C2C prompt 6: contact protection (phone only for authorized users, anti-spam)
- C2C prompt 7: legal rules of posting (replace the agreed_to_rules placeholder)

---

## QA and E2E tests (prompt 14)
- **Backend E2E** (`tests/test_e2e.py`, 38 tests): critical paths end to end via APIClient.
  - Auth chain: registration (with consent) → JWT → profile
  - Calculator: full landed cost (Copart broker $5,000, all items, total = sum, is_estimate=true)
  - LiqPay: checkout → valid callback → listing unlocked; invalid signature → 400, listing intact; duplicate → idempotent
  - B2B gating: anon/buyer → 403/404; verified dealer/admin → 200
  - Dealer flow: apply → admin approves → is_verified_dealer=True → wholesale available
  - Throttle: `ScopedRateThrottle` deny → 429 for /registry/
- **Frontend E2E** (`frontend/e2e/`, Playwright `@playwright/test`):
  - `catalog.spec.ts`: catalog → calculator → 404 page
  - `register.spec.ts`: consent checkbox present, required, links /terms and /privacy, footer links
  - Requires: `npx playwright install chromium` + a running frontend (`npm run dev`) + backend (`runserver`)
  - Run: `npm run test:e2e` (from `frontend/`)
- **Result**: 199 backend tests OK; TypeScript 0 errors
- **Blocker before production**: live check of LiqPay in the sandbox on a public URL (see `docs/archive/PRODUCTION_ROADMAP.md`)

## Legal pages (prompt 13)
- **Templates**: `/terms`, `/privacy`, `/cookies` — three separate Next.js Server Component pages in Ukrainian. Each starts with an amber banner «Шаблон — потребує перевірки юристом» (template — needs lawyer review). **Before production: legal review is mandatory.**
- **Consent to the terms**: `CustomUser.agreed_to_terms_at` (DateTimeField, null=True). `RegisterSerializer` accepts `agreed_to_terms: bool`; if False/missing → 400; if True → sets `agreed_to_terms_at = timezone.now()` in `create()`. The consent date is recorded in the DB.
- **Cookie banner**: `CookieBanner.tsx` — a client component, shown on the first visit (localStorage). Two options: «Лише необхідні» (only necessary) / «Прийняти всі» (accept all). The state is saved for 1 year in `localStorage('cookie_consent')`.
- **Footer**: legal links via Next.js `<Link>` in `<nav aria-label="Юридичні документи">`.
- **Registration form**: a mandatory checkbox with two links (/terms, /privacy, `target="_blank"`); `agreed_to_terms: true` is sent to the backend.
- **Robots**: all three pages — `robots: { index: false }` (not indexed until the legal review).

## Frontend SEO + polish (prompt 12)
- **Metadata**: `metadataBase` + title template in the layout. `generateMetadata` on the listing page — a Server Component with OG tags (title/description/og:image/canonical). Other pages: static `metadata` exports or route-level layouts.
- **Telegram sharing**: a listing published by the bot → when the URL is pasted into a Telegram chat, a preview is shown: a photo of the car + name + price.
- **Slug URL**: `/listings/42-toyota-camry-2020` — human-readable; `parseInt()` returns the ID.
- **Sitemap**: `app/sitemap.ts` — dynamic (static pages + active listings, revalidate 1h).
- **Robots**: Allow public pages; Disallow cabinet/B2B/API/admin.
- **404/Error**: custom `not-found.tsx`, `error.tsx`, `global-error.tsx` with a «Повторити» (retry) button.
- **Skeletons**: `Skeleton.tsx`, `loading.tsx` for the catalog/card/cabinet — no «flicker» during loading.
- **DemoBanner**: shown by `is_demo` from the API (2.6): while there are unverified tariffs (`is_verified=False`) or a `demo` rate. There is no build flag anymore.
- **Images**: `source_url` (lot import) as a fallback for `image`. SVG placeholder. `sizes`, `priority`.
- **a11y**: `focus:ring`, `aria-*`, `role=alert`, semantic tags.

## Telegram bot (prompt 11)
- **Separate process**: `python manage.py run_bot` — polling mode (dev/prod without SSL).
  Prod: `set_webhook https://yourdomain.com/api/v1/telegram/webhook/` → webhook through Django.
- **Enabled by a token**: without `TELEGRAM_BOT_TOKEN` the bot does not start; the site and API are not affected.
- **Account linking**: `GET /api/v1/telegram/link-token/` → a JWT-protected endpoint generates
  `TelegramLinkToken` (UUID, 30 min, one-time) and a deep link `t.me/<bot>?start=link_<uuid>`.
  `/start link_<uuid>` in the bot writes `CustomUser.telegram_id` and marks the token `used=True`.
- **Middleware** (`UserBindingMiddleware`): finds the Django user by `telegram_id` and puts it into `data['telegram_user']` / `data['is_linked']`;
  without linking — only `/start`, `/help`.
- **Commands**: `/start` (button menu, + deeplink), `/help`, `/prigon`, `/latest`, `/find` (car search), `/sell`, `/myads`, `/searches`, `/master` (masters section), `/unlink`. Closed sections are not shown.
- **Notifications** (`integrations.tasks.send_notification`): sends via `Bot.send_message`
  to the linked user; not linked / no token → no-op.
  Triggers: a change of Shipment status, approval/rejection of a dealer application.
- **Channel publishing** (task 5.2, `telegram_bot/channel.py` + `tasks.publish_to_channel`): only
  by an admin action (right `telegram_bot.publish_channelpost`) or auto-posting by the flag
  `ChannelPublishingSettings.autopost_listings` (off by default; imports are not published).
  Retail → `TELEGRAM_CHANNEL_ID`; wholesale with urgent buyout, and urgent buyout → **only**
  `TELEGRAM_B2B_CHANNEL_ID` (empty — skip, never to the public channel). Each publication is a `ChannelPost`
  with `message_id`; speed limit — Celery `rate_limit` (`TELEGRAM_CHANNEL_RATE_LIMIT`, per worker).
- **Webhook**: `POST /api/v1/telegram/webhook/` checks `X-Telegram-Bot-Api-Secret-Token`.
- **Docker Compose**: a separate container `bot:` (prompt 15, docker-compose).
- **Env**: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME`, `TELEGRAM_CHANNEL_ID`,
  `TELEGRAM_B2B_CHANNEL_ID` (optional), `TELEGRAM_WEBHOOK_SECRET` (prod), `SITE_URL`.

## Celery — background tasks (prompt 10)
- **Broker**: `REDIS_URL` → Redis; no `REDIS_URL` OR `DEBUG=True` → `CELERY_TASK_ALWAYS_EAGER=True` (synchronous mode, no worker needed — dev and tests work without Redis).
- **Schedule**: `django-celery-beat` with `DatabaseScheduler`; the schedule is stored in the DB and edited from admin.
- **Tasks**:
  - `pricing.tasks.fetch_nbu_rates_task` — daily at 09:00 (Kyiv), retry ×3 on `URLError`. **After writing, it explicitly resets the cache `pricing:exchange_rates`** (prompt 9).
  - `integrations.tasks.import_lot_task` — import of one lot via Apify; idempotent by VIN; retry ×3 on network errors.
  - `integrations.tasks.send_notification` — a Telegram placeholder (implementation — prompt 11).
- **Prod commands**: `celery -A core worker -l info` + `celery -A core beat -l info --scheduler django_celery_beat.schedulers:DatabaseScheduler`.
- **Flower** (optional, dev): `pip install flower && celery -A core flower`.

## Cache and performance (prompt 9)
- **Cache backend**: `REDIS_URL` → django-redis; not set → LocMemCache (dev without Redis).
- **Tariff reference data is cached**: AuctionFeeTier, AuctionFixedFee, logistics, ExchangeRate, excise, pension fee — TTL 24 h. `CalculateView` makes 0 DB queries on a cache hit (was 8+).
- **Automatic invalidation**: `post_save`/`post_delete` on each model resets the corresponding key. Editing a rate in admin → the next calculation takes the new value without a restart.
- **DB indexes**: Listing — `(status)`, `(channel)`, `(channel, status)`, `(price)`; Vehicle — `(fuel_type)`. VIN is already unique.
- **N+1 removed**: ShipmentListSerializer.vehicle_count uses the prefetch cache. The listing catalog = 3 DB queries regardless of the number of objects (proven by `assertNumQueries`).

## Security (prompt 8)
- **Throttling**: `AnonRateThrottle` 60/hr + `UserRateThrottle` 300/hr globally. Expensive paid endpoints (`/registry/`, `/decode/`) — a separate `ScopedRateThrottle` scope `expensive` 10/hr. Limits are overridable by env (`THROTTLE_ANON_RATE`, `THROTTLE_USER_RATE`, `THROTTLE_EXPENSIVE_RATE`).
- **Auth on /registry/**: authorized users only (Opendatabot is paid).
- **JWT**: access 15 min, refresh 7 days, blacklist on rotation. Logout endpoint: `POST /api/v1/auth/token/logout/`.
- **Security headers**: HSTS, SSL redirect, secure cookies, X-Frame-Options=DENY, NOSNIFF — only with `DEBUG=False` (in dev, localhost without https does not break).
- **CORS**: before production set `CORS_ALLOWED_ORIGINS=https://yourdomain.com,...` in env.
- **ALLOWED_HOSTS**: before production set `ALLOWED_HOSTS=yourdomain.com,...` in env.

## Infrastructure (prompt 7)
- **DB**: `DATABASE_URL` not set → SQLite (dev, no setup). Set → PostgreSQL (prod).
- **Media/S3**: S3 variables not set → `media/` locally (dev). Set → AWS S3 / Cloudflare R2.
- **Image upload (task 1.10)**: `core/uploads.py` — a regular module (`core` is not in `INSTALLED_APPS`; we do not turn it into an app): `sanitize_image` (type by content, byte/pixel limits, `exif_transpose`, re-saving without EXIF/XMP/ICC, uuid name), the field `SanitizedImageField` (`LocalListingImage.image`, `VehicleImage.image`, `TrackingEvent.photo`; cleaning in `FieldFile.save`, so both `pre_save` and a direct `instance.image.save()` are covered), a field validator for admin, private storage `private_media_storage` (`PRIVATE_MEDIA_ROOT`; with S3 — prefix `private/` with signed URLs). Management command `sanitize_existing_images` — in `vehicles/management/commands/`. Tracking photos are served only by `GET /api/v1/shipments/<pk>/events/<event_id>/photo/` (watcher, admin role or the right `shipments.view_trackingevent`).
- **Packages**: `dj-database-url`, `django-storages[s3]`, `boto3` added to requirements.txt.
- **Documentation**: `DEPLOY_NOTES.md` — step-by-step instructions for the production deploy.

## ⛔ LAUNCH BLOCKED UNTIL (final list, status as of 2026-07-03):
1. ~~**Real customs rates**~~ — ✅ CLOSED (excise, duty, VAT, pension fee are current for January–June 2026; final — with the broker)
2. **Baseline grids Copart/IAAI** — ✅ BASELINE DONE (seed_auction_fees, 50 tiers).
   ✅ E2E formula verified: Copart broker $5000 petrol 2.0L 2018 → total_usd=$8334, excise=800 EUR.
   ✅ IAAI boundary tiers ($7499→8%, $7500→10%) — tested in TestIAAITierBoundaryDB.
   ✅ AUCTION_DEFAULT_MEMBER_TYPE=broker set in settings.py (env override).
   ⚠ Needs calibration to the real broker tariff — not fully removed.
   **Freight tariffs** — UsLandRoute, OceanFreight, EuToUa — real quotes from the broker
3. ~~**VIN decode (technical data)**~~ — ✅ CLOSED (NHTSA vPIC, free, no key, GET /api/v1/vehicles/<vin>/decode/)
   ⚠ The accident history remains a placeholder — Carfax/BidFax needed (paid, /report/)
4. **Real API keys for history** — BidFax (auction history), Carfax/CarVertical (accidents) — a contract is needed
   ~~Opendatabot~~ — ✅ CLOSED (real one with OPENDATABOT_API_KEY / demo mode without a key, GET /api/v1/vehicles/<vin>/registry/)
5. ~~**Dealer verification**~~ — ✅ CLOSED (DealerApplication + approve/reject actions + B2B gating)
6. ~~**Payment gateway**~~ — ✅ CLOSED after the sandbox test (LiqPay: checkout + webhook, /api/v1/payments/)
   ⚠ For production: set LIQPAY_SANDBOX=false and insert the real keys
7. ~~**NBU rate**~~ — ✅ CLOSED (management command fetch_nbu_rates, free, no key)

---

## Phase 1 — DONE ✓
CustomUser, Vehicle, Listing, Calculation, tariff reference data,
turnkey calculator, Swagger

## Phase 2 — CURRENT SESSION

### A. Backend
- A1. Shipment + TrackingEvent (container logistics)
- A2. Buyer's personal cabinet (calculation history, TrustedShop, my containers)
- A3. Closed B2B club (wholesale gating, board, is_express_buyout)
- A4. Integration stubs (VinProvider, AuctionHistoryProvider, OpendatabotProvider)

### B. Frontend (Next.js)
- B1. Skeleton + JWT API client + layout
- B2. Listing catalog + car page
- B3. Calculator (with the mandatory demo banner)
- B4. Personal cabinet
- B5. B2B board

---

## URL space (v1) — full map

```
# Auth
POST /api/v1/auth/register/
POST /api/v1/auth/token/
POST /api/v1/auth/token/refresh/
GET  /api/v1/auth/profile/

# Vehicles
GET  /api/v1/vehicles/
GET  /api/v1/vehicles/<id>/
GET  /api/v1/vehicles/<vin>/report/    ← A4 (stub: Carfax/BidFax)
GET  /api/v1/vehicles/<vin>/decode/    ← REAL (NHTSA vPIC, no key)
GET  /api/v1/vehicles/<vin>/registry/ ← REAL (Opendatabot UA registries; ?plate= to search by plate number)

# Lots import                          ← prompt 6 (Manual — working MVP; Apify — stub until a token)
POST /api/v1/lots/import/             ← admin only (ManualLotProvider / ApifyLotProvider)

# Pricing
POST /api/v1/pricing/calculate/
GET  /api/v1/pricing/rates/

# Listings
GET  /api/v1/listings/
GET  /api/v1/listings/<id>/
POST /api/v1/listings/create/

# Shipments                            ← A1
GET  /api/v1/shipments/
GET  /api/v1/shipments/<id>/

# Personal cabinet                     ← A2
GET  /api/v1/me/calculations/
GET  /api/v1/me/shipments/
GET/POST/PUT/DELETE /api/v1/me/trusted-shops/
GET/PUT/DELETE      /api/v1/me/trusted-shops/<id>/

# B2B                                  ← A3
GET  /api/v1/b2b/board/

# Payments (LiqPay)
POST /api/v1/payments/liqpay/checkout/ ← create a payment (auth required)
POST /api/v1/payments/liqpay/callback/ ← webhook from LiqPay (csrf_exempt, signature check)

# Docs
GET  /api/schema/
GET  /api/docs/
GET  /api/redoc/
```

---

## New models of Phase 2

### shipments.Shipment
```
id, container_no (unique), vessel, us_warehouse, departure_port_us,
arrival_port_eu (klaipeda/gdansk), eta, status (state-machine),
vehicles M2M Vehicle, created_at
```

Statuses: at_us_warehouse → loading → in_ocean →
          at_eu_port → on_truck_to_ua → cleared → delivered

### shipments.TrackingEvent
```
id, shipment FK, status, note, photo (nullable), created_at
```

### users.TrustedShop
```
id, owner FK (CustomUser), name,
type (service/painter/parts/other),
contacts, rating (1-5), notes, created_at
```

### integrations.VinReport (cache)
```
id, vin, provider, report_data (JSONField), demo (bool), created_at
```

### integrations.RegistryReport (cache of UA registries)
```
id, vin (nullable), plate (nullable), provider ('opendatabot'), payload (JSONField), demo (bool), created_at
```

### vehicles.VehicleImage — new fields (prompt 6)
```
source_url (CharField, blank) — URL of the external photo until it is moved to S3 (prompt 7)
image — now nullable (blank/null)
```

### listings.Listing — new fields
```
is_express_buyout (bool, default False)
express_buyout_until (DateTimeField, null)
```

---

## frontend/ structure
```
frontend/
├── src/
│   ├── app/                    # Next.js App Router
│   │   ├── layout.tsx          # Root layout (header/footer)
│   │   ├── page.tsx            # Home → redirect to /listings
│   │   ├── listings/
│   │   │   ├── page.tsx        # Catalog
│   │   │   └── [id]/page.tsx   # Car details
│   │   ├── calculator/
│   │   │   └── page.tsx        # Calculator + demo banner
│   │   ├── login/page.tsx
│   │   ├── register/page.tsx
│   │   ├── me/
│   │   │   ├── page.tsx        # Personal cabinet
│   │   │   ├── calculations/page.tsx
│   │   │   ├── trusted-shops/page.tsx
│   │   │   └── shipments/page.tsx
│   │   └── b2b/page.tsx        # B2B board (dealer only)
│   ├── api/                    # API client
│   │   ├── client.ts           # JWT fetch wrapper + refresh
│   │   ├── auth.ts
│   │   ├── listings.ts
│   │   ├── vehicles.ts
│   │   ├── pricing.ts
│   │   ├── shipments.ts
│   │   └── me.ts
│   ├── components/
│   │   ├── layout/             # Header, Footer, Nav
│   │   ├── listings/           # ListingCard, ListingFilters
│   │   ├── calculator/         # CalcForm, CalcBreakdown, DemoBanner
│   │   └── ui/                 # Button, Input, Badge, Spinner
│   └── lib/
│       ├── auth-context.tsx    # AuthProvider + useAuth hook
│       └── types.ts            # Shared TypeScript types
├── public/
├── package.json
├── tailwind.config.ts
└── next.config.ts
```

## Layers
```
Next.js Pages → api/ client (JWT) → Django DRF API
                                          ↓
                              Services (calculator.py)
                                          ↓
                              Models (DB)
```
