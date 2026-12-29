# 22. Configuration — draft of LAUNCH_CHECKLIST

Phase C of the audit. Goal — the complete list of what the owner fills in personally (brief §2): `.env`, admin tables,
external accounts, and also the hardcoded values that still prevent "filling in without code".
Sources: grep through the code (`os.environ` / `os.getenv` / `process.env` / `NEXT_PUBLIC_*` / `${VAR}` in compose, Dockerfile, sh,
CI) across the whole repository, except `venv/`, `.venv/`, `node_modules/`, `.claude/worktrees/`; the templates `.env.example`
and `.env.docker.example` (the real `.env` was not read); reports `01…13`. The code was not changed.

How to read the columns:
- **Prod?** — "yes" (without it production does not work or is unsafe), "conditional" (needed if you turn on the feature), "no" (tuning).
- **In .env.example?** — `E` = `.env.example`, `D` = `.env.docker.example`, `#` = present but commented out, `—` = in neither.

## (`а`) Environment variables

### Django: core and security

| Name | Where it is read | Prod? | In template? | Default and what happens if empty | Where to get it | How to check |
|---|---|---|---|---|---|---|
| `SECRET_KEY` | `core/settings.py:22`; check `deploy.sh:23-33` | yes | E:12, D:18 | Empty + `DEBUG=false` → `ImproperlyConfigured`, the backend does not start. Empty + `DEBUG=true` → the known key from the repo (`core/settings.py:27`, 01-S10) | `python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"` | `docker compose exec backend python manage.py check --deploy` without W009 |
| `DEBUG` | `core/settings.py:18`; `deploy.sh:47`; compose forces `false` for worker/beat (`docker-compose.yml:92,117`) | yes (`false`) | E:13, D:23 | `false`. With `true`: all SECURE_* are switched off, Celery runs in eager mode (01-C13) | — | A 404 page without a traceback; `check --deploy` |
| `ALLOWED_HOSTS` | `core/settings.py:35-46` | yes | E:18, D:36 | Empty in production → `[]`, Django answers 400 to every request (does not crash on start, 01-Q9) | The domain and `www.` | `curl -I https://домен/api/v1/` ≠ 400 |
| `CORS_ALLOWED_ORIGINS` | `core/settings.py:204-209` | yes | E:19, D:37 | Empty → `http://localhost:3000`; the browser from the domain will get a CORS error | `https://домен` | A request from the browser on the site without a CORS error |
| `CORS_ALLOW_ALL_ORIGINS` | `core/settings.py:203`; `deploy.sh:54` | yes (`false`) | E:15, D:29 | `false`. `true` + credentials = any site calls the API on behalf of the user | — | `deploy.sh` refuses at `true` |
| `SECURE_SSL_REDIRECT` | `core/settings.py:423` (only with `DEBUG=false`) | yes | E:17, D:34 | `true`. Now, without TLS in nginx, it gives a redirect to a non-existent https (12-S2) | `false` only if the redirect is done by the load balancer | `curl -I http://домен/api/v1/` → 301 to https |
| `SITE_URL` | `core/settings.py:414`; `telegram_bot/tasks.py:56`; `telegram_bot/handlers.py:87`; `local_listings/services.py:83` | yes | E:70 #, D:62 | `https://autoforyou.ua` (a foreign/non-existent domain in the links of letters and posts, 01-C6/07-C6); in `local_listings/services.py:83` its own default `http://localhost:3000` | The live URL of the site | The link in a channel post and in a moderation letter leads to your domain |

### Database, cache, queues

| Name | Where it is read | Prod? | In template? | Default and what happens if empty | Where to get it | How to check |
|---|---|---|---|---|---|---|
| `DATABASE_URL` | `core/settings.py:117`; `deploy.sh:40` | yes | E:26, D:11 | Empty → SQLite `db.sqlite3` inside the container (data disappears on rebuild) | `postgres://USER:PASS@db:5432/DB` from the values below | `python manage.py dbshell` → Postgres; `showmigrations` |
| `POSTGRES_DB` | `docker-compose.yml:10,18` | yes | E:23, D:8 | `autoforyou` | Any name | `docker compose ps db` healthy |
| `POSTGRES_USER` | `docker-compose.yml:11,18` | yes | E:24, D:9 | `postgres` | Any | The same |
| `POSTGRES_PASSWORD` | `docker-compose.yml:12`; `deploy.sh:35` | yes | E:25, D:10 | Required: without it compose does not start; `deploy.sh` rejects dev passwords | Generate (≥24 characters) | `docker compose config` without errors |
| `REDIS_URL` | `core/settings.py:147`, Celery `:358-365` | yes | E:29, D:14 | Empty → LocMem cache in the process and Celery eager (beat tasks of the NBU, searches, ad expiry run synchronously / do not run) | `redis://redis:6379/0` (the compose service) | `docker compose logs celery_worker` — tasks are accepted |
| `COMPOSE_PROJECT_NAME` | Docker Compose (name of volumes); `deploy.sh:72` waits for `autoforyou-backend-1` | yes | E:8 (not in D, 12-C7) | The folder name → with another path new empty volumes are created | `autoforyou` | `docker volume ls` shows `autoforyou_*` |

### Web server and processes

| Name | Where it is read | Prod? | In template? | Default and what happens if empty | Where to get it | How to check |
|---|---|---|---|---|---|---|
| `NGINX_PORT` | `docker-compose.yml:130` | no | E:36, D:90 | `80` | — | `curl http://домен` |
| `GUNICORN_WORKERS` | `docker/entrypoint.sh:27,30` | no | E:37, D:93 | `3` | 2×CPU+1 | `ps` in the container |
| `PORT` | `docker/entrypoint.sh:27,29` | no | — | `8000` (nginx proxies to 8000 — do not change without editing nginx) | — | — |

### Frontend (Next.js)

| Name | Where it is read | Prod? | In template? | Default and what happens if empty | Where to get it | How to check |
|---|---|---|---|---|---|---|
| `NEXT_PUBLIC_API_URL` | `frontend/api/client.ts:1`; `frontend/lib/auth-context.tsx:6`; `frontend/lib/server-api.ts:10`; `frontend/next.config.ts:6`; `frontend/app/page.tsx:7`; `frontend/app/listings/[id]/page.tsx:8`; `frontend/app/local/[id]/page.tsx:8`; build-arg `Dockerfile.frontend:15-16`, `docker-compose.yml:61` | yes | E:32, D:41 | **Baked in at build time.** The compose default `http://localhost`, the code — `http://localhost:8000`: the users' browsers will go to their own localhost | `https://домен` | DevTools → requests go to `https://домен/api/…`; after a change — rebuild `frontend` |
| `NEXT_PUBLIC_SITE_URL` | `frontend/app/layout.tsx:8`; `frontend/app/robots.ts:3`; `frontend/app/sitemap.ts:6`; `frontend/app/listings/[id]/page.tsx:9`; build-arg `Dockerfile.frontend:18-19`, `docker-compose.yml:62` | yes | E:33, D:44 | Baked in at build time. Compose → `http://localhost` in canonical/OG/sitemap; outside Docker → `https://autoforyou.ua` (11-C9) | `https://домен` | `/sitemap.xml` and `<link rel=canonical>` with your domain |
| `INTERNAL_API_URL` | `frontend/lib/server-api.ts:10`; `frontend/app/page.tsx:7`; `frontend/app/listings/[id]/page.tsx:8`; `frontend/app/local/[id]/page.tsx:8`; set in `docker-compose.yml:66` | no (set in Docker) | — (there is a comment D:46) | In Docker `http://backend:8000`; outside Docker → `NEXT_PUBLIC_API_URL` | — | The SSR catalog page returns lots |
| `NEXT_PUBLIC_DEMO_MODE` | `frontend/components/ui/DemoBanner.tsx:4` | conditional | — (12-C2) | Everything except `'false'` → the demo banner is shown. In Docker it is not passed through (no build-arg) — it cannot be turned off without editing | `false` after the tariffs are filled in | The «demo» banner on `/calculator` disappears |
| `E2E_BASE_URL` | `frontend/playwright.config.ts:25` | no (tests only) | — | `http://localhost`. **Do not specify the live domain** — e2e creates accounts (13-S10) | — | — |
| `CI`, `NODE_ENV` | `frontend/playwright.config.ts:13-14`; `frontend/next.config.ts:3`; `Dockerfile.frontend:26` | service | — | Set by CI/Docker automatically | — | — |

### Media storage (S3 / R2) — optional

| Name | Where it is read | Prod? | In template? | Default and what happens if empty | Where to get it | How to check |
|---|---|---|---|---|---|---|
| `S3_BUCKET_NAME` | `core/settings.py:166` | conditional | E:40 #, D:83 # | Empty → the local volume `media`. **Attention 01-C1:** with the S3 variables set, the storage still will not turn on (outdated `DEFAULT_FILE_STORAGE`), and `MEDIA_URL` becomes S3 → broken links. Do not turn on before the fix | AWS S3 console / Cloudflare R2 | Upload an ad photo, open it by the link |
| `S3_REGION` | `core/settings.py:167` | conditional | E:41 #, not in D | `eu-central-1` | The region of the bucket | — |
| `AWS_ACCESS_KEY_ID` | `core/settings.py:168` | conditional | E:42 #, D:84 # | Empty → S3 is off | IAM key / R2 API token | — |
| `AWS_SECRET_ACCESS_KEY` | `core/settings.py:169` | conditional | E:43 #, D:85 # | The same | The same | — |
| `S3_ENDPOINT_URL` | `core/settings.py:170,184` | conditional (R2/MinIO) | E:44 #, D:86 # | Empty → AWS. With R2 `MEDIA_URL` is still built under amazonaws (01-C2/12-C6) | `https://<account>.r2.cloudflarestorage.com` | — |

### Email (SMTP)

| Name | Where it is read | Prod? | In template? | Default and what happens if empty | Where to get it | How to check |
|---|---|---|---|---|---|---|
| `EMAIL_BACKEND` | `core/settings.py:335-338` | yes | E:56 #, D:68 | `console` — **letters silently go to the container log** even in production (01-C7) | `django.core.mail.backends.smtp.EmailBackend` | `python manage.py sendtestemail you@домен` — the letter arrives |
| `EMAIL_HOST` | `core/settings.py:339` | yes | E:57 #, D:69 | `localhost` | The SMTP provider | The same |
| `EMAIL_PORT` | `core/settings.py:340` | yes | E:58 #, D:70 | `25` | Usually `587` | The same |
| `EMAIL_USE_TLS` | `core/settings.py:341` | yes | E:59 #, D:71 | `false` | `true` for 587 | The same |
| `EMAIL_HOST_USER` | `core/settings.py:342` | yes | E:60 #, D:72 | empty | The SMTP login | The same |
| `EMAIL_HOST_PASSWORD` | `core/settings.py:343` | yes | E:61 #, D:73 | empty | The SMTP password / app password | The same |
| `DEFAULT_FROM_EMAIL` | `core/settings.py:344` | yes | E:62, D:74 | `noreply@autoforyou.ua`. Two services ignore it and send from a hardcoded address (`users/services.py:74`, `local_listings/services.py:62`) | An address on your domain (SPF/DKIM) | The From header in the moderation letter and in the letter to the dealer |

### LiqPay

| Name | Where it is read | Prod? | In template? | Default and what happens if empty | Where to get it | How to check |
|---|---|---|---|---|---|---|
| `LIQPAY_PUBLIC_KEY` | `core/settings.py:301`; `payments/liqpay_client.py:37` | conditional (paid promotion) | E:47 (placeholder!), D:52 | Empty → the checkout is still created (06-C2); the placeholder from E turns on the «production» mode with a wrong key (03-C1) | LiqPay cabinet → API | A promotion payment in sandbox passes, `Payment` = completed |
| `LIQPAY_PRIVATE_KEY` | `core/settings.py:302`; `payments/liqpay_client.py:38` | conditional | E:48 (placeholder!), D:53 | **Empty → the callback signature can be forged by anyone (06-S1, critical).** Before the fix do not open payments without the key | LiqPay cabinet → API | A callback with a wrong signature → refusal |
| `LIQPAY_SANDBOX` | `core/settings.py:303`; `payments/liqpay_client.py:39` | yes | E:49, D:51 | `true` (test payments). The status `sandbox` is counted as a payment even at `false` (06-S4) | `false` when real payments start | In the checkout response `sandbox: 0`; the «SANDBOX» banner on the frontend is hardcoded (10-C1) |

### Telegram

| Name | Where it is read | Prod? | In template? | Default and what happens if empty | Where to get it | How to check |
|---|---|---|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | `core/settings.py:399` (zeroed in tests `:406-407`); `telegram_bot/tasks.py:28`; `telegram_bot/views.py:72`; `integrations/tasks.py:68`; `run_bot.py:18`; `set_webhook.py:22`; `unset_webhook.py:15`; `docker/bot_entrypoint.sh:2` | conditional (bot) | E:65 #, D:57 | Empty → the bot does not start (exit 0), notifications and posting are skipped; the site works | @BotFather → a new token (**the old one is compromised, 12-S1**) | `docker compose logs bot` without errors; `/start` in the bot answers |
| `TELEGRAM_BOT_USERNAME` | `core/settings.py:408`; `telegram_bot/views.py:34` | conditional | E:66 #, D:58 | Empty → the deep link for linking cannot be built; the frontend shows the hardcoded `@AUTO_F_Y_bot` (08-C4) | The bot name without `@` | On `/me/telegram` the link opens your bot |
| `TELEGRAM_CHANNEL_ID` | `core/settings.py:409`; `telegram_bot/tasks.py:47-49` | conditional | E:67 #, D:59 | Empty → posts are not published to the channel | `@channel` or `-100…`; the bot is an admin of the channel | Create a test listing → a post appears in the channel |
| `TELEGRAM_B2B_CHANNEL_ID` | `core/settings.py:410`; `telegram_bot/tasks.py:47` | conditional | E:68 #, D:60 | **Empty → wholesale lots go to the public channel (07-S2)** | A closed channel for dealers | A wholesale lot appears only in the B2B channel |
| `TELEGRAM_WEBHOOK_SECRET` | `core/settings.py:411`; `telegram_bot/views.py:76-88`; `set_webhook.py:27` | yes, if webhook | E:69 #, D:61 | Empty with the token set → the webhook answers 503; `set_webhook` nevertheless installs the webhook without a secret (07-C4) | A random string of 32+ characters | `python manage.py set_webhook`, then `getWebhookInfo` without errors |

### External APIs

| Name | Where it is read | Prod? | In template? | Default and what happens if empty | Where to get it | How to check |
|---|---|---|---|---|---|---|
| `OPENDATABOT_API_KEY` | `core/settings.py:328`; `integrations/providers.py:254` | conditional | E:52 (placeholder!), D:77 | Empty → `demo: true`. The placeholder from E enables the real mode with a wrong key, and the error text with the key goes to the user (03-S1) | opendatabot.ua → API | `GET /api/v1/integrations/registry/<номер>/` → `demo: false` |
| `APIFY_TOKEN` | `core/settings.py:331`; `integrations/providers.py:371` | conditional | E:53 (placeholder!), D:78 | Empty → `demo: true`; the actor is still `YOUR_ACTOR_ID` in the code (03-C2) — the import will not work without an edit | apify.com → Settings → Integrations | `python manage.py import_lot …` through Apify |

### Business parameters (tuning, all have a reasonable default)

| Name | Where it is read | Prod? | In template? | Default | How to check |
|---|---|---|---|---|---|
| `THROTTLE_ANON_RATE` | `core/settings.py:214` | no | — | `60/hour` | The 61st anonymous request → 429 |
| `THROTTLE_USER_RATE` | `core/settings.py:215` | no | — | `300/hour` | — |
| `THROTTLE_EXPENSIVE_RATE` | `core/settings.py:216` | no | — | `10/hour` (VIN/registries) | The 11th request of a report → 429 |
| `THROTTLE_MESSAGES_RATE` | `core/settings.py:237` | no | — | `30/hour` (only the start of a dialog, 06-S6) | — |
| `THROTTLE_CONTACT_RATE` | `core/settings.py:238` | no | — | `20/hour` (showing the phone) | — |
| `AUCTION_DEFAULT_MEMBER_TYPE` | `core/settings.py:306`; `pricing/views.py:32` | no | — | `broker`; the serializer has its own default and overrides it (02-C11) | — |
| `ANTISPAM_MODE` | `core/settings.py:312`; `messaging/services.py:113`; `local_listings/serializers.py:212,268` | no | — | `soft`. `hard` makes starting a dialog give 500 (06-Q1) — do not turn on | — |
| `SELLER_BADGE_THRESHOLD` | `core/settings.py:316`; `deals/services.py:147`; `local_listings/serializers.py:100` | no | — | `3` | — |
| `LOCAL_LISTING_MAX_ACTIVE` | `core/settings.py:320`; `local_listings/serializers.py:192` | no | E:73 # | `10`. The rules page shows the literal `{LOCAL_LISTING_MAX_ACTIVE}` (11-C6) | — |
| `LOCAL_LISTING_MAX_PHOTOS` | `core/settings.py:322`; `local_listings/views.py:279` | no | — | `15` (the frontend is hardcoded to 15, 10-C2) | — |
| `LOCAL_LISTING_PHOTO_MAX_SIZE_MB` | `core/settings.py:323`; `local_listings/views.py:280` | no | — | `8` (the frontend «up to 8 MB», nginx `client_max_body_size 20M`) | — |
| `LOCAL_LISTING_EXPIRY_DAYS` | `core/settings.py:324`; `local_listings/models.py:191` | no | — | `30` (the rules write «30 днів» as text, 11-C7) | — |

### GitHub Actions secrets (not `.env`)

| Name | Where | Prod? | What |
|---|---|---|---|
| `SSH_HOST`, `SSH_USER`, `SSH_KEY`, `SSH_PORT` | `.github/workflows/ci-cd.yml:187-190` | conditional (auto-deploy) | Access to the server; the job calls the external `/opt/autoforyou/redeploy.sh`, which is not in the repo (12-C4) |

**Total:** 55 `.env` variables (43 are read by Django in `core/settings.py`, 7 — by Compose/scripts, 5 — by the frontend), plus 2 service variables (`CI`, `NODE_ENV`) and 4 GitHub Actions secrets.
Absent from the templates are 13: `THROTTLE_*` (5), `AUCTION_DEFAULT_MEMBER_TYPE`, `ANTISPAM_MODE`, `SELLER_BADGE_THRESHOLD`, `LOCAL_LISTING_MAX_PHOTOS`, `LOCAL_LISTING_PHOTO_MAX_SIZE_MB`, `LOCAL_LISTING_EXPIRY_DAYS`, `NEXT_PUBLIC_DEMO_MODE`, `PORT` (`INTERNAL_API_URL` and `E2E_BASE_URL` are not needed in the template; `S3_REGION` is not in D, `COMPOSE_PROJECT_NAME` is not in D, `frontend/.env.example` does not exist — 12-C9).

Variables that will be needed after fixing the C-findings (they are not in the code now): `APIFY_ACTOR_ID`, `VIN_REPORT_PROVIDER`, `AUCTION_HISTORY_PROVIDER`, `NBU_MODE`/`NBU_API_URL`, `TELEGRAM_MODE`, `TELEGRAM_BROKER_CHAT_ID`, `CAPTCHA_*` (Turnstile), `SENTRY_DSN`, `JWT_ACCESS_MINUTES`/`JWT_REFRESH_DAYS`, `HSTS_*`, `DOMAIN` (nginx template), `REDIS_PASSWORD`, `S3_PUBLIC_URL`, `CELERY_EAGER`, `PASSWORD_RESET_TIMEOUT`, `LEGACY_CARS_API_ENABLED`, `CARVERTICAL_API_KEY`.

## (`б`) Admin models that the owner fills in

| # | Model | Admin path | What to fill in | Placeholder now? | How to check |
|---|---|---|---|---|---|
| 1 | `AuctionFeeTier` | `/admin/pricing/auctionfeetier/` | Grids of the buyer fee Copart/IAAI by participant type (broker/public), payments, title; `valid_from` | yes — baseline grids from `2026-01-01` (`pricing/management/commands/seed_auction_fees.py:15,53-171`, 02-C10) | The calculation on `/calculator` for $5000 matches the auction price list; the tests use their own seed (13-C3) |
| 2 | `AuctionFixedFee` | `/admin/pricing/auctionfixedfee/` | Gate / environmental / virtual bid by auction and title | yes — baseline (`seed_auction_fees.py:154,168`) | The fee lines in the calculator breakdown |
| 3 | `UsLandRoute` | `/admin/pricing/uslandroute/` | The cost «auction location → US port» | yes — placeholder ($500) (`pricing/management/commands/seed_rates.py:46-78`, 02-C9) | The line «Доставка по США» (US delivery); when periods overlap the old record is taken (02-Q4) — do not create overlapping ones |
| 4 | `OceanFreightRate` | `/admin/pricing/oceanfreightrate/` | Freight «US port → EU port» | yes (`seed_rates.py:46-78`) | The line «Фрахт» (Freight). The EU ports are only Klaipeda/Gdansk (02-C4) |
| 5 | `EuToUaDeliveryRate` | `/admin/pricing/eutouadeliveryrate/` | Delivery «EU port → Ukraine» | yes ($350) | The EU→UA delivery line; delivery within Ukraine to a city does not exist |
| 6 | `CustomsExciseRate` | `/admin/pricing/customsexciserate/` | Excise EUR/100 cm³ by fuel and volume, EV EUR/kWh, duty, VAT | yes — `# ПРОВЕРИТЬ по действующему законодательству` (CHECK against current legislation); HEV/PHEV «уточнить у брокера» (clarify with the broker) (`seed_rates.py:110-111`, 02-C14) | Check against the Customs Code / the Tax Code; the calculation for petrol 2.0 and EV |
| 7 | `PensionFundBracket` | `/admin/pricing/pensionfundbracket/` | Thresholds (in UAH) and rates of the pension contribution | yes — thresholds from `LIVING_WAGE_UAH = 3028` × 165/290 in the seed (`seed_rates.py:31,134-140`, 02-C7), `# ПРОВЕРИТЬ` (CHECK) (`pricing/models.py:197`) | Check against the current subsistence minimum; the calculation at the bracket borders (02-Q2) |
| 8 | `ExchangeRate` | `/admin/pricing/exchangerate/` | Usually nothing — the NBU loads daily at 09:00 (beat) | yes — the demo rate 41.50 / 0.92 from the seed without a mark (`seed_rates.py:82-89`, 02-C8) | A record for today with the NBU rate; `python manage.py fetch_nbu_rates` (or the beat task) |
| 9 | `PromotionTariff` | `/admin/local_listings/promotiontariff/` | Prices and terms of RENEW / BUMP / TOP | yes — 49/29/99/299 UAH from the migration (`local_listings/migrations/0004_seed_promotion_tariffs.py:3-13`, 05-C1); there is no `valid_from/valid_to` (05-C2) | The «Просування» (Promotion) modal shows your prices; the table on `/refund` is hardcoded separately (11-C8) |
| 10 | `Region` | `/admin/local_listings/region/` | Check the list of regions | no — the seed `seed_regions` in `docker/entrypoint.sh:20` | The filter «Область» (Region) on `/ua` |
| 11 | `City` | `/admin/local_listings/city/` | Check/supplement the cities | no — the same seed | The choice of a city in the ad form |
| 12 | `CustomUser` | `/admin/users/customuser/` | Create a superuser (`createsuperuser`), assign `is_staff` to moderators. There is no broker role (01-S7) — the broker is now staff | — | Sign in to the admin; moderation of an ad |
| 13 | `PeriodicTask` (django-celery-beat) | `/admin/django_celery_beat/periodictask/` | Check 4 tasks: NBU 09:00, saved searches 10:00, warning 09:15, expiry 09:20 | no, but a change of time is overwritten from `CELERY_BEAT_SCHEDULE` at beat start (01-C11) | `docker compose logs celery_beat` — the tasks are dispatched |

Operational tables (not settings, maintained in work): `Vehicle`/`Listing` (import of lots), `Shipment`/`TrackingEvent`, `DealerApplication` (approve through the action, not through the `status` field — 01-Q2), `LocalListing`/`PendingLocalListingProxy` (moderation), `Report`, `Payment`.

**Settings models that are absent, but the brief requires «to fill in without code»** (input for tasks; see (`г`)):
`SiteSettings`/`CompanyDetails` (details, contacts, email for inquiries, manager contact, retention period of personal data), `BrokerNotificationSettings` (the broker's chat_id, recipient of requests), the request model after the calculation, notification templates (email/in-app/Telegram), calculator settings (the warning text, form defaults, the age coefficient, the subsistence minimum), the reference of ports, the tariffs `listing_unlock`/`listing_vip`, the flag «tariffs verified» (`is_estimate`/demo banner), `IntegrationStatus`, the publication flags for the Telegram channel, `LegalDocument` (version/date/«approved by a lawyer»).

## (`в`) External accounts

| Service | What to set up | What to get → where | Note |
|---|---|---|---|
| Telegram — bot | A bot in @BotFather (**revoke the current token, 12-S1**) | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME`; generate `TELEGRAM_WEBHOOK_SECRET`; run `python manage.py set_webhook` at `https://домен/api/v1/telegram/webhook/` | Without HTTPS the webhook does not work (12-S2) |
| Telegram — public channel | A channel, the bot is an administrator with the right to publish | `TELEGRAM_CHANNEL_ID` (`@name` or `-100…`) | Until 04-S1/07-S1 are fixed, any signed-in user can send a post by creating a `Listing` |
| Telegram — B2B channel | A closed channel for verified dealers, the bot is an admin | `TELEGRAM_B2B_CHANNEL_ID` | Mandatory, otherwise wholesale goes to the public channel (07-S2) |
| Telegram — the broker's chat | A group/personal chat of the broker for requests | chat_id — **nowhere to enter it**: there is no setting (07-C1), there are no requests (02-Q1) | Will appear after the task «request to the broker» |
| LiqPay | A merchant account (sole proprietor/LLC, requires the details #10) | `LIQPAY_PUBLIC_KEY`, `LIQPAY_PRIVATE_KEY`; in the cabinet specify `server_url` = `https://домен/api/v1/payments/liqpay/callback/` (the promotion checkout does not pass it, 06-C3) | Start with sandbox; `LIQPAY_SANDBOX=false` only after fixing 06-S1…S4 |
| SMTP | A transactional provider (Brevo, Mailgun, SES, Gmail app password) + SPF/DKIM/DMARC on the domain | `EMAIL_*`, `DEFAULT_FROM_EMAIL` | Now by default letters go to the console (01-C7) |
| NBU | No key needed | — (the URL in the code `pricing/nbu.py:29-32`) | Check that the beat task works, the demo rate of the seed is overwritten |
| NHTSA vPIC | No key needed | — (the URL in the code `integrations/providers.py:56`) | Used for VIN prefill |
| carVertical | A partner API account | the key — **nowhere to enter it**: there is no real implementation, the factory is always stub (03-C4) | After the adapter task: `CARVERTICAL_API_KEY`, `VIN_REPORT_PROVIDER` |
| Opendatabot | An API subscription | `OPENDATABOT_API_KEY` | Do not turn on until 03-S1 is fixed (the key leaks into the response) |
| Apify / lot source | An Apify account + the chosen Copart/IAAI actor (or another source) | `APIFY_TOKEN`; the actor ID — **nowhere to enter it** (`YOUR_ACTOR_ID` in `integrations/providers.py:351`, 03-C2) | The rights to data/photos — decision #11 |
| Domain / DNS | A domain, A/AAAA records to the VPS; MX/SPF/DKIM for mail | `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `SITE_URL`, `NEXT_PUBLIC_*` (rebuild the frontend) | `server_name localhost` is hardcoded in nginx (12-C3) |
| TLS certificate | Let's Encrypt (certbot / acme container) | The certificate files in the nginx volume | There is no 443 configuration (12-S2); HSTS preload — a separate decision (01-S18) |
| S3 / Cloudflare R2 | A bucket + an access key (optional) | `S3_*`, `AWS_*` | Do not turn on until 01-C1/01-C2 are fixed |
| Sentry / GlitchTip | A project (free plan) | `SENTRY_DSN` — **nowhere to enter it**, no SDK (12-S13) | After the monitoring task |
| Captcha (Turnstile/hCaptcha) | A site in Cloudflare Turnstile (free) | keys — **nowhere to enter them** (01-S5) | After the anti-bot task |
| VPS + backups | A server with Docker; external storage for dumps | GitHub SSH secrets (if auto-deploy) | There is no backup script (12-S6) |

## (`г`) Hardcoded values that prevent «filling in without code» (C-findings, deduplicated)

| № | ID | What | File:line | Where it should go |
|---|---|---|---|---|
| 1 | 01-C1 | S3 through `DEFAULT_FILE_STORAGE`/`STATICFILES_STORAGE`, removed in Django 5.1; `MEDIA_ROOT` is not set with S3 | `core/settings.py:174-191` | A `STORAGES` dictionary, `MEDIA_ROOT` always |
| 2 | 01-C2, 12-C6 | `MEDIA_URL` under amazonaws, ignores `S3_ENDPOINT_URL` (R2) | `core/settings.py:187-191` | `.env`: `S3_PUBLIC_URL` / `AWS_S3_CUSTOM_DOMAIN` |
| 3 | 01-C3, 03-C10, 04-C4, 05-C3 | The sender `noreply@autoforyou.ua` is hardcoded; `fail_silently=True` | `users/services.py:74`; `local_listings/services.py:62` | `settings.DEFAULT_FROM_EMAIL` + SMTP status |
| 4 | 01-C4, 06-C5, 07-C2 | The texts of letters, notifications (deals, messages) and of the bot/posts are hardcoded (RU/UA mixed) | `users/services.py:67-72`; `deals/services.py:53-140`; `messaging/services.py:149-153`; `telegram_bot/handlers.py:20-44,84,91,130-134`; `telegram_bot/tasks.py:57-63,75`; `telegram_bot/views.py:43` | A model of notification templates in the admin (key → text) |
| 5 | 01-C5, 04-C5 | TODO «промт 7/11» (prompt 7/11): Telegram notification to the dealer, moving lot photos to storage | `users/services.py:8,73`; `vehicles/models.py:43` | A notifications adapter; a photo storage task (after #11) |
| 6 | 01-C6, 07-C6, 12-C5 | The default `SITE_URL = https://autoforyou.ua` (in 3 places of the backend) and `DEFAULT_FROM_EMAIL` on someone else's domain | `core/settings.py:344,414`; `telegram_bot/handlers.py:87`; `telegram_bot/tasks.py:56`; `.env.example:62` | Only `.env`, without a live default; `check` when empty in production |
| 7 | 01-C7 | Email by default is console, also in production, without a «not configured» status | `core/settings.py:335-338` | A check at start / a status in the admin |
| 8 | 01-C8 | Insecure `SECRET_KEY` in the repo as a dev fallback | `core/settings.py:27` | Generation at dev start |
| 9 | 01-C9 | The lifetime of JWT 15 min / 7 days | `core/settings.py:348-349` | `.env`: `JWT_ACCESS_MINUTES`, `JWT_REFRESH_DAYS` |
| 10 | 01-C10 | HSTS 1 year, preload, subdomains | `core/settings.py:424-426` | `.env`, preload off by default |
| 11 | 01-C11 | The beat schedule in settings overwrites the changes made in the admin | `core/settings.py:368-394` | A data migration `PeriodicTask` |
| 12 | 01-C12 | The API description and `UserRoleEnum` without broker | `core/settings.py:272,276-281` | Update with the broker role |
| 13 | 01-C13 | Celery eager is tied to `DEBUG` | `core/settings.py:358-365` | `.env`: `CELERY_EAGER` |
| 14 | 01-C14 | `LANGUAGE_CODE='ru-ru'` with the Ukrainian UI | `core/settings.py:137` | `uk` / `.env` |
| 15 | 02-C1, 09-C6, 08-C6 | The text of the calculator warning with the date «янв–чер 2026» (Jan–Jun 2026), the text of the demo banner | `pricing/views.py:344-348`; `frontend/components/ui/DemoBanner.tsx:16-18` | A model of calculator settings |
| 16 | 02-C2, 02-C3, 09-C3, 08-C2, 11-C11, 12-C2 | `is_estimate=True` as a constant; the demo banner is a build flag (not passed through in Docker); «Тестові тарифи» (Test tariffs) in the footer and on the home page is static | `pricing/views.py:335,341`; `pricing/calculator.py:140`; `frontend/components/ui/DemoBanner.tsx:4`; `frontend/components/calculator/CalcBreakdown.tsx:18`; `frontend/components/layout/Footer.tsx:18-20`; `frontend/app/page.tsx:118-120`; `Dockerfile.frontend:15-19` | The sign «tariff verified» on the tariff models → `is_estimate`/`is_demo` in the API → banners by data |
| 17 | 02-C4, 04-C2 | The EU ports only Klaipeda/Gdansk in `TextChoices` (tariffs and containers) | `pricing/models.py:112-114,129-131`; `pricing/serializers.py:27`; `shipments/models.py:27-29` | A reference of ports in the admin |
| 18 | 02-C5, 09-C1 | The calculator reference lists (auctions, ports, locations, fuel; no PHEV and no battery field) in the frontend | `frontend/app/calculator/page.tsx:71-74,86-87,94-96,103-104,111-112` | Serve from the API by the active tariffs |
| 19 | 02-C6 | The formula of the age coefficient (min 1, max 15) | `pricing/calculator.py:148-155` | Parameters in `CustomsExciseRate`/customs settings |
| 20 | 02-C7 | The subsistence minimum 3028 and the multipliers 165× / 290× in the seed | `pricing/management/commands/seed_rates.py:31,134-140` | A model «subsistence minimum by dates» |
| 21 | 02-C8 | The demo rate 41.50 / 0.92 without a mark | `pricing/management/commands/seed_rates.py:82-89` | A demo adapter for the NBU, `NBU_MODE` |
| 22 | 02-C9, 02-C10 | Placeholder logistics and baseline auction grids in the seeds | `seed_rates.py:46-78`; `seed_auction_fees.py:15,53-171` | The admin + LAUNCH_CHECKLIST (section `б`) |
| 23 | 02-C11, 09-C5 | The defaults of `payment_type`/`title_type`/`member_type` in the serializer (settings are not used), the form defaults | `pricing/serializers.py:22-24`; `pricing/views.py:32,155-158`; `frontend/app/calculator/page.tsx:10-19` | One source: the calculator settings |
| 24 | 02-C12 | The NBU URL in the code | `pricing/nbu.py:29-32` | `.env` inside the adapter |
| 25 | 02-C13, 09-C2, 08-C3 | «Пошлина 10%» (duty 10%), «НДС 20%» (VAT 20%), «Акциз 50–150 €/л» (excise 50–150 €/l), the ports — as text in the frontend | `frontend/components/calculator/CalcBreakdown.tsx:35-36`; `frontend/app/page.tsx:83-90` | The rates from `rates_snapshot` / `/pricing/rates/` |
| 26 | 02-C14 | The HEV/PHEV excise «clarify with the broker» | `seed_rates.py:110-111` | The admin + a question to the owner |
| 27 | 03-C1 | Non-empty placeholders `OPENDATABOT_API_KEY`, `APIFY_TOKEN`, `LIQPAY_*` in `.env.example` turn on the real mode | `.env.example:47-48,52-53` | Empty values; a placeholder = «not configured» |
| 28 | 03-C2 | `YOUR_ACTOR_ID` of Apify in the code | `integrations/providers.py:351` | `.env`: `APIFY_ACTOR_ID` |
| 29 | 03-C3, 06-C4 | The base URLs of NHTSA, Opendatabot, LiqPay in the code | `integrations/providers.py:56,149-152`; `payments/liqpay_client.py:19-20` | Acceptable as constants; check Opendatabot |
| 30 | 03-C4, 06-C2, 07-C3, 05-C7 | There are no real/demo adapters and no switch in `.env`: VIN/BidFax — always stub, LiqPay and Telegram — direct calls; the checkout without keys is not blocked | `integrations/providers.py:244-249`; `payments/liqpay_client.py:33-40`; `local_listings/views.py:393-441`; `telegram_bot/tasks.py:72`; `telegram_bot/views.py:109`; `integrations/tasks.py:88` | Provider interfaces + `*_PROVIDER`/`*_MODE` in `.env` |
| 31 | 03-C5, 07-C5 | No integration status in the admin | `integrations/admin.py:1-19` | A model/page `IntegrationStatus` |
| 32 | 03-C6 | The cache of VIN/registries is forever | `integrations/views.py:50,103,165-167` | `.env`: `VIN_REPORT_CACHE_DAYS`, `REGISTRY_CACHE_DAYS` |
| 33 | 03-C7 | Demo rows (`Toyota`, `Copart Dallas`, 8500) in the responses | `integrations/providers.py:34-49,136-141,171,196` | Remove the fake fields, `configured: false` |
| 34 | 03-C8, 04-C3 | Import fallbacks `year=2000`, `Unknown`, `petrol`, `price=0`, `in_transit`, `retail` | `integrations/providers.py:281-283,293`; `integrations/importer.py:38-45,60-70` | Reject / draft; the channel — a setting |
| 35 | 03-C9 | Timeouts 10/60/15 s | `integrations/providers.py:82,209,358`; `upload_lot_photos.py:59` | `.env` (desirable) |
| 36 | 04-C1 | The rates of the legacy calculator | `cars/views.py:34-42` | Do not touch by the owner's decision; the flag `LEGACY_CARS_API_ENABLED` |
| 37 | 04-C6, 10-C4 | The page size 20 (backend and frontend) | `core/settings.py:241`; `frontend/app/ua/LocalCatalogGrid.tsx:6` | Frontend — by `next`/`count` |
| 38 | 05-C1 | Placeholder promotion prices without a demo mark | `local_listings/migrations/0004_seed_promotion_tariffs.py:3-13`; `local_listings/views.py:383-390` | The flag `is_demo` + LAUNCH_CHECKLIST |
| 39 | 05-C2 | `PromotionTariff` without `valid_from/valid_to` | `local_listings/models.py:38-51` | Period fields |
| 40 | 05-C4 | The warning «in 3 days» | `local_listings/tasks.py:16` | `.env`: `LOCAL_LISTING_EXPIRY_WARN_DAYS` |
| 41 | 05-C5, 10-C6 | The limit of 10 ads in the mailing, «once a day» (and the text on the frontend) | `saved_searches/tasks.py:33`; `core/settings.py:380-383`; `SaveSearchButton.tsx:94` | `.env` / settings |
| 42 | 05-C6, 06-C10, 12-C1 | Variables are read by the code, but absent from `.env*.example` | `core/settings.py:214-238,306-324` | Both templates + LAUNCH_CHECKLIST (see (`а`)) |
| 43 | 06-C1 | There is no price of `listing_unlock`/`listing_vip` — the amount comes from the client | `payments/serializers.py:18-26` | A model of tariffs in the admin |
| 44 | 06-C3 | The promotion checkout does not pass `server_url`/`result_url` | `local_listings/views.py:436-441` | From `SITE_URL` / `LIQPAY_SERVER_URL` |
| 45 | 06-C6 | The text of the anti-spam warning | `messaging/views.py:118-121` | Acceptable; optionally — the admin |
| 46 | 06-C7 | The limit of 50 notifications | `notifications/views.py:15` | DRF pagination |
| 47 | 06-C8, 07-C1 | The recipient of import dialogs is «the first is_staff»; the broker's chat_id for requests is absent | `messaging/services.py:17-18` | The broker role + `BrokerNotificationSettings` (`TELEGRAM_BROKER_CHAT_ID`) |
| 48 | 06-C9 | The currency of `Payment` is USD by default, the list of currencies is in the code | `payments/models.py:48`; `payments/serializers.py:7` | The currency from the tariff |
| 49 | 07-C4 | `set_webhook` installs the webhook without a secret | `telegram_bot/management/commands/set_webhook.py:27,41` | `CommandError` with an empty secret; the URL from `SITE_URL` |
| 50 | 07-C7 | A pause of 3 s and retries of posting | `telegram_bot/tasks.py:10,16` | Celery `rate_limit` from settings |
| 51 | 07-C8 | The rules «what to publish to the channel» in the signal | `telegram_bot/signals.py:9-11`; `core/settings.py:409-410` | The publication flags in the admin |
| 52 | 08-C1, 08-C7, 11-C1, 11-C2 | There are no details and contacts in the footer; `[вписати…]` (fill in) in the rules; the email for inquiries `[… заповнити]` (fill in); «Зверніться до менеджера» (Contact the manager) without a contact | `frontend/components/layout/Footer.tsx:9-20`; `frontend/app/rules/page.tsx:110`; `frontend/app/privacy/page.tsx:77`; `frontend/app/terms/page.tsx:80`; `frontend/app/refund/page.tsx:116`; `frontend/app/me/shipments/page.tsx:49` | A singleton `SiteSettings`/`CompanyDetails` in the admin → SSR |
| 53 | 08-C4 | The bot name `@AUTO_F_Y_bot` and «30 хвилин» (30 minutes) | `frontend/app/me/telegram/page.tsx:107,109` | From the link-token response (`expires_at`) / `TELEGRAM_BOT_USERNAME` |
| 54 | 08-C5, 09-C4, 11-C9, 10-C7 | The fallbacks `http://localhost:8000` and `https://autoforyou.ua` in 8+ frontend files; a duplicate of the base URL | `frontend/api/client.ts:1`; `frontend/lib/auth-context.tsx:6`; `frontend/lib/server-api.ts:10`; `frontend/app/page.tsx:7`; `frontend/next.config.ts:6`; `frontend/app/layout.tsx:8`; `frontend/app/listings/[id]/page.tsx:8-9`; `frontend/app/robots.ts:3`; `frontend/app/sitemap.ts:6`; `frontend/app/local/[id]/page.tsx:8-18` | A single `lib/config.ts`, a build error without variables |
| 55 | 08-C8 | The hosts of Copart/IAAI/CDN in `remotePatterns` | `frontend/next.config.ts:27-33` | `.env` (a list of hosts) |
| 56 | 10-C1 | The banner «Тестовий режим (SANDBOX)» (Test mode) always shown | `frontend/components/.../PromoteModal.tsx:70-74` | The flag `sandbox` from the API |
| 57 | 10-C2, 11-C6, 11-C7 | The C2C limits in the frontend: 15 photos, 8 MB, the literal `{LOCAL_LISTING_MAX_ACTIVE}`, «30 днів» (30 days) | `LocalListingForm.tsx:14,31,36`; `PhotoUploadBlock.tsx:67,72,99`; `frontend/app/rules/page.tsx:95,33` | The public `/config/` from settings |
| 58 | 10-C3 | The maximum year 2026 in the form | `LocalListingForm.tsx:248` | `new Date().getFullYear()+1` |
| 59 | 10-C5 | The reference lists of fuel/gearbox/body are duplicated in 4 places | `LocalListingCard.tsx:5-10`; `LocalListingFilters.tsx:89-135`; `LocalListingForm.tsx:262-298`; `LocalListingDetail.tsx:15-27` | `lib/labels.ts` or choices from the API |
| 60 | 11-C3 | The retention period `[X] років` (years) | `frontend/app/privacy/page.tsx:85` | `SiteSettings` / `DATA_RETENTION_YEARS` |
| 61 | 11-C4 | `[дата — заповнити]` (date — fill in) in 4 documents | privacy:101; terms:85; refund:140; cookies:159 | `LegalDocument.updated_at`/version |
| 62 | 11-C5 | The banners «Шаблон — потребує перевірки юристом» (Template — needs review by a lawyer) shown publicly | privacy:11-13; terms:11; rules:11-14; refund:11-13; cookies:11-13 | The flag `LEGAL_DOCS_APPROVED` |
| 63 | 11-C8 | The table of paid services on `/refund` is hardcoded | `frontend/app/refund/page.tsx:27-47` | Render from `PromotionTariff` |
| 64 | 11-C10 | `NEXT_PUBLIC_SITE_URL` is baked in at build — a rebuild is needed when the domain changes | `Dockerfile.frontend:18-19` | An item of LAUNCH_CHECKLIST (or a runtime config) |
| 65 | 12-C3 | `server_name localhost` and the certificate paths in nginx | `nginx/nginx.conf:11,57-58` | The nginx template + `DOMAIN` in `.env` |
| 66 | 12-C4 | The deploy is tied to EC2 and the external `/opt/autoforyou/redeploy.sh` | `.github/workflows/ci-cd.yml:179,192` | A script in the repo, the job by a flag |
| 67 | 12-C7 | The container name `autoforyou-backend-1`; there is no `COMPOSE_PROJECT_NAME` in the Docker template | `deploy.sh:72`; `.env.docker.example` | `docker compose ps -q backend` + a variable in the template |
| 68 | 12-C8 | The dev password/key in the Docker template | `.env.docker.example:10-11,18` | Acceptable — `deploy.sh:23-38` rejects it |
| 69 | 12-C9 | There is no `frontend/.env.example` | `frontend/` | Create it |
| 70 | 12-C10 | `--timeout 120`, `client_max_body_size 20M` are not synchronized with the photo limit | `docker/entrypoint.sh:31`; `nginx/nginx.conf:13` | `GUNICORN_TIMEOUT`, the limit through the nginx template |
| 71 | 13-C1 | The tests inherit `.env`, the provider keys (except Telegram) are not zeroed | `core/settings.py:14,302,328,331,406-407` | Zero under `_testing` / `settings_test` |
| 72 | 13-C2 | With `REDIS_URL` and `DEBUG=false` the tests clean the live Redis and send tasks to the broker | `core/settings.py:145-156,358-365` | LocMem + eager in tests |
| 73 | 13-C3 | The tests depend on the placeholder values of the seeds | `pricing/tests.py:711-758`; `tests/test_e2e.py:222-239` | Document it: the tests do not depend on the admin data |
| 74 | 13-C4 | The E2E depend on the data of the stack, there are no fixtures | `docker/entrypoint.sh:20-22`; `frontend/e2e/home.spec.ts:4-7` | Fixtures in `globalSetup` |
| 75 | 13-C5 | Playwright `baseURL` by default `http://localhost`, there is no `webServer` | `frontend/playwright.config.ts:25` | A check of the readiness of the stack |

**Total: 122 C-IDs from 13 reports → 75 unique rows.** Rows 29, 45 and 68 are «acceptable», they can be left out of the tasks.

## (`д`) Owner's decisions that are not data

| # | Question | What it blocks | Source |
|---|---|---|---|
| 1 | **Issue #10 — the legal entity's details:** who is the owner of personal data and the seller of paid services (sole proprietor/LLC, name, «ЄДРПОУ»/«РНОКПП», address, email for inquiries, phone) | The policy (art. 12 of the Law), the footer, the public offer contract, the LiqPay merchant | 11-S1, 11-C1, 11-C2, 08-C1 |
| 2 | **Issue #11 — rights to Copart/IAAI photos:** hotlinking, copying to oneself, display in og:image and Telegram, attribution or placeholders | `upload_lot_photos`, remotePatterns, SEO cards, channel posts | 09-S3, 03-S5, 04-C5 |
| 3 | The retention period of personal data (years) | Policy §6, the cleanup task | 11-S6, 11-C3 |
| 4 | Is the broker's tariff grid (`GET /pricing/rates/`) a trade secret | Whether the endpoint is open to anonymous users | 02-S3 |
| 5 | The legacy `/api/calculate/` (decided «do not touch») — confirm: turn off by a flag or keep with `is_estimate` | The risk of an «exact» price on hardcoded rates | 04-S3, 04-C1 |
| 6 | Whether to enable HSTS `preload` and `includeSubDomains` (almost irreversible) | The production headers | 01-S18, 01-C10 |
| 7 | The composition of the calculation: the broker's services/commission, delivery within Ukraine to a city, customs value (with delivery to the border or without), the breakdown of the HEV/PHEV excise | The structure of the tariff models | 02-Q7, 02-C14, 09-Q5 |
| 8 | Whether a separate moderator role is needed or the broker/admin moderate | The role model | 05 (Result), 01-S7 |
| 9 | The captcha provider (Turnstile / hCaptcha) and the SMTP provider | The tasks of stages 1 and 3 | 01-S5, 01-C7 |
| 10 | The legal review of the documents (removal of the «Template» banners) | The flag `LEGAL_DOCS_APPROVED` | 11-C5 |
| 11 | Where to keep copies of the backups outside the server | The backup task | 12-S6 |
