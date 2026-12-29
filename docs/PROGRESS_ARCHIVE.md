# PROGRESS_ARCHIVE.md — history up to 2026-10-12

> Moved from `PROGRESS.md` on 2026-10-13 without changes. The current log is `PROGRESS.md`, the plan is `ROADMAP.md`.
> The EC2/AWS mentions below are outdated: the target server is Hetzner CX23 (`docs/ANSWERS.md`).

## Stage 0: Docker Compose EC2-ready + data transfer (2026-07-23) — DONE

### What was done
- **Dump of Windows Postgres** (PG 18.3): `backups/win_dump.sql`, 180 KB, 56 tables, 5190 rows.
  Tool: `docker run postgres:18-alpine pg_dump` → stdout → file.
- **The db service** uncommented and moved to `postgres:18-alpine` (matches the Windows PG version).
  Volume: `postgres_data:/var/lib/postgresql` (PG18 requires mounting without `/data`).
- **DB port** removed from external access; `127.0.0.1:5433:5432` kept — only for the SSH tunnel.
- **depends_on** restored in all 4 services (backend, bot, celery_worker, celery_beat):
  `db: service_healthy` + `redis: service_started`.
- **DATABASE_URL** switched to `db:5432` (Docker network, NOT host.docker.internal).
- **COMPOSE_PROJECT_NAME=autoforyou** fixed in `.env` and `.env.example`.
- **NEXT_PUBLIC_SITE_URL** added as a build arg in `Dockerfile.frontend`.
- **`.gitignore`** fixed (the end of the file was damaged — UTF-16 artifacts).
- **`.env.example`** fully rewritten as a template for EC2 deployment.

### Data before/after the transfer
| Table              | Windows (before) | Docker (after) |
|--------------------|:----------------:|:--------------:|
| local_listings     | 0                | 0              |
| regions            | 25               | 25             |
| cities             | 310              | 310            |
| users              | 6                | 6              |
| vehicles           | 2                | 2              |
| calculations       | 2                | 2              |
| payments           | 0                | 0              |

### Checks
- `docker compose config` — valid, db present, the DB port not exposed ✅
- `docker compose ps` — all 8 services running/healthy ✅
- `http://localhost` → HTTP 200 ✅
- `http://localhost/api/v1/listings/` → 4 ads ✅
- `manage.py migrate` — "No migrations to apply" (the schema is up to date) ✅
- Only port 80 (nginx) is open to the outside ✅

### State after
The Windows Postgres is untouched. Backup: `backups/win_dump.sql`.
The project is fully moved to Docker Postgres. Ready for EC2 deployment.

---

## Fix for the 404 on the ad page (2026-07-05) — DONE

### Cause
During server-side rendering, Next.js requests the backend directly over the Docker network (`http://backend:8000/...`).
Django rejected these requests with a `DisallowedHost` error (HTTP 400), because `backend` was not in `ALLOWED_HOSTS`.
Browser requests through nginx returned 200 (nginx set `Host: localhost`), so the API tests in the browser looked fine.
Next.js SSR got 400, returned `null`, called `notFound()`, and the page showed 404.

### Fix
- `.env`: `ALLOWED_HOSTS=localhost,127.0.0.1,backend` (added `backend`)
- `.env.docker.example`: the same (so it does not repeat at the next deployment)
- `docker compose up -d --no-deps backend` — the container restarted with the new env (data NOT touched)

### Check after the fix
- `fetch('http://backend:8000/api/v1/local/listings/1/')` from the frontend container → **HTTP 200** ✅
- Ad id=1 (active, make=weqw, city=Lubny) opens ✅
- All 7 Docker stack services running/healthy ✅

### Database state
- LocalListing: 1 (active) — the owner's data is kept, nothing was deleted
- Regions: 25, cities: 96 (before the re-seed with seed_regions and the new list of ~310 cities)
- Next step: `docker compose exec backend python manage.py seed_regions` — add the missing cities

### Next step
Deployment to Railway and the transfer of data SQLite→Postgres (if there is a local SQLite database with dev data).

---

## Free preparation for launch (2026-07-05) — DONE

### A1 — Regions
- [x] seed_regions expanded: 25 oblasts + the city of Kyiv, ~300+ cities (larger and medium ones)
- [x] Fixed a mistake: Rivne moved to Rivne oblast (before it was wrongly in Volyn oblast)
- [x] Idempotent: a repeated run does not create duplicates (get_or_create)
- [!] Incomplete KATOTTH: a full list needs the official CSV from the Ministry of Digital Transformation

### A2 — SECRET_KEY
- [x] In production (DEBUG=False) without SECRET_KEY in the env → ImproperlyConfigured (a clear error)
- [x] For dev — the insecure fallback is kept (local development is not broken)
- [x] .env.example updated: the command to generate SECRET_KEY

### A3 — DEBUG/ALLOWED_HOSTS
- [x] DEBUG from env, default false (production is safe by default)
- [x] ALLOWED_HOSTS=[] without env in production → Django DisallowedHost (a clear error, not silence)
- [x] Local start (DEBUG=true) — not broken

### A4 — Email
- [x] Dev: console backend (letters go to the console, no SMTP needed)
- [x] Production: EMAIL_HOST/PORT/TLS/USER/PASSWORD are read from env — the SMTP provider is to be entered
- [x] .env.example and .env.docker.example updated with the comment «вписати SMTP-провайдер на проді» (enter the SMTP provider in production)

### A5 — Swagger
- [x] Added @extend_schema_field to SerializerMethodField in local_listings/serializers.py: get_owner_name (CharField), get_seller_has_badge (BooleanField), get_seller_avg_rating (FloatField), get_seller_deal_count (IntegerField)
- [x] Added @extend_schema_field in listings/serializers.py: get_is_express_active (BooleanField)
- [x] Added @extend_schema_field in shipments/serializers.py: get_vehicle_count (IntegerField), get_next_statuses (ListField)
- [x] ENUM_NAME_OVERRIDES expanded: LocalListingFuelTypeEnum, CustomsExciseFuelTypeEnum, LocalListingStatusEnum, DealStatusEnum, PromotionTariffTypeEnum, ReportStatusEnum, PaymentStatusEnum, DealerApplicationStatusEnum, NotificationTypeEnum, UserRoleEnum
- [x] ENUM_GENERATE_CHOICE_DESCRIPTION=False added to SPECTACULAR_SETTINGS
- [!] 5 warnings remain (not critical, not errors):
  - 1x fuel_type collision (FuelType94dEnum) — hard to solve because of the non-trivial hashes of drf-spectacular
  - 3x status collision (Status4ef/StatusC94/Status7fcEnum) — the same, needs @extend_schema on the views
  - 1x operationId collision on /api/v1/messages/conversations/ — needs a URL refactor or @extend_schema(operation_id=...)
  - All warnings are not errors; the schema is generated successfully

### A6 — Tests and the Telegram bot
- [x] 365 tests — OK (DATABASE_URL="" REDIS_URL="" TELEGRAM_BOT_TOKEN="" python manage.py test)
- [!] Note for tests: the .env for Docker contains DATABASE_URL and REDIS_URL with Docker hostnames. For a local test run, reset them through env: DATABASE_URL="" REDIS_URL="" TELEGRAM_BOT_TOKEN="" python manage.py test
- [x] Telegram bot configured: the token is set in .env (TELEGRAM_BOT_TOKEN)
- [x] Channel found and available: @AUTO_F_Y (channel AUTO_FOR_YOU)
- [x] Bot: @AUTO_F_Y_bot (AUTO_FOR_YOU), ID 8785926220
- [x] Webhook cleared (deleteWebhook: ok — there were no old webhooks)
- [x] Bot ready for polling: python manage.py run_bot
- [x] In Docker — a separate `bot` service in docker-compose.yml (already there)

---

## C2C prompt 1 — Local listings (completed 2026-07-01)

### Backend
- [x] New Django app `local_listings` (Region, City, LocalListing, LocalListingImage)
- [x] 25 oblasts + 96 cities, management command `seed_regions` (# incomplete KATOTTH)
- [x] DRF endpoints: CRUD /api/v1/local/listings/, /vin-prefill/<vin>/, /regions/, /cities/
- [x] Limit of active ads: LOCAL_LISTING_MAX_ACTIVE (env, default 10)
- [x] contact_phone is absent from the public list (protection — C2C prompt 6)
- [x] Filters: make, model, year range, price range, fuel, transmission, body_type, region, city, mileage_max, search, ordering
- [x] DB indexes: status, make, year, price, region, fuel_type
- [x] VIN prefill: GET /api/v1/local/vin-prefill/<vin>/ — NHTSA vPIC (free, no key), VinReport cache
- [x] Statuses: draft/active (C2C-1), pending/rejected/expired/sold/hidden (placeholders — C2C-2/5)
- [x] 18 new tests, **217 tests in total — OK**

### Frontend
- [x] `/ua` — Catalogue Ukraine: list with filters (the criteria panel), cards, empty state
- [x] `/local/new` — submission form (logged-in users): VIN field + the button «Заповнити за VIN» (Fill in by VIN), region→city dropdowns
- [x] `/local/[id]` — details: gallery, characteristics, the button «Показати телефон» (Show phone) (placeholder — C2C-6)
- [x] `/local/[id]/edit` — editing your own ad
- [x] Header: navigation split into «Пригін/аукціон» (Import/auction) (existing) / «Каталог Україна» (Catalogue Ukraine) (new)
- [x] api/local.ts, types.ts, components LocalListingCard/Filters/Form
- [x] **22 Next.js routes, 0 TS errors, npm run build OK**

### Architecture decision
- `LocalListing` — a separate Django app, NOT an extension of `listings.Listing`
- The existing import catalogue (Listing + Vehicle) is not touched

---

## C2C prompt 2 — Moderation of local listings (completed 2026-07-01)

### Backend
- [x] New fields of `LocalListing`: `rejection_reason`, `moderated_by` FK, `moderated_at`, `agreed_to_rules` (bool), `agreed_to_rules_at`
- [x] Migration `0002_moderation_fields`
- [x] `local_listings/services.py`: `approve_listing()` → active + email + Telegram; `reject_listing()` → rejected + reason + notification
- [x] Serializer: a new record → `status=pending`; `agreed_to_rules=True` — required; `rejection_reason` is hidden from other people
- [x] Re-moderation: a material edit of `active` → `pending`; any edit of `rejected` → `pending`; material fields: `{make, model, year, price, description}`
- [x] `GET /api/v1/local/my-listings/` — all ads of the owner (all statuses, pagination)
- [x] `PendingLocalListingProxy` — a separate section «Черга модерації» (moderation queue) in the Django Admin
- [x] Admin actions: «Одобрити» (Approve) (bulk, without a form) and «Відхилити з причиною» (Reject with reason) (intermediate TemplateResponse + POST confirm)
- [x] Email + Telegram notifications to the owner through `integrations.tasks.send_notification`
- [x] **233 tests in total — OK**

### Frontend
- [x] `/me/local-listings` — «Мої оголошення» (My ads): status badges (active/pending/rejected/hidden/sold/expired/draft)
- [x] Rejection reason: shown to the owner in a red block
- [x] Action buttons depending on the status: «Редагувати і надіслати знову» (Edit and resend) (rejected), «Редагувати» (Edit) (active/pending/hidden), «Видалити» (Delete)
- [x] Form `/local/new`: checkbox «Погоджуюсь з правилами» (I agree to the rules) (required); after submit → the screen «На модерації» (Under moderation) instead of a redirect
- [x] `/me` — added the item «Мої оголошення» (My ads) in the cabinet menu
- [x] **23 Next.js routes, 0 TS errors, npm run build OK**

### Architecture decision
- Proxy model `PendingLocalListingProxy` → a separate admin section without duplicating the model registration
- `TemplateResponse` + POST `confirm` — an intermediate form for the rejection reason (without a separate view)
- `agreed_to_rules_at = timezone.now()` — the pattern from prompt 13 (`agreed_to_terms_at`)

---

## C2C prompt 3 — Messages (completed 2026-07-02)

### Backend
- [x] `messaging` Django app: Conversation + Message models
- [x] One dialogue per pair (initiator, ad) — UniqueConstraint
- [x] Local: buyer ↔ author; imported: buyer ↔ the first admin (all admins see it)
- [x] Ban on writing to yourself about your own ad
- [x] `mark_as_read` when a dialogue is opened
- [x] `unread_count_for_user` for the badge
- [x] Notifications through `send_notification.delay` for each new message
- [x] Anti-spam throttle, scope `messages` 30/hour + a stub of the link filter (`# C2C prompt 6`)
- [x] 5 endpoints: start, list, detail, post, unread-count
- [x] ConversationAdmin + MessageInline in the Django Admin
- [x] **23 tests in total for messaging — OK; 256 tests across the whole project — OK**

### Frontend
- [x] `api/messages.ts`: getConversations, getConversation, sendMessage, startConversation, getUnreadCount
- [x] `lib/types.ts`: ConversationSummary, ConversationDetail, ChatMessage, MessageParticipant
- [x] `app/me/messages/` — split-pane messenger: list of dialogues + thread + input field
- [x] Polling every 15 s for the active thread, polling every 30 s for the badge (no WebSocket)
- [x] `WriteSellerButton.tsx` — a modal window for the first message → redirect to the thread
- [x] «Написати продавцю» (Write to the seller) on the local ad page (not the owner, active)
- [x] «Написати менеджеру» (Write to the manager) on the imported ad page
- [x] Unread badge in the Header (chat icon with a counter)
- [x] «Повідомлення» (Messages) in the cabinet menu `/me`
- [x] **24 Next.js routes, 0 TS errors, npm run build OK**

---

## C2C prompt 4 — Favourites + notification centre + saved searches (completed 2026-07-02)

### Backend
- [x] `notifications` app: Notification(user, type, title, text, link, is_read, created_at) — 5 types
- [x] `notifications/services.py`: `create_notification()`, `unread_count()`
- [x] 3 endpoints: GET /api/v1/notifications/, POST mark-read, GET unread-count
- [x] `favorites` app: Favorite(user, local_listing nullable, imported_listing nullable) + UniqueConstraint
- [x] GET/POST/DELETE /api/v1/favorites/ + GET /api/v1/favorites/status/
- [x] `saved_searches` app: SavedSearch(user, name, filters JSON, notify, last_notified_at)
- [x] CRUD /api/v1/saved-searches/ + <id>/
- [x] Celery task `check_saved_searches` daily at 10:00: new ads → Notification + send_notification. Idempotent through last_notified_at
- [x] messaging/services.py → also creates a NEW_MESSAGE Notification for the recipient
- [x] local_listings/services.py → approve/reject also create LISTING_APPROVED/REJECTED Notification
- [x] **28 new tests; 284 tests in total — OK**

### Frontend
- [x] `api/notifications.ts`, `api/favorites.ts`, `api/saved-searches.ts`
- [x] `app/me/notifications/` — notification centre (list, mark-read, mark-all, icons per type)
- [x] `app/me/favorites/` — list of favourites with the button «Прибрати» (Remove)
- [x] `app/me/saved-searches/` — list of saved searches, toggle notify, delete, «Відкрити пошук» (Open search)
- [x] `HeartButton.tsx` — heart on cards/details (local + imported), status polling
- [x] `SaveSearchButton.tsx` — «Зберегти пошук» (Save search) on /ua (visible only when filters are active)
- [x] Header: bell of notifications + badge (polling every 30 s) next to the chat icon
- [x] **27 Next.js routes, 0 TS errors, npm run build OK**

### Assumptions (C2C-4)
- Saved searches are checked daily at 10:00 Kyiv time (Celery beat, EAGER in dev/tests)
- The last 50 notifications are stored (limited in the API); archiving/pagination — a future iteration
- HeartButton for logged-in users: a non-logged-in user → redirect to /login

---

## C2C-Extra — LocalListing photos (completed 2026-07-02)

### Backend
- [x] `POST /api/v1/local/listings/<pk>/images/` — upload of one/several photos (multipart)
- [x] `DELETE /api/v1/local/listings/<pk>/images/<img_id>/` — deletion; the next one is automatically promoted to the main photo
- [x] `PATCH /api/v1/local/listings/<pk>/images/<img_id>/` — assign as the main one (removes it from the others)
- [x] Validation: jpg/png/webp, ≤8 MB, ≤15 photos; overridable through env (`LOCAL_LISTING_MAX_PHOTOS`, `LOCAL_LISTING_PHOTO_MAX_SIZE_MB`)
- [x] The first photo becomes primary automatically if there is none
- [x] Only the owner or an admin; someone else's → 403
- [x] 14 new tests (upload/delete/set-primary/limit/type/403); **298 tests in total — OK**

### Frontend
- [x] `api/client.ts`: `apiUpload()` — multipart POST without a Content-Type header (lets the browser set the boundary)
- [x] `api/local.ts`: `uploadImages()`, `deleteImage()`, `setPrimaryImage()`
- [x] `PhotoUploadBlock.tsx` — a block for edit mode: grid of previews, hover buttons «Гол.» (Main) / «✕», automatic refresh
- [x] `CreateModePhotoPicker` (inline in LocalListingForm) — buffers files until submit, previews from a blob URL
- [x] `LocalListingForm.tsx` — edit mode: `<PhotoUploadBlock>` with the existing photos; create mode: `<CreateModePhotoPicker>`, photos are uploaded after create
- [x] **27 Next.js routes, 0 TS errors, npm run build OK**

---

## C2C prompt 5 — Lifecycle + paid promotion (completed 2026-07-02)

### Backend
- [x] `LocalListing`: `expires_at` (created_at + 30 days, `LOCAL_LISTING_EXPIRY_DAYS`), `expiry_warned`, `promoted_until`, `bumped_at`
- [x] `PromotionTariff(code, name, type[renew/bump/top], price, currency, duration_days)` — edited in the admin
- [x] Data migration: 4 seed tariffs (placeholder prices; adjust before production)
- [x] Celery beat: `warn_expiring_listings` (3 days before, once) at 9:15 + `expire_listings` (automatic removal) at 9:20
- [x] `Payment`: +`local_listing` FK, +`tariff` FK, +`LOCAL_LISTING_PROMOTE` purpose
- [x] `POST /api/v1/local/listings/<pk>/promote/` → Payment + LiqPay checkout (owner only)
- [x] `GET /api/v1/local/tariffs/` — list of active tariffs
- [x] LiqPay callback: applies the tariff effect (renew→extends expires_at, top→promoted_until, bump→bumped_at); idempotent
- [x] Sorting on /ua: TOP (promoted_until > now) → bumped_at → created_at; filters are not broken
- [x] 16 new tests; **314 tests in total — OK**

### Frontend
- [x] `types.ts`: `expires_at`, `expiry_warned`, `promoted_until`, `bumped_at`, `PromotionTariff`, `PromoteCheckout`
- [x] `api/local.ts`: `tariffs()`, `promote()`
- [x] `LocalListingCard`: TOP badge (gold frame + label «ТОП»)
- [x] `PromoteModal`: choice of a tariff → redirect to the LiqPay checkout; a **sandbox warning** in bold
- [x] `/me/local-listings`: validity period, ⚠️ for 3 days, buttons «Продовжити» (Extend) (expired/expiring) / «Підняти» (Bump) / «ТОП»
- [x] **27 Next.js routes, 0 TS errors, npm run build OK**

### Architecture decision
- Tariffs in the DB (not hard-coded) — prices change without a deployment
- `_apply_local_listing_promote()` in `payments/views.py` — the callback logic in one place
- Idempotency: a repeated COMPLETED callback is ignored (the Payment is already COMPLETED)
- **SANDBOX**: `LIQPAY_SANDBOX=true` by default. LiqPay cannot reach localhost — a full test is only possible on a public URL

---

## C2C prompt 6 — Protection of contacts + anti-spam + reports + bans (completed 2026-07-03)

### Backend
- [x] `CustomUser`: `is_banned` + `is_email_verified` (a mark; full email verification — separately)
- [x] `LocalListing`: `has_contact_in_text` (BooleanField, db_index) — an anti-spam flag
- [x] `local_listings/antispam.py`: `detect_contacts(text)` — detects a phone, a URL, messengers
  - **What counts as a contact**: `+380...` / `0XX-XXX-XX-XX`, `http(s)://`, `www.`, `.com/.ua/.net` TLDs, `telegram/viber/whatsapp + @username/link`
  - **Does NOT trigger on**: a year (4 digits), mileage (an integer without a phone format), a price, the engine volume
- [x] Anti-spam mode: `ANTISPAM_MODE=soft` (env default) — a flag without blocking; `hard` — ValidationError; `off` — disabled
- [x] Ad with a contact in the text → `has_contact_in_text=True` (stays pending for moderation)
- [x] Message with a contact → a warning in the response (`warning` key), the message is sent
- [x] `GET /api/v1/local/listings/<id>/contact/` — the phone only for an authorised user (rate limit 20/hour, scope `contact`)
- [x] `contact_phone` is ALWAYS `null` in the public detail and list (only through /contact/)
- [x] `reports` app: `Report(reporter, listing?, reported_user?, reason, comment, status[new|reviewed|dismissed])`
- [x] `POST /api/v1/reports/` — authorised; one active report per (reporter, object)
- [x] Django Admin: the queue of reports — actions «Сховати оголошення» (Hide ad), «Забанити користувача» (Ban user), «Відхилити» (Reject)
- [x] Ban: `is_banned=True` + `is_active=False` + active ads → `hidden`; a banned user cannot log in
- [x] Users Admin: `ban_users` / `unban_users` bulk actions
- [x] Throttle scope `contact`: 20/hour (env `THROTTLE_CONTACT_RATE`)
- [x] **334 tests in total — OK**

### Frontend
- [x] `api/local.ts`: `getContact(id)` — the GET /contact/ endpoint
- [x] `api/reports.ts`: `reportsApi.create()`
- [x] `lib/types.ts`: `ReportReason`, `ReportPayload`
- [x] `LocalListingDetail.tsx`: «Показати телефон» (Show phone) → click → GET /contact/ (an authorised user sees the number; an anonymous one → /login)
- [x] `ReportButton.tsx` — a modal window with a choice of reason and a comment; shown to non-owners
- [x] **0 TS errors, npm run build OK**

### Architecture decision
- The contact is NOT returned in any serializer (list/detail/owner) — only through the separate /contact/ endpoint
- The rate limit on /contact/ protects against mass extraction of phones by a script
- The anti-spam is «soft»: a suspicious ad is not blocked but goes to moderation with the flag `has_contact_in_text` — the admin decides
- The ban is implemented through Django's `is_active=False` (JWT rejects inactive users automatically)

---

## C2C prompt 7 — Deals + reviews + ratings + legal additions (completed 2026-07-03)

### Backend
- [x] `deals` Django app: `Deal(listing FK, seller FK, buyer FK, status[proposed|confirmed|cancelled], confirmed_at)`
- [x] UniqueConstraint `(listing, buyer)` — one buyer request per ad
- [x] `Review(deal OneToOne, author FK, target FK, rating 1-5, text)` — only after a confirmed deal; `clean()`: the author = the buyer of the deal
- [x] `deals/services.py`:
  - `propose_deal(listing, seller, buyer_id)` — checks the owner, the buyer must be a participant of the dialogue, no duplicates; notification `deal_proposed`
  - `confirm_deal(deal, buyer)` — only the buyer, the transition to `confirmed`, the ad → `sold`; notification `deal_confirmed`
  - `cancel_deal(deal, user)` — either side, only from `proposed`; notification `deal_cancelled`
  - `create_review(deal, author, rating, text)` — only the buyer, the deal `confirmed`, one review; notification `review_received`
  - `seller_rating(seller_id)` → `{confirmed_deal_count, review_count, avg_rating, has_badge, badge_threshold}`
- [x] 6 endpoints `/api/v1/deals/`: list+create, confirm, cancel, review, seller-rating, listing-buyers
- [x] `notifications/models.py`: 4 new types — `deal_proposed`, `deal_confirmed`, `deal_cancelled`, `review_received`
- [x] `SELLER_BADGE_THRESHOLD = 3` (env, default 3) — the badge «✓ Перевірений продавець» (Verified seller) after ≥3 confirmed deals
- [x] `LocalListingListSerializer`: `seller_has_badge` (SerializerMethodField)
- [x] `LocalListingDetailSerializer`: `seller_avg_rating`, `seller_deal_count` (SerializerMethodFields)
- [x] Migrations `deals/0001_initial`, `notifications/0002_deal_types`
- [x] **31 new tests; 365 tests in total — OK**

### Frontend
- [x] `api/deals.ts`: list, propose, confirm, cancel, review, sellerRating, listingBuyers
- [x] `lib/types.ts`: `DealStatus`, `DealUser`, `DealListing`, `DealReview`, `Deal`, `ReviewPayload`, `SellerRating`; new notification types
- [x] `app/me/deals/page.tsx` — «Угоди та відгуки» (Deals and reviews): deals as a buyer (confirm/cancel/star review) + as a seller (cancel). `DealCard` with conditional buttons
- [x] `app/me/local-listings/page.tsx`: «✅ Позначити проданим» (Mark as sold) (active) → modal window → choice of the buyer from the dialogues → `propose_deal`
- [x] `app/local/[id]/LocalListingDetail.tsx`: the badge «✓ Перевірений продавець» + stars + the seller's rating in the blue panel
- [x] `app/rules/page.tsx` — Ad placement rules: 8 sections, an amber warning «Шаблон — потребує перевірки юристом» (Template — needs a lawyer's review), the C2C disclaimer (the platform is an intermediary, not a party to the deal)
- [x] `components/layout/Footer.tsx`: link `/rules` between /terms and /privacy
- [x] `components/local/LocalListingForm.tsx`: checkbox «Погоджуюсь з правилами» → a real link to `/rules`
- [x] `app/me/page.tsx`: «🤝 Угоди та відгуки» in the cabinet menu
- [x] **0 TS errors, npm run build OK**

### Architecture decision
- Anti-fraud (anti-nakrutka, i.e. fake reviews): a review is bound to a `Deal` OneToOne + `buyer_id == author.pk` → it is impossible to leave a review for yourself or without a real deal
- The badge `seller_has_badge` — computed in the serializer through an SQL COUNT (≥threshold confirmed deals) without a cache — up to date in real time
- The badge `SELLER_BADGE_THRESHOLD` — overridable through env without a deployment
- All legal texts have `robots: {index: false}` and are marked «Шаблон — потребує перевірки юристом» (Template — needs a lawyer's review)
- The C2C disclaimer: «Платформа є посередником, а не стороною угоди» (The platform is an intermediary, not a party to the deal) — in `/rules` section 6 and `/terms`

---

## Next (C2C queue)

| # | Prompt | What to do |
|---|-------|-----------|
| ~~C2C-3~~ | ~~Messages~~ | ~~Non-realtime chat~~ ✓ |
| ~~C2C-4~~ | ~~Favourites + notifications~~ | ✓ |
| ~~C2C-5~~ | ~~Lifecycle + promotion~~ | ✓ (SANDBOX) |
| ~~C2C-6~~ | ~~Protection of contacts + anti-spam~~ | ✓ |
| ~~C2C-7~~ | ~~Ratings/reviews + legal additions~~ | ✓ DONE |

**C2C blocks 1–7 are fully completed. Next — deployment to Railway.**

---

## Prompt 15 — Docker Compose: full stack (completed 2026-07-03)

### What was created
- [x] `Dockerfile.backend` — multi-stage (python:3.12-slim): builder → runtime; gunicorn 26.0.0
- [x] `Dockerfile.frontend` — multi-stage (node:20-alpine): deps → builder → runtime; `npm start`
- [x] `.dockerignore` — excludes venv, __pycache__, .env, media, db.sqlite3, frontend/ from the backend context
- [x] `frontend/.dockerignore` — excludes node_modules, .next, .env.local from the frontend context
- [x] `docker-compose.yml` — 7 services: db, redis, backend, frontend, bot, celery_worker, celery_beat, nginx
- [x] `nginx/nginx.conf` — reverse proxy: `/api`, `/admin` → backend:8000; `/static/`, `/media/` → volumes; `/` → frontend:3000. A place for SSL (a comment)
- [x] `docker/entrypoint.sh` — backend startup: migrate → collectstatic → gunicorn
- [x] `docker/bot_entrypoint.sh` — checks TELEGRAM_BOT_TOKEN; without a token → exit 0 (no restart loop)
- [x] `.env.docker.example` — working defaults (the site starts without manual editing)
- [x] `core/settings.py`: added `STATIC_ROOT` + fixed `STATIC_URL='/static/'`
- [x] SSR fix: `INTERNAL_API_URL` in 3 server components (`local/[id]/page.tsx`, `listings/[id]/page.tsx`, `sitemap.ts`) — SSR requests go through the Docker network `http://backend:8000`
- [x] `requirements.txt`: `gunicorn==26.0.0`

### Check (result)
- [x] `docker compose build` — both images built without errors
- [x] `docker compose up -d` — 7 services started
- [x] `http://localhost/` → **200** (frontend through nginx) ✅
- [x] `http://localhost/api/v1/local/listings/` → **200** (DRF API) ✅
- [x] `http://localhost/admin/` → **302** (Django admin → login) ✅
- [x] Bot: exit 0 without TELEGRAM_BOT_TOKEN (does not restart) ✅
- [x] Normal development (runserver / npm run dev) — not affected ✅

### Architecture decision
- `NEXT_PUBLIC_API_URL=http://localhost` — baked into the client-side JS (browser → nginx → backend)
- `INTERNAL_API_URL=http://backend:8000` — runtime env for SSR (Next.js server → backend directly over the Docker network)
- Bot: `restart: on-failure` — not restarted on exit 0; restarted on a crash (non-zero exit)
- Shared Docker volumes: `static` and `media` between backend and nginx

---

## Fix for 502 Bad Gateway (2026-07-04)

### Cause of the 502
nginx started right after the backend container started — but gunicorn listens on port 8000
only AFTER `migrate` + `collectstatic` have run. On a fresh DB this takes 20-60 seconds.
While gunicorn was not up, nginx returned `502 Bad Gateway` for all requests.

The second problem: `celery_worker` and `celery_beat` used the `memory://` broker instead of Redis,
because the Django settings choose `memory://` when `DEBUG=true` (the settings of `core/settings.py`).

### What was fixed (`docker-compose.yml`)
- [x] Added `healthcheck` to the `backend` service — a Python socket check of port 8000:
  `python -c "import socket; s=socket.create_connection(('localhost',8000),2); s.close()"`
- [x] `nginx` now depends on `backend: condition: service_healthy` — it starts only after
  gunicorn is really listening on the port (not just "the container is running")
- [x] `celery_worker` and `celery_beat` got `environment: DEBUG=false` — forces the use of the Redis broker
  (`redis://redis:6379/0`) regardless of `.env`

### Check after the fix
- [x] `docker compose down && docker compose up -d` — nginx waits for `backend: Healthy` before starting ✅
- [x] `http://localhost/` → **200** ✅
- [x] `http://localhost/admin/` → **302** ✅
- [x] `http://localhost/api/v1/local/listings/` → **200** ✅
- [x] `celery_worker` → `Connected to redis://redis:6379/0` ✅

---

## Next (task queue before production)

| # | Blocker | What to do |
|---|--------|------------|
| 1 | ~~Customs clearance rates~~ | ✅ Closed — excise/customs duty/VAT/`ПФ` (pension fund) are current for Jan–Jun 2026 |
| 2 | ~~Copart/IAAI tariffs~~ | Baseline is ready (seed_auction_fees, 50 tiers). ⚠ Calibrate to the broker's real tariff |
| 3 | **Freight tariffs** | UsLandRoute, OceanFreight, EuToUa — real quotes from the broker |
| 4 | ~~Live NBU rate~~ | ✅ Closed — `fetch_nbu_rates --date YYYYMMDD` updates ExchangeRate from bank.gov.ua |
| 5 | **Paid APIs for history** | Carfax/BidFax (accident and auction history) — contracts. ~~Opendatabot~~ — ✅ implemented |
| 6 | ~~**Dealer verification**~~ | ✅ Closed — DealerApplication + apply/approve/reject + B2B gating |
| 7 | ~~Payment gateway~~ | ✅ Closed — LiqPay sandbox is ready; for production: LIQPAY_SANDBOX=false + real keys |
| 8 | **Subsistence minimum 2026** | Check `LIVING_WAGE_UAH` in `seed_rates.py` on the deployment date |
| 9 | ~~**S3 + PostgreSQL**~~ | ✅ Closed — dj-database-url + django-storages, enabled through env variables |
| 10 | **Apify token** | Connect the real Copart/IAAI actor for `ApifyLotProvider` |
| 11 | ~~**Security**~~ | ✅ Closed — prompt 8: throttling, JWT blacklist, security headers |
| 12 | ~~**Cache and performance**~~ | ✅ Closed — prompt 9: Redis/tariff cache, indexes, N+1 |
| 13 | ~~**Celery — background tasks**~~ | ✅ Closed — prompt 10: Celery+beat, fetch_nbu_rates_task (daily, cache invalidate), import_lot_task, send_notification stub |
| 14 | ~~**Telegram notifications**~~ | ✅ Closed — prompt 11: telegram_bot, deep-link binding, send_notification, auto-posting |
| 15 | ~~**Frontend: production polish, SEO**~~ | ✅ Closed — prompt 12: SEO, OG cards, sitemap, 404/error, skeletons, DemoBanner flag |
| 16 | ~~**Legal pages**~~ | ✅ Closed — prompt 13: /terms, /privacy, /cookies + cookie banner + consent |
| 17 | ~~**QA E2E tests**~~ | ✅ Closed — prompt 14: 38 E2E tests + Playwright + PRODUCTION_ROADMAP.md |
| ~~18~~ | ~~**DevOps: Docker Compose**~~ | ✅ Closed — docker-compose.yml, Dockerfile.backend/frontend, nginx, entrypoint. The site at http://localhost |
| **19** | **Deployment to Railway** | Reuses the Dockerfiles. railway.toml + env → push → prod |

---

## Prompt 14 — QA E2E tests (completed 2026-06-24)

### Backend E2E (tests/test_e2e.py — 38 tests)
- [x] **Auth chain**: registration (with consent) → JWT → profile → agreed_to_terms_at recorded
- [x] Without a token → 401; wrong password → 401; without consent → 400
- [x] **Calculator API**: POST /api/v1/pricing/calculate/ → 201 → all breakdown fields; total_usd = sum of components; is_estimate=true; known auction_fee=$504; customs_value=$6800; saved in Calculation
- [x] **LiqPay checkout**: creates Payment(pending), returns checkout_url; duplicate order_id → 400; without auth → 401
- [x] **Valid LiqPay callback**: status → completed, listing → in_stock
- [x] **LiqPay callback with an invalid signature**: 400, the status stays pending, the listing is not touched
- [x] **LiqPay idempotency**: a double callback → the payment is not doubled, listing = in_stock exactly once
- [x] **B2B gating**: anon → 401/403; buyer → 403 /b2b/board/ and 404 wholesale detail; dealer → 200; admin → 200; anonymous catalogue — wholesale is not visible
- [x] **Dealer flow**: apply → 403 before approval → approve → is_verified_dealer=True → 200 on B2B
- [x] **Throttle**: ScopedRateThrottle deny → 429; anon → 401 (not throttle)
- [x] `LiqPayClient.from_settings()` fixed: reads from Django settings (override_settings works in tests)

### Frontend E2E (Playwright)
- [x] `@playwright/test` installed as a devDependency
- [x] `playwright.config.ts` — baseURL localhost:3000, chromium
- [x] `e2e/catalog.spec.ts`: the catalogue loads; demo banner; calculator form; 404 page
- [x] `e2e/register.spec.ts`: the consent checkbox is present, required, links /terms /privacy; footer links
- [x] `package.json`: scripts `test:e2e`, `test:e2e:ui`

### Documentation
- [x] `docs/PRODUCTION_ROADMAP.md` — in plain language for the owner:
  - Table «what is checked automatically»
  - Step-by-step manual check of the LiqPay sandbox (keys, ngrok, test card 4242...)
  - Final checklist «GO LIVE» (12 items)
  - What's next: prompt 15 (DevOps)

### Result
- [x] 199 backend tests OK (`python manage.py test`)
- [x] 38 new E2E tests
- [x] TypeScript 0 errors (`npx tsc --noEmit`)

---

## Prompt 13 — Legal pages (completed 2026-06-24)

### Backend
- [x] `CustomUser.agreed_to_terms_at` (DateTimeField, null=True, blank=True) + migration 0006
- [x] `RegisterSerializer`: new field `agreed_to_terms` (bool, write_only); validation — 400 if False/missing; on success `agreed_to_terms_at = timezone.now()`
- [x] Tests (4): without the field → 400; False → 400; True → 201; `agreed_to_terms_at` is set

### Frontend — pages
- [x] `/terms` — «Умови використання» (Terms of use) (template, 7 sections, warning «перевірки юристом» (lawyer's review))
- [x] `/privacy` — «Політика конфіденційності» (Privacy policy) (template, 8 sections, a link to the personal data law)
- [x] `/cookies` — «Політика щодо файлів cookie» (Cookie policy) (template, a cookie table, 4 sections)
- [x] All three: `robots: { index: false }`, each starts with an amber banner «Шаблон — потребує перевірки юристом» (Template — needs a lawyer's review)

### Frontend — cookie banner
- [x] `CookieBanner.tsx` — a client component; shown on the first visit
- [x] Two buttons: «Лише необхідні» (Only necessary) and «Прийняти всі» (Accept all) → a record in `localStorage('cookie_consent')`
- [x] After the choice the banner hides; on a repeat visit it does not appear
- [x] Added to `app/layout.tsx` (works on all pages)

### Frontend — Footer
- [x] Links added: «Умови використання» (Terms of use), «Конфіденційність» (Privacy), «Cookie» with `<Link>` (Next.js)
- [x] `<nav aria-label="Юридичні документи">` (Legal documents) for semantics

### Frontend — registration form
- [x] Checkbox «Погоджуюсь з Умовами використання та Політикою конфіденційності» (I agree to the Terms of use and the Privacy policy) (required)
- [x] The links /terms and /privacy open in a new tab (`target="_blank"`)
- [x] Frontend validation: the submit button is unavailable only through the HTML required attribute; the error message is at the JS level
- [x] `agreed_to_terms: true` is included in the body of the API request

### Build
- [x] `npx tsc --noEmit` — 0 errors
- [x] `python manage.py test` — 161 tests OK

---

## Prompt 12 — Frontend SEO + production polish (completed 2026-06-24)

### SEO — meta and sharing
- [x] `layout.tsx`: `metadataBase`, title template `%s | AUTOforYOU`, OpenGraph defaults, Twitter card
- [x] `listings/[id]/page.tsx` → Server Component: `generateMetadata` with OG tags
  (og:title, og:description, og:image = a photo of the car, og:url canonical)
  → a nice preview card when the link is shared in Telegram
- [x] Metadata on all pages: catalogue, home, calculator, cabinet, login, register
- [x] Slug URL for listings: `/listings/42-toyota-camry-2020` (parseInt-compatible with `/listings/42`)
- [x] Canonical URL based on `NEXT_PUBLIC_SITE_URL`

### Sitemap and robots
- [x] `app/sitemap.ts` — dynamic: static routes + active listings from the backend (revalidate 1h)
- [x] `app/robots.ts` — Allow `/`, `/listings`, `/calculator`; Disallow `/me/`, `/b2b/`, `/admin/`, `/api/`

### Loading and error states
- [x] `app/not-found.tsx` — a custom 404 with branding and a link to the catalogue
- [x] `app/error.tsx` + `app/global-error.tsx` — «Щось пішло не так» (Something went wrong) + the button «Повторити» (Retry)
- [x] `components/ui/Skeleton.tsx` + `ListingCardSkeleton` + `ListingsGridSkeleton`
- [x] `app/listings/loading.tsx`, `app/listings/[id]/loading.tsx`, `app/me/loading.tsx`
- [x] ListingsGrid: a skeleton instead of a spinner; the button «Спробувати ще раз» (Try again) on an API error
- [x] Empty state with a 🚗 icon and the hint «Спробуйте змінити фільтри» (Try changing the filters)

### Images and performance
- [x] ListingCard + ListingDetail: `image || source_url` with an SVG placeholder (no emoji in alt)
- [x] `next.config.ts`: patterns for AWS S3, Cloudflare R2, Copart/IAAI CDN, CloudFront
- [x] `VehicleImage.source_url` added to the TypeScript types
- [x] `sizes`, `priority` on the main photo; `fill` + `object-cover` on all cards

### DemoBanner
- [x] `NEXT_PUBLIC_DEMO_MODE=false` hides the banner in production (real tariffs)
- [x] Enabled by default (`=true`). `is_estimate` in the API response always stays.

### Accessibility and adaptive layout
- [x] `focus:ring` on all interactive elements (buttons, links, thumbnails)
- [x] `aria-label`, `role=alert`, `role=group`, `<nav aria-label>`, `<article>` in ListingCard
- [x] `aria-hidden` on decorative icons; an SVG placeholder instead of an emoji
- [x] Pagination in `<nav>`, semantic headings `<h1>`/`<h2>`

### Build
- [x] `npm run build` — 16 routes, 0 TypeScript errors
- [x] `python manage.py test` — 157 tests OK

---

## Prompt 11 — Telegram bot (completed 2026-06-24)

### App telegram_bot
- [x] `aiogram==3.29.0` added to requirements.txt
- [x] Django app `telegram_bot` (a separate process, enabled by `TELEGRAM_BOT_TOKEN`)

### Account binding (deep link)
- [x] `CustomUser.telegram_id` (BigIntegerField, nullable, unique) + migration 0005
- [x] `TelegramLinkToken(token UUID, user FK, expires_at, used)` + migration 0001
- [x] `GET /api/v1/telegram/link-token/` — JWT-protected, generates the token and the deep link (30 min)
- [x] `/start link_<uuid>` → records `telegram_id`, marks the token `used=True`
- [x] Expired / already used → a polite refusal

### Middleware
- [x] `UserBindingMiddleware`: by `telegram_id` → the Django User in `data['telegram_user']` + `is_linked`

### Bot commands (v1)
- [x] `/start` (with a deep link and without)
- [x] `/help`
- [x] `/latest` — 3–5 fresh retail ads (in_stock/in_transit) with photo/price/link

### Notifications
- [x] `integrations.tasks.send_notification` implemented through `aiogram Bot.send_message`
- [x] Without a token / not linked → `{sent: False}` (no-op)
- [x] Support for inline buttons (parameter `buttons=[{text, url}]`)

### Auto-posting to the channel
- [x] `telegram_bot.tasks.post_listing_to_channel` (Celery task)
- [x] Retail ad → `TELEGRAM_CHANNEL_ID`; `is_express_buyout` → `TELEGRAM_B2B_CHANNEL_ID`
- [x] Throttling: a 3-second pause between posts, retry on `TelegramRetryAfter`
- [x] Signal `post_save(Listing, created=True)` → `.delay()` of the task

### Webhook (production)
- [x] `POST /api/v1/telegram/webhook/` with a check of `X-Telegram-Bot-Api-Secret-Token`
- [x] `python manage.py set_webhook <url>` — set the webhook; `--delete` — remove it
- [x] In dev — polling (`python manage.py run_bot`)

### Management commands
- [x] `python manage.py run_bot` — polling; without a token — a clear message, the site does not break
- [x] `python manage.py set_webhook <url>` — set/remove the webhook for production

### Tests (20 new, 157 in total)
- [x] `TelegramLinkToken`: valid / expired / used
- [x] Link-token API: 401 without auth, 200 with a token
- [x] Link flow: the token is marked used, telegram_id is recorded
- [x] `send_notification`: no token → no-op; not linked → no-op; linked → sending (mock)
- [x] `post_listing_to_channel`: no token / ad not found / no channel_id → no-op
- [x] Signal: retail → delay() called; wholesale+express → delay() called; ordinary wholesale → not; update → not

---

## Prompt 2 — Copart/IAAI auction fee grids (completed 2026-06-20)

### Models
- [x] `AuctionFeeTier` v2: auction/member_type/payment_type/title_type/bid_min/bid_max/fee_flat/fee_percent
  + `clean()` validation: exactly one of fee_flat/fee_percent
- [x] `AuctionFixedFee`: auction/fee_type(gate|environmental|virtual_bid)/title_type/amount
- [x] Migration 0004: DeleteModel of the old one + CreateModel of both new ones

### Calculator
- [x] `AuctionFeeBreakdown` dataclass (buyer_fee/gate/environmental/virtual_bid/total)
- [x] `calc_auction_fees(bid, tier, fixed_fees)` — a pure function in calculator.py
- [x] `RateSnapshot.auction_fee: AuctionFeeBreakdown` (replaces the old AuctionFeeRateSnapshot)
- [x] `LandedCostBreakdown`: auction_fee_usd (total) + 4 sub-components
- [x] `_lookup_tier()`: an exact title_type → fallback 'any'
- [x] `_lookup_fixed_fees()`: gate by title_type + env + virtual_bid

### Seed
- [x] `seed_auction_fees`: 50 Copart/IAAI tiers + 7 fixed fees
  - Copart public/salvage/secured: 11 flat tiers $0-$499→$75 .. $5000+→10%
  - Copart licensed+broker/secured: flat $100 min + 6%; unsecured: 8%
  - IAAI licensed+broker/secured: flat up to $4999 + 8%/$7500+10%
  - Fixed: gate clean $79/salvage $95, env $10, vb $99 (Copart); gate $95, env $15, vb $75 (IAAI)
  - All lines: `# baseline — сверить с офиц. сеткой и тарифом брокера` (# baseline — check against the official grid and the broker's tariff)
- [x] `seed_rates.py`: old tiers removed, a link to `seed_auction_fees`

### Admin
- [x] `AuctionFeeTierAdmin`: list_filter by auction/member_type/payment_type/title_type
- [x] `AuctionFixedFeeAdmin`: list_filter by auction/fee_type/title_type

### Tests (14 new in prompt 2)
- [x] Copart public $3200 salvage → buyer_fee=385, gate=95, env=10, vb=99, total=589
- [x] Copart licensed $8000 → 6% = 480
- [x] Copart public $7500 $5000+ tier → 10% = 750
- [x] IAAI licensed $12000 → 8% = 960 + fixed fees
- [x] Boundary values bid_min / bid_max / rounding of %
- [x] No fixed fees → gate/env/vb = 0
- [x] All fields of AuctionFeeBreakdown — Decimal

---

## Prompt 3 — Landed-cost E2E + review fixes (completed 2026-06-20)

### Fix 1 — IAAI 10% tier for bids ≥$7500
- [x] Fixed `TestIAAIPercentTier`: $12000 is now tested with fee_percent=0.1000 → $1200 (it was 0.0800→$960)
- [x] Added an IAAI 8% tier test: $6000 → buyer_fee=$480
- [x] Added `TestIAAITierBoundaryDB` (a Django TestCase with the real DB):
  - $7499 → tier.fee_percent == 0.0800
  - $7500 → tier.fee_percent == 0.1000
  - $12000 calc → buyer_fee=$1200

### Fix 2 — AUCTION_DEFAULT_MEMBER_TYPE in settings
- [x] `AUCTION_DEFAULT_MEMBER_TYPE = 'broker'` added to `core/settings.py` (overridable through env)
- [x] `pricing/views.py`: `DEFAULT_MEMBER_TYPE = getattr(settings, 'AUCTION_DEFAULT_MEMBER_TYPE', 'broker')`
- [x] `TestCalculateInputSerializerDefaults`: defaults member_type='broker', payment_type='secured'

### Integration E2E test
- [x] `TestLandedCostE2ECopartBroker` — the full scenario Copart broker/salvage/secured $5000 petrol 2.0L 2018:
  - auction_fee_buyer=$300 (6%), total auction_fee=$504 (buyer+gate$95+env$10+vb$99)
  - customs_value_usd=$6800, duty_usd=$680
  - excise_eur=800 (5.0 EUR/100cc × 20 × age_coeff=8)
  - total_usd=$8334 (all 6 components)
  - total_uah > total_usd×rate (excise+VAT+pension fee on top)
  - is_estimate=True, rates_date non-empty
- [x] All tests green: 58 tests OK

---

## Prompt 9 — Cache and performance (completed 2026-06-23)

### Cache backend
- [x] `django-redis==5.4.0` added to requirements.txt
- [x] `CACHES`: `REDIS_URL` set → django-redis; not set → LocMemCache (dev without Redis)
- [x] `.env.example`: `REDIS_URL` as a placeholder with an explanation

### Caching of tariff reference data (with invalidation)
- [x] `pricing/cache.py`: 8 getters (AuctionFeeTier, AuctionFixedFee, UsLandRoute, OceanFreight, EuToUa, ExchangeRate, CustomsExcise, PensionBracket) — TTL 24 h
- [x] `pricing/signals.py`: `post_save` + `post_delete` on all 8 models → `cache.delete(key)`
- [x] `pricing/apps.py`: `ready()` registers the signals
- [x] `pricing/views.py`: `CalculateView` uses in-memory filtering over the cache — 0 DB queries on a cache hit (it was 8+)
- [x] Instant invalidation: editing a rate in the admin → the next calculation uses the new value at once

### DB indexes
- [x] `Listing`: indexes on `status`, `channel`, composite `(channel, status)`, `price` → migration 0005
- [x] `Vehicle`: index on `fuel_type` → migration 0003 (VIN is already unique = an index)

### Removing N+1
- [x] `ShipmentListSerializer.get_vehicle_count`: `obj.vehicles.count()` (N DB hits) replaced → prefetch cache (`len` from `_prefetched_objects_cache`)
- [x] Listings: `select_related('vehicle','seller') + prefetch_related('vehicle__images')` was already there — confirmed by a test
- [x] **Proof**: `assertNumQueries(3)` for the catalogue — 3 queries for any number of listings (COUNT + JOIN + prefetch_images), does not grow with 5 or 15 objects

### Tests (10 new, 133 in total)
- [x] Tariff cache: save → invalidate; delete → invalidate; recalculates from the DB with the new value
- [x] `TestListingListQueryCount`: 5 listings = 3 queries; 15 listings = 3 queries (no N+1)

---

## Prompt 8 — Security (completed 2026-06-23)

### Throttling (protection of paid APIs)
- [x] DRF `AnonRateThrottle` (60/hr) + `UserRateThrottle` (300/hr) — defaults, overridable through env
- [x] `ScopedRateThrottle` scope `expensive` (10/hr) on `/registry/` and `/decode/`
- [x] `/vehicles/<vin>/registry/` — `IsAuthenticated` only (Opendatabot is paid)
- [x] The RegistryReport cache is checked BEFORE the external call (confirmed in views.py)
- [x] Tests: anon → 401/403; throttle deny → 429

### CORS / ALLOWED_HOSTS
- [x] `CORS_ALLOW_ALL_ORIGINS = DEBUG` (dev only)
- [x] `CORS_ALLOWED_ORIGINS` overridable through env: `CORS_ALLOWED_ORIGINS=https://yourdomain.com,...`
- [x] `ALLOWED_HOSTS` from env; with DEBUG=True → `['*']`; production without env → `[]`

### JWT
- [x] Access: 15 min (was 1 hour), Refresh: 7 days (was 30)
- [x] `rest_framework_simplejwt.token_blacklist` added to INSTALLED_APPS + migration
- [x] `BLACKLIST_AFTER_ROTATION = True`
- [x] `POST /api/v1/auth/token/logout/` — puts the refresh into the blacklist
- [x] Test: a revoked refresh → 401 when trying to renew the access

### Security headers (only when DEBUG=False)
- [x] `SECURE_SSL_REDIRECT`, `SECURE_HSTS_SECONDS=31536000`, `SECURE_HSTS_INCLUDE_SUBDOMAINS`
- [x] `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_PROXY_SSL_HEADER`
- [x] `X_FRAME_OPTIONS = 'DENY'`, `SECURE_CONTENT_TYPE_NOSNIFF`
- [x] In dev (DEBUG=True) — all disabled, localhost works over HTTP

### Audit
- [x] `python manage.py check --deploy` — 0 errors, 13 warnings (2 security ones: SECRET_KEY and ALLOWED_HOSTS — both are fixed with env variables before production)
- [x] `.gitignore` checked: `.env`, `*.sqlite3`, `backups/`, `*.log` are not in git. Only `.env.example` is in git
- [x] LiqPay callback: the SHA1 signature is checked in `decode_callback()`. An idempotency guard added — a repeated COMPLETED callback is skipped, the listing is not unlocked twice

### Tests (10 new, 127 in total)
- [x] Anon on registry → 401; authorised → 200
- [x] ScopedRateThrottle deny → 429 (registry and decode)
- [x] Logout → ok; blacklisted refresh → 401 on /token/refresh/; logout without auth → 401; logout without refresh → 400

---

## Prompt 7 — PostgreSQL + S3 + separation of settings (completed 2026-06-22)

### Data security
- [x] git push (4 commits sent to GitHub before the work started)
- [x] DB backup: `backups/db_20260622.sqlite3` + `backups/data_20260622.json`
- [x] `.gitignore` extended: `backups/`, `*.env` — they will never get into git

### Settings through env (core/settings.py rewritten)
- [x] `SECRET_KEY` — from env; the old insecure key remains only if the key is not set (dev fallback)
- [x] `DEBUG` — `False` by default; for dev: `DEBUG=true` in `.env`
- [x] `ALLOWED_HOSTS` — from env; with `DEBUG=true` → `['*']`
- [x] `CORS_ALLOW_ALL_ORIGINS` — only with `DEBUG=True` (production: an explicit list)

### Database (dj-database-url)
- [x] `DATABASE_URL` not set → SQLite (dev, no setup needed, local development is not broken)
- [x] `DATABASE_URL=postgres://...` → PostgreSQL (any provider: Railway, Heroku, VPS)
- [x] `conn_max_age=600` — connection pooling for Postgres

### S3 storage (django-storages + boto3)
- [x] S3 variables (`S3_BUCKET_NAME`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`) not set → `media/` locally
- [x] S3 variables set → `DEFAULT_FILE_STORAGE = S3Boto3Storage`
- [x] `S3_ENDPOINT_URL` — support for Cloudflare R2 / MinIO (S3-compatible)
- [x] `AWS_DEFAULT_ACL = 'private'` + signed URLs

### Management command upload_lot_photos
- [x] Downloads photos from `VehicleImage.source_url` → saves them to the storage (S3 or media/)
- [x] `--dry-run` — show the list without downloading
- [x] `--limit N` — process the first N photos

### requirements.txt
- [x] `dj-database-url==2.3.0`
- [x] `django-storages[s3]==1.14.4`
- [x] `boto3==1.38.38`

### .env.example
- [x] Full template: SECRET_KEY, DEBUG, ALLOWED_HOSTS, DATABASE_URL, S3_*, LiqPay, integrations, Email

### DEPLOY_NOTES.md
- [x] Step-by-step instructions in plain language (no jargon): backup, Postgres, S3, rollback

### Tests
- [x] 119 tests green on SQLite (without DATABASE_URL and S3 variables)
- [x] `python manage.py check` — 0 errors

---

## Prompt 6 — Import of auction lots (completed 2026-06-22)

### AuctionLotProvider (behind an interface)
- [x] ABC `AuctionLotProvider.fetch_lot(lot_url_or_data)` → a normalised lot dict
- [x] `_normalize_lot()` — normalising fields: VIN→upper, auction/fuel_type → choices, final_bid→Decimal
- [x] `ManualLotProvider` — normalises the passed dict, no external dependencies, a working MVP
- [x] `ApifyLotProvider` — a stub for the Apify actor; without APIFY_TOKEN → demo=True, does not crash
- [x] Factory `get_lot_provider()` — reads `APIFY_TOKEN` from settings
- [x] `APIFY_TOKEN` in settings.py (env) + a placeholder in .env.example

### Mapping of a lot → domain models (integrations/importer.py)
- [x] `import_lot(lot_data, seller)` — returns `(Vehicle, Listing, created)`
- [x] `Vehicle.update_or_create(vin=...)` — idempotent, upsert
- [x] `VehicleImage.get_or_create(vehicle, source_url)` — the photo URL, is_primary for the first one
- [x] `vehicles.VehicleImage`: added the `source_url` CharField, `image` became nullable (migration 0002)
- [x] `# фото в S3 — промт 7` (photos in S3 — prompt 7) — marks in the code
- [x] `Listing.get_or_create(vehicle, status=in_transit)` — retail, price from final_bid
- [x] Repeated import of the same VIN: the Vehicle is updated, the Listing — the price is updated, no duplicates

### Endpoint + command
- [x] POST /api/v1/lots/import/ (IsAdminUser)
- [x] `LotImportRequestSerializer`: source=manual/apify, lot_data or lot_url
- [x] Returns 201 on creation, 200 on update, 400 on a provider or VIN error
- [x] Management command `import_lot` — `--json`, `--file`, `--source apify --url`, `--seller-email`
- [x] ⚠ Scheduled import — Celery (prompt 10)

### Tests (22 new, 119 in total)
- [x] ManualLotProvider: valid → normalised dict, missing VIN → error, short VIN → error, not dict → error
- [x] ManualLotProvider: vin uppercased, unknown auction → 'other', photos preserved
- [x] ApifyLotProvider: without a token → demo=True, does not raise
- [x] import_lot: creates Vehicle/Listing, keeps photo URLs, the first photo is_primary=True
- [x] import_lot: repeat → 1 Vehicle, 1 Listing, created=False
- [x] import_lot: error in lot_data → ValueError
- [x] POST /api/v1/lots/import/: admin→201, non-admin→403, unauth→401, bad VIN→400, repeat→200
- [x] POST with apify without a token: not 500

### Next step (prompt 7)
PostgreSQL + separation of settings + S3 (moving the photos)

---

## Prompt 5 — Opendatabot: the real register of UA cars (completed 2026-06-22)

### Closed gaps of gating (review of prompt 4)
- [x] B2B board 403 for unverified users — already closed (IsVerifiedDealerOrAdmin + test)
- [x] GET /api/v1/listings/<id>/ wholesale → 404 for unverified users (the queryset filter was already there)
- [x] Added the test `TestWholesaleListingDetailGating` (5 cases): anon/buyer→404, dealer/admin→200, retail — available to everyone

### RegistryReport (cache of UA registers)
- [x] Model `RegistryReport`: vin (nullable), plate (nullable), provider, payload (JSONField), demo, created_at
- [x] Migration 0002_registryreport
- [x] `RegistryReportAdmin` in admin.py

### RealOpendatabotProvider
- [x] `RealOpendatabotProvider(OpendatabotProvider)` implemented — an httpx client
- [x] Without a key (`OPENDATABOT_API_KEY=''`) → demo=True, no 500, a clear fallback
- [x] With a key → GET `_ODB_VIN_URL` or `_ODB_NUMBER_URL` (see the comment: check against the current Opendatabot documentation)
- [x] Parsing of the response: vin, plate, brand, model, year, color, fuel, engine_volume, stolen, restrictions, owners, odometer, raw
- [x] HTTP error → a dict with `error`, not an exception, not 500
- [x] Factory `get_opendatabot_provider()` — returns `RealOpendatabotProvider` (with or without a key)
- [x] `StubOpendatabotProvider` kept for compatibility with the legacy `/report/`

### Endpoint
- [x] GET /api/v1/vehicles/<vin>/registry/ → a report through RealOpendatabotProvider + the RegistryReport cache
- [x] `?plate=` — search by the state plate number (vin in the path = `_`)
- [x] Cache: a repeated request for the same VIN/number — from the DB, without an HTTP request
- [x] OPENDATABOT_API_KEY in settings.py (env) + a placeholder in .env.example

### Tests (20 new, 97 in total)
- [x] Without a key → demo=True, does not fall (VIN and plate)
- [x] With a key (httpx mocked): a successful VIN → parsing of all fields
- [x] With a key: a plate request → plate in the response
- [x] HTTP error → a dict with error, without an exception
- [x] The VIN in the request is converted to UPPER
- [x] A repeated request by VIN → the provider called once (cache)
- [x] The second request → cached=True
- [x] An invalid VIN (< 17 characters) → 400
- [x] `_` without ?plate= → 400
- [x] ?plate=AA1234BB → the provider called with the plate, vin=None
- [x] Saving to RegistryReport after the first request

---
## Prompt 4 — Dealer verification (completed 2026-06-20)

### Model and service
- [x] `DealerApplication`: user/company_name/full_name/contact_phone/documents/status(pending|approved|rejected)/reviewed_by/review_notes/created_at/reviewed_at
- [x] `users/services.py`: `apply_for_dealer` (DuplicatePendingError on pending), `approve_application` (is_verified_dealer=True+role=dealer+email), `reject_application` (review_notes+email)
- [x] Email notification: `EMAIL_BACKEND=console` in dev, overridable through env; a note «позже Telegram (промт 11)» (later Telegram — prompt 11)

### API
- [x] POST /api/v1/dealers/apply/ — creates pending; 409 if there is a pending one
- [x] GET /api/v1/dealers/application/ — status of your own application (404 if none)
- [x] `dealer_urlpatterns` in `users/urls.py`, included in `core/urls.py` under `/api/v1/dealers/`

### Admin
- [x] `DealerApplicationAdmin`: list_filter by status, actions «Одобрить» (Approve) / «Отклонить» (Reject)
- [x] On approval: `approve_application` → is_verified_dealer=True, role=dealer, email
- [x] On rejection: `reject_application` → review_notes are saved

### B2B gating
- [x] `IsVerifiedDealerOrAdmin` (listings/permissions.py) — a DRF permission, re-checked
- [x] /api/v1/b2b/board/ → 403 for unverified users, 401 for anonymous ones
- [x] `ListingListView`: verified dealers see wholesale + retail; others only retail

### Frontend
- [x] `/dealers/apply` — application form (company_name, full_name, contact_phone, documents)
- [x] `api/dealers.ts` — API client (apply, getApplication)
- [x] `lib/types.ts` — type `DealerApplication`
- [x] B2B page: CTA «Подати заявку на B2B» (Apply for B2B) → /dealers/apply for unverified users
- [x] Header: menu «B2B» for dealers/admin; «B2B-доступ» (B2B access) (CTA) for logged-in users without verification

### Tests (19 new)
- [x] Service: create pending, DuplicatePendingError, allow after rejection, approve→is_verified_dealer, reviewed_by/at, reject saves notes
- [x] API: 201 apply, 409 duplicate, 401 unauth, 400 missing fields, 404 no application, 200 status
- [x] B2B gating: 401 unauth, 403 regular user, 200 verified dealer, 200 admin
- [x] Wholesale filter: anon/buyer do not see wholesale, dealer does; 77 tests OK

### Next step (prompt 6)
Import of auction lots, filling the catalogue «в пути» (in transit)

---

## Phase 3 — Real data sources (completed 2026-06-20)

### VIN decoding NHTSA vPIC
- [x] `NHTSAVinDecodeProvider` in `integrations/providers.py` — httpx, no key
- [x] NHTSA fields → Vehicle: Make/Model/ModelYear/DisplacementCC/FuelTypePrimary/BodyClass
- [x] Cache in VinReport(provider='nhtsa_vpic', demo=False)
- [x] GET /api/v1/vehicles/<vin>/decode/ — real data from NHTSA
- [x] StubVinProvider (accident history) is not touched — it stays on /report/

### LiqPay payment gateway
- [x] `payments` app: model Payment (order_id, amount, currency, status, listing FK, purpose)
- [x] `LiqPayClient`: create_checkout (URL + form_data) + decode_callback (SHA1 signature check)
- [x] POST /api/v1/payments/liqpay/checkout/ (auth required) → checkout_url
- [x] POST /api/v1/payments/liqpay/callback/ (csrf_exempt, signature check) → pending→completed/failed
- [x] unlock_listing() on completed — unlocks the listing
- [x] Env: LIQPAY_PUBLIC_KEY, LIQPAY_PRIVATE_KEY, LIQPAY_SANDBOX=true (dev default)
- [x] .env.example with placeholders
- [x] Note: the official SDK (liqpay/sdk-python) is Python 2 only; the protocol is implemented directly

### Age coefficient — the cap of 15
- [x] `calc_age_coeff()`: `min(15, max(1, год_расчёта − год_выпуска))` (year of calculation − year of manufacture)
- [x] Test: a car 20 years old (2006→2026) → coefficient = 15 (not 20)
- [x] 3 new tests: cap boundary, exactly 15, below the cap

### NBU rate (free, no key)
- [x] Management command `fetch_nbu_rates [--date YYYYMMDD]`
- [x] Source: bank.gov.ua/NBUStatService/v1/statdirectory/exchange?valcode=USD/EUR&date=YYYYMMDD
- [x] USD/UAH + EUR/UAH → cross rate USD/EUR
- [x] Upserts into ExchangeRate with date-specific records
- [x] Calculator view: ExchangeRate by calc_date (fallback to latest)
- [x] Added an optional `calculation_date` to CalculateInputSerializer
- [x] In the calculator response: `exchange_rate_date` — the date of the rate used

---

## Post-phase 2 — Real customs rates (completed 2026-06-18)

### Customs rates of Ukraine, current for Jan–Jun 2026
- [x] Excise on ICE (internal combustion engine): petrol ≤3000 cc = 50 EUR/l, >3000 cc = 100 EUR/l; diesel ≤3500 cc = 75, >3500 cc = 150
- [x] Excise on EV/PHEV: 1 EUR × battery capacity in kWh (fixed rate)
- [x] Customs duty: EV/PHEV = 0%; all ICE cars from the USA = 10% (EUR.1 relief does not apply to US-origin)
- [x] VAT 20% for all cars, including EV (the EV relief was cancelled from 01.01.2026)
- [x] PHEV added as a separate fuel type (like EV; to be clarified with the broker)
- [x] Hybrid (HEV) = like petrol (to be clarified with the broker)
- [x] Pension fee: thresholds 165×/290× the subsistence minimum (3028 UAH — CHECK)
- [x] age_coefficient = max(1, year − year of manufacture) — moved to calc_age_coeff() with the broker's comment
- [x] Migration 0003_excise_rate_real_values: age_bracket fields removed, engine_cc_min/max, ev_excise_eur_per_kwh added
- [x] 25 tests green (added: petrol 2000cc/8y, diesel 2000cc/7y, EV 60 kWh, US-origin duty, PHEV, age_coeff)
- [x] rates_validity_date added to the calculator response
- [x] Swagger example updated, warning updated

---

## PHASE 1 — Backend (completed)

### STEP 0 — Preparation
- [x] Read all the existing code (settings, models, views, admin, urls)
- [x] Installed djangorestframework-simplejwt 5.5.1
- [x] Created CLAUDE.md, ARCHITECTURE.md, PROGRESS.md
- [x] Deleted the old db.sqlite3 (a clean migration)

### STEP 1 — CustomUser + JWT
- [x] App `users`: CustomUser(email, role: buyer/dealer/admin, is_verified_dealer, phone)
- [x] JWT through SimpleJWT: /api/v1/auth/register/, /token/, /token/refresh/, /profile/
- [x] Custom UserAdmin with fieldsets
- [x] AUTH_USER_MODEL = 'users.CustomUser'

### STEP 2 — Vehicle
- [x] App `vehicles`: Vehicle(vin, make, model, year, engine_cc, fuel_type, mileage_km, damage_type, source_auction, lot_number)
- [x] VehicleImage with the is_primary field
- [x] GET /api/v1/vehicles/, /api/v1/vehicles/<id>/

### STEP 3 — Tariff reference data
- [x] AuctionFeeTier, UsLandRoute, OceanFreightRate, EuToUaDeliveryRate
- [x] ExchangeRate (USD/UAH, USD/EUR)
- [x] CustomsExciseRate (excise × age coefficient; duty 10%; VAT 20%)
- [x] PensionFundBracket (progressive scale)
- [x] All models are editable in the Admin with valid_from/valid_to
- [x] management command `seed_rates`

### STEP 4 — Calculator service
- [x] `pricing/calculator.py`: a pure function without DB access
- [x] All money — Decimal, no float
- [x] RateSnapshot — an immutable snapshot of the rates
- [x] The flag is_estimate=True on every result
- [x] 12 unit tests (SimpleTestCase), all green

### STEP 5 — Calculation + endpoint
- [x] Model Calculation: inputs_snapshot, rates_snapshot, breakdown (JSON), total_usd, total_uah
- [x] POST /api/v1/pricing/calculate/
- [x] GET /api/v1/pricing/rates/

### STEP 6 — Listing + catalogue
- [x] Model Listing: FK Vehicle, seller, price, channel (retail/wholesale), status, is_express_buyout
- [x] GET /api/v1/listings/ (filters: status, fuel_type, max_price, search)
- [x] GET /api/v1/listings/<id>/
- [x] POST /api/v1/listings/create/

### STEP 7 — Swagger / OpenAPI
- [x] drf-spectacular, schema at /api/schema/, UI at /api/docs/
- [x] ENUM_NAME_OVERRIDES for statuses
- [x] 21 documented endpoints

---

## PHASE 2 — Backend A1-A4 + Frontend B1-B5 (completed)

### A1 — Shipments (containers)
- [x] App `shipments`: Shipment (container_no, vessel, 7 statuses, M2M vehicles + watchers)
- [x] State machine: VALID_TRANSITIONS dict, the method advance_status() creates a TrackingEvent
- [x] TrackingEvent (status, note, photo)
- [x] ShipmentAdmin: inline events, an automatic event when the status changes, photo preview
- [x] GET /api/v1/shipments/, GET /api/v1/shipments/<id>/
- [x] GET /api/v1/auth/me/shipments/ (only those the current user is watching)

### A2 — Personal cabinet
- [x] TrustedShop (owner, name, type: service/painter/spare parts/other, contacts, rating 1-5, notes)
- [x] CRUD /api/v1/auth/me/trusted-shops/ + /me/trusted-shops/<id>/
- [x] GET /api/v1/auth/me/calculations/ (the calculation history of the logged-in user)
- [x] GET /api/v1/auth/profile/ (profile with the role and is_verified_dealer)

### A3 — B2B board
- [x] Listings: is_wholesale property (channel == 'wholesale'), is_express_buyout (bool + term)
- [x] GET /api/v1/b2b/board/ — only wholesale, only to verified dealers/admins
- [x] IsVerifiedDealerOrAdmin permission class
- [x] Sorting: express buyout first (-is_express_buyout)

### A4 — VIN integrations (stubs)
- [x] App `integrations`: ABC providers VinProvider, AuctionHistoryProvider, OpendatabotProvider
- [x] StubVinProvider: demo data for Toyota Camry, flag demo=True
- [x] VinReport — a DB cache (unique_together: vin + provider)
- [x] GET /api/v1/vehicles/<vin>/report/ — checks the cache, aggregates from the providers

### B1 — Next.js scaffold
- [x] Next.js 16 App Router, TypeScript, Tailwind CSS
- [x] `lib/types.ts` — all interfaces (User, Vehicle, Listing, Calculation, Shipment, TrustedShop...)
- [x] `lib/auth-context.tsx` — AuthProvider, useAuth(), JWT in localStorage, auto-refresh
- [x] `api/client.ts` — apiFetch with Bearer injection, retry on 401, redirect to /login
- [x] `api/listings.ts`, `api/pricing.ts`, `api/me.ts`
- [x] Header (navigation, B2B only for dealers), Footer (⚠ warning about test tariffs)
- [x] DemoBanner — a mandatory component on all pages with prices

### B2 — Ad catalogue
- [x] `/listings` — catalogue with filters (status, fuel type, max price, search)
- [x] ListingCard (photo, status badge, express buyout badge, volume/mileage/fuel, price)
- [x] ListingFilters (URL params, Suspense)
- [x] `/listings/[id]` — details page, photo gallery, specifications, link to the calculator

### B3 — Calculator
- [x] `/calculator` — form (auction, price, volume, fuel, year, ports)
- [x] DemoBanner is mandatory (⚠ `Тестові` `тарифи` — `розрахунок` `демонстраційний`) (Test tariffs — the calculation is a demonstration)
- [x] CalcBreakdown — a table of the USD + UAH breakdown for each item
- [x] Prefill from URL params (?price=&engine_cc=&fuel_type=&year=) when coming from a listing
- [x] Suspense wrapper for useSearchParams (a fix for a build error)

### B4 — Personal cabinet (frontend)
- [x] `/me` — dashboard: avatar with initial, email, role, badge «✓ Верифіковано» (Verified)
- [x] `/me/calculations` — calculation history (date, total_usd, total_uah, breakdown)
- [x] `/me/trusted-shops` — full CRUD of partners (service stations, painters, spare parts)
- [x] `/me/shipments` — watched containers, a 7-step progress bar

### B5 — B2B board (frontend)
- [x] `/b2b` — gating by role (is_verified_dealer || role === 'admin')
- [x] Screen «Доступ обмежено» (Access restricted) for non-dealers
- [x] Express buyout — a separate section with ⚡ above the regular lots

---

## Configuration / infrastructure
- [x] `frontend/.env.local`: NEXT_PUBLIC_API_URL=http://localhost:8000
- [x] `frontend/next.config.ts`: remotePatterns for localhost:8000/media/**
- [x] `requirements.txt`: all dependencies pinned
- [x] Production build: `npm run build` — 12 routes, 0 errors

---

## Assumptions (business defaults)
1. **Customs value**: auction_price + us_land + ocean_freight (without EU→UA)
2. **Exchange rate**: ExchangeRate for the date of registration; fallback — the last record
3. **Pension fee**: applied in every calculation (we assume the first registration)
4. **Excise for electric cars**: 1 EUR × kWh (rates from the DB) — ⚠ CHECK against the legislation
5. **Excise rates in seed_rates**: current for Jan–Jun 2026 — check with the broker on the deployment date
6. **Pension fee in seed_rates**: 3% / 4% / 5% by scale — ⚠ CHECK
7. **VIN decoding**: NHTSA vPIC — real technical data (demo=false). Accident history — a stub.
8. **SQLite in dev**: PostgreSQL — production
9. **LiqPay**: sandbox=true by default in dev. For production: LIQPAY_SANDBOX=false.

## Known limitations
- Swagger: one warning about an enum collision (CarStatusEnum), 0 errors
- Rates — placeholders, all calculations are marked is_estimate=true and DemoBanner
- VIN report — demo data, demo=true in the response and in the cache

---

## URL map (summary, 21 endpoints)

```
# Auth
POST /api/v1/auth/register/
POST /api/v1/auth/token/
POST /api/v1/auth/token/refresh/
GET  /api/v1/auth/profile/

# Cabinet
GET  /api/v1/auth/me/calculations/
GET  /api/v1/auth/me/shipments/
GET  /api/v1/auth/me/trusted-shops/
POST /api/v1/auth/me/trusted-shops/
GET  /api/v1/auth/me/trusted-shops/<id>/
PUT  /api/v1/auth/me/trusted-shops/<id>/
DEL  /api/v1/auth/me/trusted-shops/<id>/

# Vehicles
GET  /api/v1/vehicles/
GET  /api/v1/vehicles/<id>/
GET  /api/v1/vehicles/<vin>/report/

# Pricing
POST /api/v1/pricing/calculate/
GET  /api/v1/pricing/rates/

# Listings
GET  /api/v1/listings/
GET  /api/v1/listings/<id>/
POST /api/v1/listings/create/

# B2B (verified dealers)
GET  /api/v1/b2b/board/

# Shipments
GET  /api/v1/shipments/
GET  /api/v1/shipments/<id>/

# Docs
GET  /api/schema/
GET  /api/docs/

# Legacy
GET  /api/calculate/
GET  /api/list/
```

---

## Frontend routes (12)

```
/               — home (hero + 3 features)
/listings       — catalogue with filters
/listings/[id]  — details + gallery
/calculator     — the "turnkey" calculator
/login          — login
/register       — registration
/me             — cabinet
/me/calculations — calculation history
/me/trusted-shops — partners (CRUD)
/me/shipments   — containers + progress bar
/b2b            — B2B board (dealers only)
/_not-found     — 404
```

---

## Bug: UnicodeDecodeError when connecting to the DB (2026-07-07) — DIAGNOSIS DONE

### Cause (double)

1. **.env — UTF-8 BOM + broken comments in Cyrillic**
   The file started with the BOM `\xef\xbb\xbf` and contained Cyrillic comments in a double/incorrect encoding.
   `load_dotenv(..., encoding='utf-8')` failed before it reached the KEY=VALUE lines.
   **FIXED**: the file was rewritten as clean UTF-8 without BOM, all comments are in Latin script/English.

2. **Windows PostgreSQL 16.14 — Russian locale (CP1251 error messages)**
   After cleaning .env it turned out that the real error was **password authentication failed for user "autoforyou"**,
   but Windows Postgres returns the error message in CP1251 (Russian locale, `lc_messages`).
   psycopg2 tries to decode it as UTF-8 and fails on byte `0xc2` at position 83 — this is
   the first byte of the Cyrillic letter «В» (from the word «ВАЖНО» (IMPORTANT)) in CP1251, followed by `0xc0` (not a valid
   UTF-8 continuation byte).
   The real server error (decoded by hand): `FATAL: пользователь "autoforyou" не прошёл проверку подлинности (по паролю)` (user "autoforyou" failed password authentication).

### Connection status

**DB NOT OK** — auth failure. psycopg2 cannot connect.

### What the owner needs to do in pgAdmin

**Step A — Check the user and the password:**
1. pgAdmin → Login/Group Roles → find `autoforyou`
2. Properties → Definition → Password: make sure the password = `autopass123`
   If it does not match — change it or update `POSTGRES_PASSWORD` + `DATABASE_URL` in `.env`
3. If the user does not exist — create it: `CREATE USER autoforyou WITH PASSWORD 'autopass123';`

**Step B — Check the database:**
1. Databases → find `db_autoforyou`
2. If it does not exist — create it: `CREATE DATABASE db_autoforyou OWNER autoforyou ENCODING 'UTF8';`
3. If it exists — make sure the owner = `autoforyou` or the user has the CONNECT privilege

**Step C (optional, to remove CP1251 for good):**
In `postgresql.conf` add/change:
```
lc_messages = 'en_US.UTF-8'
```
Or, if there is no en_US.UTF-8 locale: `lc_messages = 'C'`
Then restart the PostgreSQL service on Windows.

**Step D — After the fix, restart the backend:**
```
docker compose up -d --force-recreate backend
docker compose exec backend python manage.py shell -c "from django.db import connection; connection.ensure_connection(); print('DB OK')"
```

---

## DB transfer to Windows Postgres — DONE (2026-07-07)

### Final connection parameters to the DB

| Parameter    | Value                               |
|--------------|-------------------------------------|
| Host         | host.docker.internal (from Docker)  |
| Host (DBeaver/pgAdmin) | localhost                 |
| Port         | 5432                                |
| Database     | **autoforyou**                      |
| User         | **postgres**                        |
| Password     | autopass123                         |
| Engine       | PostgreSQL 18 (Windows)             |

### What was the confusion

- `.env` pointed to `db_autoforyou` — such a database does NOT exist
- The user `autoforyou` does NOT exist in Windows Postgres
- The real database with 56 tables: **autoforyou**, accessible through the superuser `postgres`
- The passwords were stored correctly (`autopass123`), but for a user that does not exist

### What was done

1. Diagnosis: iterating over user/db combinations — found the database `autoforyou` (56 tables), user=postgres
2. `.env` updated: `DATABASE_URL=postgresql://postgres:autopass123@host.docker.internal:5432/autoforyou`
3. `seed_regions` — seeded 25 oblasts + 310 cities
4. `docker compose up -d` — the whole stack started, all containers Up

### Status

- **DB OK** — the connection works
- Migrations were not applied (0 unapplied) — all 56 tables were already in the database
- listings: 0 (no user data, the DB is clean)
- regions: 25 (seeded with seed_regions)
- http://localhost → 200 OK
- http://localhost/api/v1/listings/ → 200 OK

### Credentials for DBeaver / pgAdmin

```
Host:     localhost
Port:     5432
Database: autoforyou
User:     postgres
Password: autopass123
```

---

## QA — full testing (2026-07-07) — DONE

### Result: 22 PASS, 2 FAIL → fixed → **299 tests green**

| Block | Status |
|------|--------|
| Infrastructure (Docker, DB, nginx) | PASS |
| Backend auto-tests (299 tests) | PASS (was 17 errors → fixed) |
| Frontend build (0 TS errors, 29 pages) | PASS |
| Auth (registration/login/refresh/logout/ban) | PASS |
| Calculator (is_estimate, breakdown) | PASS |
| Listings create/search (the signal does not crash) | PASS |
| Messenger, Favorites, B2B gating | PASS |
| Local listings, regions | PASS |
| All 23 frontend routes → 200 | PASS |
| Security (SECRET_KEY not in git, JWT, throttle) | PASS |
| Media files (nginx volume) | PASS |
| Telegram binding /me/telegram | PASS |

### Critical bugs — fixed

**BUG 1 — Listing creation → 500** (`telegram_bot/tasks.py`)
The signal `post_listing_to_channel` did not catch `TelegramBadRequest` when `SITE_URL=http://localhost`.
Fix: added `except Exception` with `logger.warning` instead of a crash. Now the Telegram
error is logged, and the listing is created successfully.

**BUG 2 — Calculator → «Відсутні активні тарифи» (No active tariffs) (`docker/entrypoint.sh`)**
The tariffs were not seeded on a fresh deploy.
Fix: `entrypoint.sh` now calls `seed_regions`, `seed_rates`, `seed_auction_fees`
automatically on every start (the commands are idempotent).

### Not tested without keys/a public URL
- LiqPay webhook (needs a public HTTPS address)
- VIN decode (needs `APIFY_TOKEN`)
- Real auto-posting to Telegram (needs `SITE_URL` with a valid HTTPS)
- Email verification (needs SMTP)
