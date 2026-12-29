# Audit: Package 12 «Infrastructure»

Date: 2026-09-25. Branch `finish-site`. The code was not changed, the containers were not started.
The real `.env` / `frontend/.env.local` were not read, only their tracking in git was checked.

## Composition

| File | Lines | Purpose |
|---|---|---|
| `Dockerfile` | 6 | Node image from the root (`node server.js`). The root has neither `package.json` nor `server.js`, so the file is dead |
| `Dockerfile.backend` | 33 | Django: two-stage build on python:3.12-slim. Used for the services backend, bot, celery_worker and celery_beat |
| `Dockerfile.frontend` | 34 | Next.js: three stages (deps, build, runtime) on node:20-alpine, started through `npm start` |
| `docker-compose.yml` | 145 | 8 services: db (postgres:18), redis, backend, frontend, bot, celery_worker, celery_beat, nginx. There are no other compose files |
| `docker/entrypoint.sh` | 33 | migrate → seed_* → collectstatic → gunicorn |
| `docker/bot_entrypoint.sh` | 8 | `run_bot`, or exit 0 if there is no token |
| `nginx/nginx.conf` | 62 | Proxy `/api` and `/admin` to the backend, `/` to the frontend, serving `/static` and `/media`. Only port 80 |
| `deploy.sh` | 75 | Pre-flight checks of variables, then `docker compose up -d` |
| `.github/workflows/ci-cd.yml` | 192 | Jobs: backend, frontend, e2e (stack in Docker + Playwright) and deploy (SSH to AWS EC2) |
| `.env.example` | 73 | Template for production |
| `.env.docker.example` | 93 | Template for the local Docker stack |
| `requirements.txt` | 25 | 19 pinned top-level dependencies |
| `frontend/package.json` | 33 | Next 16.2.9, React 19.2.4; devDependencies are specified with `^` (there is a lock file) |
| `ruff.toml` | 19 | Rules E, F, I; E501 is disabled |
| `.gitignore` | 53 | Root |
| `frontend/.gitignore` | 47 | Frontend |
| `.dockerignore` | 20 | Context of the backend |
| `frontend/.dockerignore` | 8 | Context of the frontend |
| `DEPLOY_NOTES.md` | 266 | Only a cross-check |

There are no models and no endpoints in the package. Related files read point by point: `core/settings.py` (security sections, Celery, S3), `core/__init__.py`, `frontend/next.config.ts`.

**Check through `git ls-files`.** The files `.env`, `frontend/.env.local`, `db.sqlite3`, `dump.sql`, `backups/`, `pgdata/`, `media/` do not get into git; they are ignored by `.gitignore:14,15,30-41` and `frontend/.gitignore:34`. A search of the history (`git log --all --diff-filter=A`) also found nothing. Locally these files exist (`pgdata/` 51 MB, `dump.sql` 352 KB, `backups/*.sqlite3`, `backups/win_dump.sql`), but they are ignored.
**However, git tracks `.claude/settings.local.json`, although `.claude/` is in `.gitignore:44`, and it contains a real Telegram bot token (12-S1). The repository is public: `gh repo view` shows `PUBLIC`.**

## Functions

| Function | State | File:lines | Comment |
|---|---|---|---|
| Building the backend image | done | `Dockerfile.backend:1-33` | Multi-stage, but the image runs as root, and `COPY . .` picks up extra things (12-S4) |
| Building the frontend image | partly | `Dockerfile.frontend:1-34` | Works. Inside it is root, the runtime gets all `node_modules` together with dev dependencies, `NEXT_PUBLIC_DEMO_MODE` is not passed through |
| Root `Dockerfile` | broken | `Dockerfile:1-7` | Refers to `package.json` and `server.js` that do not exist in the root |
| Compose: Postgres | done | `docker-compose.yml:4-23` | The port is open only on `127.0.0.1:5433`, the password is mandatory (`:?`), there is a healthcheck |
| Compose: Redis | partly | `docker-compose.yml:26-28` | Not exposed outside. No healthcheck, volume or password (the network is internal) |
| Compose: Celery worker + beat | done | `docker-compose.yml:85-124` | Present. beat works with DatabaseScheduler. Neither has a healthcheck nor a dependency on migrations |
| Compose: bot | done | `docker-compose.yml:70-82`, `docker/bot_entrypoint.sh:1-8` | Without a token it correctly exits with exit 0 |
| Gunicorn | partly | `docker/entrypoint.sh:28-33` | sync workers, timeout 120, no `--max-requests` and `--graceful-timeout` |
| Starting the stack on a Windows machine | broken | `docker/entrypoint.sh` (CRLF), no `.gitattributes` | backend in a restart loop (12-Q14) |
| Migrations and seeds at start | done | `docker/entrypoint.sh:5-22` | Seed errors are now visible in the log |
| Static files and media | partly | `nginx/nginx.conf:16-27`, `docker-compose.yml:43-44,133-134` | Served. Media is public, without `nosniff` |
| HTTPS / TLS | missing | `nginx/nginx.conf:54-61` | Only a commented-out draft |
| HSTS / CSP / security headers | partly | `core/settings.py:419-431` | Set only by Django responses (`/api`, `/admin`). For the Next.js pages they are absent, there is no CSP anywhere |
| Upload size limit | done | `nginx/nginx.conf:13` | 20M |
| Healthchecks | partly | `docker-compose.yml:17-22,46-51` | Only db and backend have them, and for backend it is a TCP check |
| Postgres backups | missing | — | There is no script, no schedule, no rotation, no restore check |
| Error monitoring (Sentry etc.) | missing | `requirements.txt` | There is no sentry-sdk, `LOGGING` in settings is not configured |
| Logging without personal data | partly | `docker/entrypoint.sh:32`, nginx by default | Access logs write the full URL with the query string and the IP. There is no log rotation |
| deploy.sh (for any VPS) | broken | `deploy.sh:8-19,72` | Does not read `.env`, so without `export` it always fails. The container name is hardcoded |
| CI: backend (ruff, check, makemigrations --check, migrate, test, openapi) | done | `ci-cd.yml:11-77` | Postgres 16, while compose has 18 |
| CI: frontend (lint, tsc, build) | done | `ci-cd.yml:80-103` | — |
| CI: e2e (full stack in Docker + Playwright) | done | `ci-cd.yml:106-175` | — |
| CI: required checks | done | GitHub branch protection | `required_status_checks`: Backend checks, Frontend checks, E2E tests |
| CI: deploy | broken | `ci-cd.yml:178-192` | On main it fails on every push: `dial tcp ***: i/o timeout` (the last 5 runs are red) |
| Templates `.env*.example` | partly | `.env.example`, `.env.docker.example` | A number of variables are missing (12-C1). There is no `frontend/.env.example` |
| Pinned versions | partly | `requirements.txt:1-25`, `package.json:17-32` | Top-level are pinned, transitive are not. Docker images on floating tags |
| Two venvs in the root | broken | `venv/`, `.venv/` | `venv/` has no celery, django_redis and gunicorn. `core/__init__.py:1` imports celery, so any `manage.py` from `venv/` fails |
| DEPLOY_NOTES.md | outdated | `DEPLOY_NOTES.md:7-20,52,146-171,227-233` | Describes SQLite, backup via dumpdata and «119 тестов» (119 tests), the bot from the terminal. Nothing about Docker, deploy.sh and HTTPS |

## Check against BRIEF.md

| Brief item | Status | Comment |
|---|---|---|
| §3 «secrets only in `.env`» | **contradicts** | The bot token lies in the tracked `.claude/settings.local.json:58` (12-S1). Other secrets are only in env: `core/settings.py:22-31,301-302,328-343`, `deploy.sh:17-43` |
| §3 HTTPS | **missing** | Only port 80 in nginx (`nginx/nginx.conf:10`), TLS is commented out (12-S2) |
| §3 HSTS, CSP and secure headers | **partly** | HSTS, X-Frame and nosniff are given only by Django. There is no CSP, there are no headers on the Next.js pages (12-S3) |
| §3 DB port not outside | matches | `docker-compose.yml:8` opens `127.0.0.1:5433`. Redis has no ports (`:26-28`) |
| §3 Postgres backups | **missing** | There is nothing (12-S6) |
| §3 logging without personal data | **partly** | There is no `LOGGING` and no filters, access logs are written with the query string and without rotation (12-S8) |
| §3 protection against brute force by IP | **contradicts (infrastructure part)** | The client IP for DRF throttling is substituted via `X-Forwarded-For` (12-S9) |
| §2 «everything is configured without code change» | **partly** | The domain in `nginx.conf:11`, defaults `autoforyou.ua` in settings, some env variables are not described in the templates (12-C1..C4) |
| §2 «the owner fills in `.env` and runs `docker compose up`» | **partly** | Without TLS, backups and with a non-working `deploy.sh` this is not enough for production |
| §4 stage 7: deployment scenario for any VPS | **contradicts** | The deployment is tied to AWS EC2 and to `/opt/autoforyou/redeploy.sh`, which is absent from the repo (`ci-cd.yml:179,192`). `deploy.sh` is broken (12-Q1) |
| §4 stage 7: domain + HTTPS, backups, error monitoring | **missing** | 12-S2, 12-S6, 12-S13 |
| §4 stage 0: stable test environment | **contradicts** | Two venvs, in `venv/` tests fail (12-Q8) |
| §5 tests green, build | matches | The mandatory CI checks are green, only deploy is red |
| `docs/LAUNCH_CHECKLIST.md` | **missing** | The file does not exist (`ls docs/` shows 00_AUDIT, BACKEND_TESTS, BRIEF, DEMO, PRODUCTION_ROADMAP, TEST_CASES, audit) |

## Security and personal data

| ID | Level | Problem | File:line | How to fix |
|---|---|---|---|---|
| 12-S1 | **critical** | The public repository contains a real Telegram bot token `<ID бота>:<токен скрыт>***` in a Bash permission line. The file is tracked despite `.gitignore:44`, in the history from commits `8904842` and `a47169c` | `.claude/settings.local.json:58` | Revoke the token in @BotFather and issue a new one, run `git rm --cached .claude/settings.local.json`. Optionally clean the history (filter-repo) |
| 12-S2 | **critical** | No HTTPS: nginx listens only on `:80`, TLS is commented out. With `DEBUG=false` Django by default has `SECURE_SSL_REDIRECT=true`, and `/api` and `/admin` redirect to a non-existent https. Behind an external TLS balancer there will be an endless redirect, because nginx overwrites `X-Forwarded-Proto $scheme` with `http` | `nginx/nginx.conf:10,35,54-61`; `core/settings.py:423,429` | A server on 443 with Let's Encrypt certificates (certbot or an acme container), redirect 80→443, certificates in a volume |
| 12-S3 | important | There is no HSTS, CSP, X-Frame-Options, nosniff, Referrer-Policy and Permissions-Policy on the Next.js HTML pages: nginx adds nothing, `next.config.ts` has no `headers()`. There is no CSP anywhere | `nginx/nginx.conf:9-62`; `frontend/next.config.ts:12-36`; `core/settings.py:424-431` | `add_header ... always` in the nginx server block, CSP via nginx or a Next middleware |
| 12-S4 | important | The line `COPY . .` bakes into the backend image `.claude/` (with the token), `pgdata/` (51 MB of Postgres data), `dump.sql` (a DB dump), `test-results/`, `.pytest_cache/`, if the build runs in the developer's working copy: `.dockerignore` does not exclude them | `Dockerfile.backend:25`; `.dockerignore:1-20` | Add to `.dockerignore` `.claude/ pgdata/ dump.sql *.sql test-results/ .pytest_cache/ .ruff_cache/ htmlcov/ .env.*` |
| 12-S5 | important | All containers run as root: there is no `USER` in any Dockerfile | `Dockerfile.backend:13-33`; `Dockerfile.frontend:24-34` | Create an unprivileged user (`useradd app` / `USER node`), give rights to `/app/media` and `/app/staticfiles` |
| 12-S6 | important | There are no Postgres backups: no `pg_dump` script, no service or cron in compose, no rotation, no restore check. DEPLOY_NOTES describes only copying `db.sqlite3` and `dumpdata` | `docker-compose.yml:4-23`; `DEPLOY_NOTES.md:7-20,146-149` | A service or cron with `pg_dump -Fc`, rotation (7 daily and 4 weekly), a copy outside the server, a `restore` script and a monthly test restore |
| 12-S7 | desirable | `/media/` is served to everyone without an access check and without `X-Content-Type-Options: nosniff`, including `tracking_photos/` (the photos of the client's delivery tracking) | `nginx/nginx.conf:24-27`; `shipments/models.py:87` | `add_header X-Content-Type-Options nosniff`. Serve private files through X-Accel-Redirect after the rights check |
| 12-S8 | important | Logs with personal data and without rotation. The gunicorn access log and the nginx log by default write the full URL with the query string and the IP, and the query may contain an email, a phone or tokens. Django has no `LOGGING`, compose has no `logging:` (json-file grows without limits) | `docker/entrypoint.sh:32`; `nginx/nginx.conf` (no `log_format`); `docker-compose.yml` (no `logging`) | Own `log_format` without `$args`, `logging: {driver: json-file, options: {max-size: 10m, max-file: "5"}}`, `LOGGING` with a personal-data filter |
| 12-S9 | important | Throttling is bypassed by substituting the IP. nginx appends `X-Forwarded-For` (`$proxy_add_x_forwarded_for`), and DRF has no `NUM_PROXIES`, so the identifier is the whole client string of XFF. It can be changed in every request | `nginx/nginx.conf:34,45`; `core/settings.py:219-240` (no `NUM_PROXIES`) | `'NUM_PROXIES': 1` in `REST_FRAMEWORK`, in nginx `proxy_set_header X-Forwarded-For $remote_addr` (or real_ip behind a balancer) |
| 12-S10 | desirable | nginx has no `limit_req` on `/api/v1/auth/` and `/admin/login`, `server_tokens` is not disabled | `nginx/nginx.conf:30-39` | `limit_req_zone` and `limit_req` for auth, `server_tokens off` |
| 12-S11 | desirable | CI has no `permissions:` (the GITHUB_TOKEN has default rights), actions are pinned by tags, not by SHA, `pip install ruff` without a version, no `pip-audit`/`npm audit`, no Dependabot | `.github/workflows/ci-cd.yml:1-9,39,49,185` | `permissions: contents: read`, pin ruff, add a job of dependency audit and `dependabot.yml` |
| 12-S12 | desirable | Redis without a password. It is not exposed outside, but any container in the network has full access | `docker-compose.yml:26-28` | `--requirepass ${REDIS_PASSWORD}` and the password in `REDIS_URL` |
| 12-S13 | important | There is no error monitoring: no sentry-sdk or an analogue, no alerts either. Brief, stage 7 | `requirements.txt:1-25`; `core/settings.py` (no `LOGGING`/`SENTRY_DSN`) | `sentry-sdk` (or GlitchTip, free) via `SENTRY_DSN` from `.env`, `send_default_pii=False` |

## Readiness for configuration

| ID | What is hardcoded / stub / TODO / placeholder / demo data | File:line | Where to move |
|---|---|---|---|
| 12-C1 | Variables that the code reads but that are in none of the `.env*.example`: `ANTISPAM_MODE`, `AUCTION_DEFAULT_MEMBER_TYPE`, `LOCAL_LISTING_EXPIRY_DAYS`, `LOCAL_LISTING_MAX_PHOTOS`, `LOCAL_LISTING_PHOTO_MAX_SIZE_MB`, `SELLER_BADGE_THRESHOLD`, `THROTTLE_ANON_RATE`, `THROTTLE_USER_RATE`, `THROTTLE_CONTACT_RATE`, `THROTTLE_EXPENSIVE_RATE`, `THROTTLE_MESSAGES_RATE`. In addition, `S3_REGION` is not in `.env.docker.example` | `core/settings.py:312` etc.; `.env.example`; `.env.docker.example` | Describe in both templates and in `docs/LAUNCH_CHECKLIST.md` |
| 12-C2 | `NEXT_PUBLIC_DEMO_MODE` is used in the frontend (`components/ui/DemoBanner.tsx`), but it is not in the templates and is not passed as a build arg, so in Docker the demo banner cannot be enabled | `Dockerfile.frontend:15-19`; `docker-compose.yml:59-62` | `ARG`/`ENV` in Dockerfile.frontend, `args:` in compose, a line in `.env*.example` |
| 12-C3 | The domain `server_name localhost` and the certificate paths are hardcoded in nginx | `nginx/nginx.conf:11,57-58` | A template `/etc/nginx/templates/*.conf.template` (envsubst) with `DOMAIN` from `.env` |
| 12-C4 | Deployment is tied to AWS EC2 and to the external script `/opt/autoforyou/redeploy.sh`, which is absent from the repo | `.github/workflows/ci-cd.yml:179,192` | Put the redeploy script in the repo, enable the job via `vars.DEPLOY_ENABLED` / `workflow_dispatch` |
| 12-C5 | The default domain `https://autoforyou.ua` for `SITE_URL` and `noreply@autoforyou.ua` for `DEFAULT_FROM_EMAIL` | `core/settings.py:344,414`; `.env.example:62` | Leave only in `.env`, the default is empty or `localhost` |
| 12-C6 | `MEDIA_URL` for S3 is built by the template `*.s3.<region>.amazonaws.com` even when `S3_ENDPOINT_URL` (R2) is set. Links to R2 will be wrong (not verified in operation) | `core/settings.py:187-191` | Env `MEDIA_URL`/`AWS_S3_CUSTOM_DOMAIN` or calculation from the endpoint |
| 12-C7 | The container name `autoforyou-backend-1` is hardcoded, and `.env.docker.example` has no `COMPOSE_PROJECT_NAME` | `deploy.sh:72`; `.env.docker.example` | `docker compose ps -q backend` plus `COMPOSE_PROJECT_NAME` in the template |
| 12-C8 | Dev values `POSTGRES_PASSWORD=autoforyou_dev_pass` and SECRET_KEY with `REPLACE` in the Docker template. This is acceptable, `deploy.sh:23-38` cuts them off | `.env.docker.example:10-11,18` | Leave as is |
| 12-C9 | There is no `frontend/.env.example`. The frontend variables (`NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SITE_URL`, `INTERNAL_API_URL`, `NEXT_PUBLIC_DEMO_MODE`, `E2E_BASE_URL`) are not described anywhere for running without Docker | `frontend/` | Create `frontend/.env.example` |
| 12-C10 | The gunicorn parameters `--timeout 120` and `client_max_body_size 20M` are not synchronised with `LOCAL_LISTING_PHOTO_MAX_SIZE_MB` | `docker/entrypoint.sh:31`; `nginx/nginx.conf:13` | `GUNICORN_TIMEOUT` in env, the nginx limit via the template |

## Code quality

| ID | Level | Problem | File:line |
|---|---|---|---|
| 12-Q1 | important | `deploy.sh` checks shell environment variables, but does not load `.env` (there is no `set -a; . ./.env`), so the script fails with «SECRET_KEY is not set». In addition: no `git pull`, no backup before deployment, no rollback | `deploy.sh:8-19,63-75` |
| 12-Q2 | important | The deploy job is red on every push to main: 5 of the last 5 runs are `failure`, in run 36000769006 `dial tcp ***: i/o timeout`. Main constantly looks red, the real failures are not visible | `.github/workflows/ci-cd.yml:178-192` |
| 12-Q3 | desirable | The root `Dockerfile` is dead and broken (there is no `package.json` and `server.js` in the root). `docker build .` builds not what is expected | `Dockerfile:1-7` |
| 12-Q4 | important | Healthchecks are incomplete: redis, frontend, nginx, celery_worker, celery_beat and bot have none. backend checks only the TCP port, without HTTP and without the DB. nginx waits for frontend only by `service_started`. There is no `/healthz` endpoint | `docker-compose.yml:26-28,46-51,55-67,85-140` |
| 12-Q5 | desirable | celery_worker and celery_beat do not wait for migrations (they depend on db, not on backend), so beat with DatabaseScheduler may start before the tables. `collectstatic --clear` and `migrate` run in the entrypoint at every start, which creates a race on scaling | `docker-compose.yml:94-98,119-123`; `docker/entrypoint.sh:5,25` |
| 12-Q6 | desirable | Gunicorn: no `--max-requests`/`--max-requests-jitter`, `--graceful-timeout` and `--worker-tmp-dir /dev/shm`. The access log is written without its own format | `docker/entrypoint.sh:28-33` |
| 12-Q7 | desirable | All `node_modules` together with dev dependencies are copied into the frontend runtime image. PID 1 is `npm start` (it passes SIGTERM badly). `output: 'standalone'` is not used | `Dockerfile.frontend:28-34`; `frontend/next.config.ts:12` |
| 12-Q8 | important | There are two virtual environments in the root. `venv/` was created from `.venv` (`venv/pyvenv.cfg`), it has django and aiogram, but no celery, django_redis, gunicorn and kombu. `core/__init__.py:1` imports celery, so `manage.py test` via `venv/` fails. Which interpreter is selected in PyCharm is not verified (`.idea/misc.xml`: «Python 3.12 (AUTOforYOU)») | `venv/`, `.venv/`, `core/__init__.py:1` |
| 12-Q9 | desirable | Version mismatch: Postgres 16 in CI against 18 in compose. Floating tags `nginx:alpine` and `redis:7-alpine`. Transitive Python dependencies (botocore, kombu, redis etc.) are not pinned, there is no lock file or hashes | `ci-cd.yml:16`; `docker-compose.yml:5,27,128`; `requirements.txt` |
| 12-Q10 | desirable | Redis without a volume and `maxmemory`, the cache and the Celery broker share one DB `/0` | `docker-compose.yml:26-28`; `.env.example:29` |
| 12-Q11 | important | `DEPLOY_NOTES.md` is outdated and diverges from the real deployment. It describes SQLite, «откат на SQLite» (rollback to SQLite), backup via `dumpdata`, «119 тестов» and running the bot in the terminal. Nothing about `docker compose`, `deploy.sh`, HTTPS and Celery | `DEPLOY_NOTES.md:7-20,38-53,144-171,224-233` |
| 12-Q12 | desirable | nginx: `Connection 'upgrade'` is set for all requests to the frontend (it breaks keepalive, comment about HMR). `gzip_static on` without pre-compressed files, there is no regular `gzip` for text/js/css | `nginx/nginx.conf:20,48-51` |
| 12-Q14 | important | On Windows the backend container goes into a restart loop with the error `exec /app/docker/entrypoint.sh: no such file or directory` (checked by the main agent via `docker compose up -d --build`). Cause: `core.autocrlf=true`, there is no `.gitattributes` in the repository, `git ls-files --eol docker/entrypoint.sh` shows `i/lf w/crlf`. In the working copy `docker/entrypoint.sh` and `deploy.sh` have CRLF, `bot_entrypoint.sh` has LF. Because of this a fresh build of the stack cannot be started locally from Windows, and e2e was not run against it | `docker/entrypoint.sh`; `deploy.sh`; `Dockerfile.backend:31` (no `.gitattributes`) |
| 12-Q13 | desirable | `.gitignore` does not stop tracking files that were added earlier: `.claude/settings.local.json` stays in the index (see 12-S1) | `.gitignore:43-44` |

## Tests

- There are no automatic tests for the infrastructure. Indirectly CI checks it: the e2e job brings up the whole stack with `docker compose up -d --build` with `DEBUG=false` and runs Playwright (`ci-cd.yml:106-175`), the backend job checks migrations and the actuality of openapi (`ci-cd.yml:53-77`). These three checks are mandatory in branch protection.
- Not covered:
  - the behaviour of security settings in production (HSTS, SSL-redirect, `SECURE_PROXY_SSL_HEADER`): `_TESTING` turns them off in tests (`core/settings.py:418-419`);
  - `deploy.sh`;
  - backup and restore;
  - detection of the IP behind a proxy;
  - nginx headers.
- Django tests needed:
  - `override_settings(DEBUG=False, ...)`: presence of HSTS, `nosniff` and `X-Frame-Options` in the API response;
  - with `X-Forwarded-Proto: https` there is no redirect;
  - throttling is not bypassed by substituting `X-Forwarded-For` (after `NUM_PROXIES`);
  - `/healthz` answers 200 and checks the DB.
- CI and shell checks needed:
  - `shellcheck deploy.sh docker/*.sh`;
  - `docker compose config --quiet`;
  - `hadolint` for the Dockerfiles;
  - a job «backup → restore into a clean Postgres → `manage.py check`»;
  - `gitleaks`/`trufflehog` for secrets (would catch 12-S1);
  - a check that there is no CRLF in `*.sh` (12-Q14); fix: `.gitattributes` with `*.sh text eol=lf` or `sed -i 's/\r$//'` in the Dockerfile.
- Playwright scenarios needed (e2e stack):
  - the home page and the ad page return the headers `Strict-Transport-Security` (on a TLS stand), `Content-Security-Policy`, `X-Content-Type-Options`;
  - `http://` redirects to `https://`;
  - uploading a photo larger than 20 MB gives a clear error, not a 413 without text;
  - `/media/` is unavailable for private files.

## Summary (≤15 lines)

Readiness of the package is about 55%. The compose stack starts entirely, including the Celery worker, beat and the bot. The DB and Redis are not exposed outside, the CI of the three mandatory jobs is green, e2e runs on the full stack with `DEBUG=false`. The top-level dependencies are pinned, `.env`, dumps and `pgdata` did not get into git.
Critical:
- **12-S1**: the public repo contains a real Telegram bot token (`.claude/settings.local.json:58`). It must be revoked in BotFather urgently;
- **12-S2**: there is no HTTPS, nginx only on `:80`, and Django with `DEBUG=false` redirects to https, so the production scenario does not work.

Important:
- 12-S3: no CSP and no headers on the Next pages;
- 12-S4: `.dockerignore` lets `.claude`, `pgdata`, `dump.sql` into the image;
- 12-S5: the containers run as root;
- 12-S6: there are no Postgres backups at all;
- 12-S8: logs with the query string and without rotation;
- 12-S9: throttling is bypassed by substituting XFF;
- 12-S13: no Sentry;
- 12-Q1: `deploy.sh` does not read `.env`;
- 12-Q2: the deploy job is red on every push to main;
- 12-Q4: incomplete healthchecks;
- 12-Q8: `venv/` has no celery, tests fail there;
- 12-Q14: CRLF in `entrypoint.sh` and no `.gitattributes`, so the backend on Windows goes into a restart loop;
- 12-Q11: DEPLOY_NOTES is outdated (SQLite, dumpdata);
- 12-C1, 12-C2: some env variables are not described in the templates, `NEXT_PUBLIC_DEMO_MODE` is not passed through to Docker.

Stage 7 of the brief (any VPS, HTTPS, backups, monitoring, LAUNCH_CHECKLIST.md) is not done as far as infrastructure is concerned.
