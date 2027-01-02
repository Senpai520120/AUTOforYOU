# Instructions for running AUTOforYOU in production

Written in plain language. Production is a Docker stack on one VPS (Postgres, Redis, Django, Next.js, Celery, nginx, backups),
which is started by one script `./deploy.sh`. The list of what the owner must fill in is `docs/LAUNCH_CHECKLIST.md`.

---

## 1. Server requirements (VPS)

- Linux: Ubuntu 22.04 / 24.04 or Debian 12. Minimum 2 vCPU, 4 GB RAM, 40 GB disk.
- The main option under the business plan is Hetzner **CX23** (x86, `amd64`). Backup — **CAX11** (ARM, `arm64`), if CX23 is unavailable.
  Deployment works on both architectures: `deploy.sh` detects the platform itself via `uname -m` (x86_64 → `linux/amd64`,
  aarch64 → `linux/arm64`). The script rejects other architectures with an error.
- Docker Engine and Compose v2 (the command `docker compose`), `git`.
- SSH access by key. Open ports: 22 (SSH), 80 and 443.

## 2. DNS

At the registrar (or in Cloudflare) create an A record of the domain pointing to the server's IP (AAAA — if there is IPv6; `www` — optional, then `DOMAIN_WWW=true`).
Check: `nslookup your-domain` returns the server's IP. Without DNS, Let's Encrypt will not issue a certificate.

## 3. Preparing a clean server

Automatically (as root, once; a repeated run is safe):
```
sudo ./scripts/server-setup.sh
```
The script prints every action. If you do not want to run the script, do the same by hand:

1. **Docker from the official repository** — per the instructions at https://docs.docker.com/engine/install/ubuntu/ (or `/debian/`):
   packages `docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin`. Check: `docker compose version`.
2. **A user for deployment** (not root):
   `adduser deploy` and `usermod -aG docker deploy`. Put your public key into `~deploy/.ssh/authorized_keys`.
   The `docker` group gives rights close to root: add only trusted people to it.
3. **Firewall**: `ufw allow <SSH port>/tcp && ufw allow 80/tcp && ufw allow 443/tcp && ufw enable`. Find the SSH port with `sshd -T | grep ^port` (if it is not 22, do not enable ufw until you have allowed it: otherwise you will lose access). The script does this itself.
   Docker opens published ports bypassing ufw; Compose publishes outward only nginx (80/443), the DB listens on `127.0.0.1`.
4. **Automatic security updates**: `apt install unattended-upgrades`, file `/etc/apt/apt.conf.d/20auto-upgrades`:
   `APT::Periodic::Update-Package-Lists "1";` and `APT::Periodic::Unattended-Upgrade "1";`.
5. **Swap** (on 4 GB RAM and 8 containers — insurance against OOM). If `swapon --show` is empty:
   `fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile`,
   then the line `/swapfile none swap sw 0 0` in `/etc/fstab`. The size is set in the script by `SWAP_SIZE_GB` (default 2). CHECK via `docker stats` under load.
6. **`vm.swappiness`**: in `/etc/sysctl.d/99-autoforyou.conf` the line `vm.swappiness=10`, apply with `sysctl --system`. CHECK by measurement.

## 4. First run

As the `deploy` user:
```
git clone <repository address> autoforyou && cd autoforyou
cp .env.example .env   # production template; .env.docker.example — only for the local stack
```
Fill in `.env` per `docs/LAUNCH_CHECKLIST.md` (section 2). Minimum to start:
`SECRET_KEY` (random, at least 50 characters), `POSTGRES_PASSWORD` and the same password in `DATABASE_URL`, `REDIS_PASSWORD` and in `REDIS_URL`,
`DEBUG=false`, `DOMAIN`, `ALLOWED_HOSTS` (with your domain), `SITE_URL`, `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SITE_URL`, `TLS_MODE`.
The key is generated like this:
```
python3 -c "import secrets; print(secrets.token_urlsafe(64))"
```
The first deployment — only with the frozen modules and payments disabled: `C2C_PUBLIC_POSTING_ENABLED=false`, `PAYMENTS_ENABLED=false`;
`C2C_ENABLED` — by the owner's decision (`false`, until there is "seeding" of ads). Bot mode: `TELEGRAM_UPDATES_MODE` (webhook or polling).

Start:
```
./deploy.sh --build
```
The script checks `.env`, builds the images, starts the stack, waits for the services to become healthy, and checks `/healthz` and `/`.
The first backup is skipped automatically (there is no database yet). Then create an administrator:
```
docker compose exec backend python manage.py createsuperuser
```

### HTTPS (TLS_MODE=letsencrypt)
After the first `./deploy.sh --build`, when DNS already points to the server:
```
./scripts/init-letsencrypt.sh
```
(requires `TLS_MODE=letsencrypt` and `LETSENCRYPT_EMAIL` in `.env`; for a trial — `LETSENCRYPT_STAGING=true`). The script obtains the certificate and enables automatic renewal.
Until then nginx works with a temporary certificate — the browser will show a warning, this is normal. Other modes (`off`, `selfsigned`, `external`, Cloudflare) — `docs/LAUNCH_CHECKLIST.md`, section 2.3.

## 5. Regular deployment

```
./deploy.sh --pull --build
```
Order: checks → `git pull --ff-only` → DB backup (`scripts/backup.sh --now`, the path to the dump is printed) → building images with the tag
`IMAGE_TAG=<git short sha>` → nginx reloads the new templates → the new backend, then the new frontend, starts next to the old one, which is removed once the new one is healthy → celery, bot, backup → smoke test (`/healthz` and `/` via the local nginx) → result.

| Flag | What it does |
|------|-----------|
| `--pull` | `git pull --ff-only` before deployment |
| `--build` | rebuild the images (after `--pull` it is almost always needed) |
| `--skip-backup` | do not make a backup (only consciously) |
| `--recreate` | stop the old containers before starting the new ones (the site is down for a minute or two): for a migration that the old code cannot work with |
| `--rollback` | return to the previous images |
| `--smoke-e2e` | after deployment run Playwright `@smoke` (requires node and `npm ci` in `frontend/`) |

`.env` is taken from the script's folder; another file — `DEPLOY_ENV_FILE=path ./deploy.sh`. The files and the Compose project name are read from the standard
`COMPOSE_FILE` and `COMPOSE_PROJECT_NAME`. If `CLOUDFLARE_PROXY=true` is enabled in `.env`, the script first updates the Cloudflare IP ranges.
The frozen modules (`LOTS_ENABLED`, `B2B_ENABLED`, `DEALERS_ENABLED`, `SHIPMENTS_ENABLED`, `VIN_REPORTS_ENABLED`) with `DEBUG=false`
trigger a warning, but not a stop. The permissions of the volumes `media`, `private_media`, `static` for the unprivileged user are set by the
`volume_init` service on every start — `chown` by hand is not needed.
The switch needs room for a second backend or frontend: with less than `DEPLOY_OVERLAP_MIN_MB` (default 600) of free memory that service is restarted with a gap, and the log says so. A change of nginx in `docker-compose.yml` or of its variables in `.env` recreates nginx (a few seconds without the site), as does a change of `db`/`redis`. The first deploy with this script is the old way if it was run with `--pull` by the previous version of `deploy.sh` (bash keeps reading the old file); the automatic deploy pulls first and runs the new one.
On a weak machine (HDD, little memory) set `DEPLOY_SEQUENTIAL_BUILD=1`: images are built one after another instead of in parallel, which keeps the running site reachable.

## 6. Rollback

If startup or the smoke test fails, `deploy.sh` itself brings up the images of the previous deployment (the tag is in `.deploy/previous_tag`).
`previous_tag` and `current_tag` change only after a successful smoke test: a failed deployment leaves them as they were.
A parallel run is blocked (`flock` on `.deploy/lock`): a second `./deploy.sh` exits immediately with «деплой уже идёт».
The scripts `backup.sh`, `restore.sh` and others take the image tag from `.deploy/current_tag`, only if `COMPOSE_CMD` is not set (with a foreign compose project, for example e2e, the tag is not substituted).
By hand: `./deploy.sh --rollback` (a repeated run will return it back).
After a successful deployment only the images of the current and previous tags are kept: older tags and dangling layers are removed by `deploy.sh` itself, so the server's disk does not fill up.

> ⚠ Rolling back images **does not roll back data or DB migrations.** If a new migration has already been applied, and the old code does not work with it, you need to restore the database from the dump the script made before deployment: `./scripts/restore.sh <dump>` (section 7).

**Rule of backward-compatible migrations.** Each migration must work with both the old and the new code. Therefore a field or table is first
stopped being used in the code (release 1: add the new one, the code writes to both places), and is deleted in a separate release, when the new code is already
in production. Then `--rollback` is safe without restoring the DB. Renaming a column means "add new + move + delete old" across three releases.

## 7. Backups and restore (task 7.4)

The `backup` service makes a Postgres backup every night; before changes `deploy.sh` makes one more. By hand:
```
./scripts/backup.sh --now
```
File `backups/autoforyou_ДАТА_ЧЧММ.dump` (+ `.sha256`, media archive). Setup, an off-server copy, encryption and restore verification
(`./scripts/backup-verify.sh`) are described in `docs/LAUNCH_CHECKLIST.md`, sections 2.10 and 7.7.

Media archives are full copies of every photo: only the newest `BACKUP_KEEP_MEDIA` (2) stay in `backups/`, and an older one is deleted
only after a newer one is verified and, with off-server copies on, sent. Older media is only in the off-server storage, so without
`BACKUP_S3_BUCKET` a dump older than the kept archives has no media of its date.

> ⚠ The `backups/` folder never gets into git or into the images — this is correct, it holds personal data.

Restore (stops the services, makes a safety dump, asks for confirmation):
```
./scripts/restore.sh backups/autoforyou_ДАТА_ЧЧММ.dump [--media backups/autoforyou-media_ДАТА_ЧЧММ.tar.gz]
```
The `BACKUP_DIR` folder can be created by any user: the `backup` container is given the `DAC_OVERRIDE` capability to write into someone else's folder, and nothing more
(root is read-only, `cap_drop: ALL`). Files inside are created by root with rights 600; to read them from the host, use `sudo`.
Before a restore a `pre-restore_*.dump` appears (the state of the database before the rollback): the only path to "undo the rollback". Delete it manually
when you are sure the restored site works (usually after a few days). It contains personal data — do not copy it and do not keep it longer than needed.
For a file from the cloud (`.dump.gpg`) you need `BACKUP_ENCRYPTION_PASSPHRASE` in `.env`; keep it outside the server.

## 8. Logs and state

```
docker compose ps                       # statuses and health
docker compose logs --tail 100 backend  # last lines (frontend, nginx, celery_worker, bot, ...)
docker compose logs -f nginx            # follow in real time
docker stats                            # container memory and CPU
```
The log size is limited (`LOG_MAX_SIZE`, `LOG_MAX_FILES`). Monitoring `/healthz` from outside — `docs/LAUNCH_CHECKLIST.md`, section 1.

## 9. Updating

Regular code update — section 5. Updates of dependency versions come as PRs from Dependabot (once a week); merge them after green CI.
OS update: security packages are installed automatically (section 3); once a month `apt update && apt upgrade` and a reboot in quiet hours.
After `apt upgrade` with a Docker update: `docker compose ps` — all services should come up by themselves (`restart: unless-stopped`).

## 10. Automatic deployment from GitHub (optional)

If you want the site to update after each merge into `main`. Without this, deploy manually: `./deploy.sh --pull --build`.

1. On the server under `deploy`, put a **separate** SSH key only for GitHub (the public part — into `authorized_keys`).
2. GitHub → Settings → **Environments** → New environment → `production`. In it:
   - **Deployment branches** = only `main` (Selected branches). Required reviewers — optional (the deployment waits for your "Approve").
   - **Environment secrets** (not repository secrets: this way only the deploy job on `main` sees them): `SSH_HOST`, `SSH_USER`,
     `SSH_KEY` (private key), `SSH_PORT` (if not 22), `SSH_HOST_FINGERPRINT`.
   - Take the fingerprint **on the server itself** (the hosting provider's console, not over the network): `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`.
     Put only the `SHA256:…` string into the secret. Do not use `ssh-keyscan` for this: it takes the key from the network, which we are precisely not trusting.
3. Repository (or environment) **Variables**: `DEPLOY_ENABLED=true`, `DEPLOY_PATH` (the project folder on the server), `SITE_URL` (optional: after deployment CI will run Playwright `@smoke`).
4. The "Deploy" job runs after green secrets-scan, infra-lint, backend, frontend and e2e on a push to `main` or manually from the `main` branch
   (Actions → CI/CD → Run workflow). Without `DEPLOY_ENABLED` it is skipped (`skipped`), and `main` stays green.
   If a Secret or Variable is not set, the job fails with a list of what is missing.
5. CI passes `EXPECTED_SHA` (the commit that passed the checks): after `git pull` `deploy.sh` refuses to deploy if the HEAD on the server is different
   (for example, a newer commit was merged into `main` in the meantime). Then just run the workflow again.

### Restricting the deploy key (recommended)
A stolen deploy key should not give a shell on the server. In `~deploy/.ssh/authorized_keys` restrict the key to one command:
```
restrict,command="cd /path/to/project && ./deploy.sh --pull --build" ssh-ed25519 AAAA… github-deploy
```
An honest trade-off: with `command=` the server **ignores** the command that CI sends, so `EXPECTED_SHA` does not reach `deploy.sh`
and the "is it the same commit" check is not performed — what is currently in `main` gets deployed (acceptable while code gets into `main` only through PRs; GitHub itself does not protect the branch of a private repository on the free plan).
Choose: either `command=` (the key can do nothing else, no SHA check), or a key without `command=` (CI passes `EXPECTED_SHA`, but the key
gives a shell as the `deploy` user). If the key is without restriction, at least keep it only in the `production` environment with the `main` branch.

### Pull variant: the server behind NAT
Use it instead of the SSH deploy above when GitHub cannot reach the server (leave `DEPLOY_ENABLED` unset: two automatic deploys would compete). No runner and no open ports: every 5 minutes a systemd timer starts `scripts/auto-deploy.sh`, and if `origin/main` has a new commit whose CI/CD push run **succeeded**, it fast-forwards to that commit and runs `EXPECTED_SHA=<sha> ./deploy.sh --build` (or `--pull-images`, see below). The unit sets `DEPLOY_SEQUENTIAL_BUILD=1`: images are built one by one, slower, but a weak machine keeps serving the site (set it for manual deploys there too).

Needed on the server: `git`, `curl`, `python3`, `flock`; a clone on branch `main` without local changes, already deployed once by hand; the user in the `docker` group. Install from the project folder (replace `deploy` with that user):
```bash
sed -e "s|@USER@|deploy|g" -e "s|@DIR@|$PWD|g" scripts/systemd/autoforyou-autodeploy.service |
  sudo tee /etc/systemd/system/autoforyou-autodeploy.service > /dev/null
sudo cp scripts/systemd/autoforyou-autodeploy.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now autoforyou-autodeploy.timer
```
The units are copies: after a change in `scripts/systemd/` install them again.

- Control (as the same user, without `sudo`): `./scripts/auto-deploy.sh --pause | --resume | --status`. Pause before a manual deploy that you may roll back. A commit that was once deployed is not deployed again, so `./deploy.sh --rollback` stays in place until a newer commit arrives.
- Logs: `journalctl -u autoforyou-autodeploy.service`. Runs with nothing to do print nothing of their own.
- A failed deploy: `deploy.sh` rolls the images back by itself (section 6), the unit is shown as failed, the commit is tried twice in total, interrupted runs included (`AUTODEPLOY_MAX_ATTEMPTS`) and then skipped until a newer one. The working copy stays at the new commit. To try the same commit again after fixing the cause: delete `.deploy/autodeploy_state`.
- Red or unfinished CI, or no answer from GitHub: nothing is deployed, the next run checks again.

Limits:
- The GitHub API is asked without a token, so the repository must be public. For a private one, `git fetch` needs a read-only deploy key and the script needs `GITHUB_TOKEN` (read access to Actions): put it in a root-only file and add `EnvironmentFile=` with its path through `sudo systemctl edit autoforyou-autodeploy.service`.
- Whoever can merge into `main` runs code on the server.

### Images built by CI instead of on the server
Building on a small machine takes the site down for a long time. With this on, the `images` job of CI builds `autoforyou-backend`, `autoforyou-frontend` and `autoforyou-backup` once, after all checks of `main` are green, and pushes them to `ghcr.io/<owner>` with the full commit sha as the tag. The server only downloads and restarts. The job is part of the CI/CD run, so `auto-deploy.sh` sees success only after the images are published.

Turn on, in this order:
1. Repository → Settings → Secrets and variables → Actions → **Variables** (repository, not environment): `PUBLISH_IMAGES=true`, `PUBLIC_API_URL`, `PUBLIC_SITE_URL`, and `PUBLIC_IMAGE_HOSTS` only if `.env` has `NEXT_PUBLIC_IMAGE_HOSTS`. They must be **exactly** equal (a trailing slash counts) to `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SITE_URL`, `NEXT_PUBLIC_IMAGE_HOSTS` in the server's `.env`: Next.js bakes them in at build time. Public addresses only, never secrets: they are readable in the images.
2. Run CI/CD on `main` (merge, or Actions → CI/CD → Run workflow) and wait for "Publish images".
3. GitHub → your profile → Packages → each of the three packages → Package settings → **Change visibility → Public** (a new package is private).
4. On the server: `sudo systemctl edit autoforyou-autodeploy.service`, add the two lines below (`<owner>` in lowercase), then `sudo systemctl daemon-reload`.
```
[Service]
Environment=AUTODEPLOY_IMAGE_REGISTRY=ghcr.io/<owner>
```

How it behaves:
- By hand: `IMAGE_REGISTRY=ghcr.io/<owner> ./deploy.sh --pull --pull-images`. While the registry is in use, do not run `deploy.sh` without `--pull-images` after a `git pull`: Compose would build the missing images on the server.
- Before the backup and before the running site is touched, `deploy.sh` downloads the three images and checks the commit of each, the platform, and the addresses baked into the frontend. A mismatch stops the deploy (and counts as a failed attempt of the commit); after fixing it delete `.deploy/autodeploy_state`.
- An image that cannot be downloaded (network, no access, not published) is `deploy.sh` exit code 75: no attempt is used up, the timer retries every run and logs it. The server never falls back to building. Until the download succeeds the working copy is already at the new commit while the old images keep running.
- `--rollback` uses the images kept on the server (current and previous), as before.
- If the repository or the packages become **private**: on the server, as the deploy user, `docker login ghcr.io -u <owner> --password-stdin` with a classic token that has only `read:packages` (Docker stores it in `~/.docker/config.json`), besides what "Limits" below says about `git fetch` and the API.
- Back to building: remove the drop-in (`sudo systemctl revert autoforyou-autodeploy.service`, which removes **all** drop-ins of the unit), then `daemon-reload`. `PUBLISH_IMAGES` can then be deleted.

## 11. Common errors

| Symptom | Cause and solution |
|---------|-------------------|
| `.env не найден` | `.env` not created: `cp .env.example .env` (production template) and fill it in |
| `SECRET_KEY looks like a placeholder` | The template text is still in `.env`: generate a key (section 4) |
| `ALLOWED_HOSTS … не содержит DOMAIN` | Enter the domain in `ALLOWED_HOSTS`, otherwise Django answers 400 to everything, including `/healthz` |
| `SITE_URL … не начинается с https://` | With `TLS_MODE` not `off` the site address must be https |
| `DEBUG is enabled` | In production `DEBUG=false` |
| `нет доступа к Docker` | The user is not in the `docker` group: `usermod -aG docker deploy`, log in again |
| `docker compose config не прошёл` | An empty mandatory password or `NEXT_PUBLIC_*` in `.env`; the Compose error text names the variable |
| smoke failed, rollback started | Look at `docker compose logs --tail 100 backend nginx`; common causes — a migration failed, a wrong domain in `ALLOWED_HOSTS` |
| `--rollback`: no `.deploy/previous_tag` | There was only one deployment before: there is nowhere to roll back to |
| Let's Encrypt does not issue a certificate | DNS does not yet point to the server or port 80 is closed; try `LETSENCRYPT_STAGING=true` |
| The site opens over http, but not https | `./scripts/init-letsencrypt.sh` was not run or `TLS_MODE` is not `letsencrypt` |
| Not enough disk space | `docker system df`; old images: `docker image prune` (the images of the current and previous deployment are needed for rollback — do not delete them by hand) |
