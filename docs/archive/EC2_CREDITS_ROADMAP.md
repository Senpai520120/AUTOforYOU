# Server tasks on EC2 for AWS credits (2026-11-16)

For the session that works with the server. Goal — to close everything that requires the server but **does not require a domain**,
while there are Free plan credits. The owner's decision: the server is temporary, after the tasks he stops it.

## Starting facts
- Server: `i-017e7dfd9fced32f5`, `m7i-flex.large` (8 GB), `eu-central-1`, Ubuntu 24.04, gp3 40 GB, IMDSv2.
  Elastic IP `63.180.126.91`, SG `sg-095c0abb3b8fd462c`, key `C:\Users\kirit\.ssh\autoforyou-ec2.pem`.
  Details — `docs/DEPLOY_EC2_CHECKLIST.md`.
- AWS CLI works under the IAM user `claude-deploy`: EC2, S3, IAM — available; budgets, cloudtrail, freetier — not available.
- There is no domain. AWS credits are not spent on Route 53 domains (AWS documentation). We work by IP with `TLS_MODE=off`
  (`core/security_settings.py`, the CI/e2e stands are arranged the same way).
- `3.72.4.226` from old records — a deleted stand of another project. Do not look for it.
- Cost: a running server ~$0.12/h, a stopped one ~$8/month (disk + IP). Prices are approximate.

## Rules for each session
1. Before starting: `aws ec2 describe-instances --instance-ids i-017e7dfd9fced32f5` → if `stopped` — `start-instances`
   (the IP is the same). SSH does not let you in — the owner's IP has changed: update rule 22 in SG to `<new IP>/32`.
2. Flags for the whole time: `C2C_ENABLED=false`, `C2C_PUBLIC_POSTING_ENABLED=false`, `PAYMENTS_ENABLED=false`.
   There is no real user data on the stand. Do not publish the server IP anywhere.
3. Generate secrets on the server, do not output them to the chat or to git.
4. At the end of the session: the result in `PROGRESS.md` (what is closed, what is left) and a reminder to the owner to stop the server
   (`aws ec2 stop-instances --instance-ids i-017e7dfd9fced32f5`). Stop it yourself only on the owner's word.
5. One session — one block below. Long output (tests, logs) — via test-runner.

## Blocks in order

### Block 0. Before the server — commit 10.3 (locally)
- The fix «photos with the address `http://backend:8000`» lies uncommitted in `frontend/` (8 files).
  Run the frontend tests, commit, push to the branch of PR #38, wait for green CI.
- Done: CI is green on the new commit.

### Block 1. Server preparation (7.5, part)
- `sudo ./scripts/server-setup.sh` (Docker, user `deploy`, ufw 22/80/443, automatic updates, swap — LAUNCH_CHECKLIST:93).
- Deploy key: `ssh-keygen -t ed25519` on the server → `.pub` to the owner → GitHub → Settings → Deploy keys (read-only).
  **An action of the owner.**
- `git clone` of the branch `finish-site` (PR #38 is not merged yet). Before the clone, check against `DEPLOY_NOTES.md` how `deploy.sh` gets
  the images (build on the server `--build` or from the registry by tag) — for this branch, most likely `--build`.
- Done: `docker version`, `swapon --show`, `ufw status` on the server are in order; the repository is cloned.

### Block 2. Storage and backups in S3 (for the credits)
- Via the CLI, all in `eu-central-1`: a media bucket (public read of photos), a bucket of private documents (no public access),
  a backup bucket. The IAM user only for these buckets; for backups — a separate key for writing only.
- The media bucket host — in `NEXT_PUBLIC_IMAGE_HOSTS` and `CSP_IMG_SRC_EXTRA`.
- `BACKUP_ENCRYPTION_PASSPHRASE` is invented and stored by the **owner** (a password manager outside the server); the owner writes it into `.env` himself.
- Done: writing and reading of a test file in each bucket is verified from the server.

### Block 3. `.env` and the first deployment (7.5)
- `.env` from `.env.example` by `docs/LAUNCH_CHECKLIST.md`: `TLS_MODE=off`, `SITE_URL=http://63.180.126.91`,
  `ALLOWED_HOSTS` with the IP, flags from rule 2, S3 from block 2. Do not leave placeholders (LAUNCH_CHECKLIST:686).
- `./deploy.sh --build` → `createsuperuser` (**the password is entered by the owner**) → `import_vehicle_catalog`, `import_katottg`
  (LAUNCH_CHECKLIST:456) → `regenerate_listing_photos` (LAUNCH_CHECKLIST:320).
- Smoke test: `/healthz`, `/`, `/calculator`, `/privacy`, `/terms` → 200; `/api/v1/local/listings/` → 404; `/ua` → «Скоро» (Soon).
- 10.3: photos in the cards load from the S3 address, not from `http://backend:8000` (ROADMAP.md:297 «проверить на сервере» (check on the server)).
- `launch_check`: record which items are red. Expected red only because of the domain/HTTPS — this is not a blocker.
- Done: the smoke test is green, the photos are visible, the output of `launch_check` is in PROGRESS.md.

### Block 4. Rollback (7.5, 10.4 — part)
- A second deployment → `./deploy.sh --rollback` → check the tag in `.deploy/previous_tag` → return the fresh tag.
- Done: after the rollback and the return, the smoke test is green again. In 7.5 close everything except the automatic deploy from CI.

### Block 5. LCP and Lighthouse (6.8, 7.7)
- Lighthouse mobile, 3 runs of the home page and `/calculator` at `http://63.180.126.91` (LAUNCH_CHECKLIST:688–689).
- A caveat in the report: without HTTPS there is no HTTP/2; on the real domain the numbers will be no worse.
- Done: LCP < 2.5 s in 3 runs → 6.8 ☑. If not — record the numbers and the main cause, do not close the task.

### Block 6. Watchdog and drills (9.55, 10.20)
- Healthchecks.io: two checks → `CELERY_HEARTBEAT_URL` (5 min) and `BACKUP_HEARTBEAT_URL` (1 day)
  (LAUNCH_CHECKLIST:81). The account is free, **the owner creates it**.
- `./scripts/backup.sh --now` → a copy in the backup bucket (LAUNCH_CHECKLIST:350).
- **Recovery rehearsal** from the cloud copy on this same server (10.20) — with decryption by the owner's password.
- Drills from `docs/RUNBOOK.md` (section «Учения» (Drills), :78): scenarios 1–6 and 8. Scenario 7 (certificate) — skip, there is no domain.
- An alert for disk filling (10.20).
- Done: both checks are green in Healthchecks, the recovery passed, the drill results are in PROGRESS.md.
  9.55 → ☑; in 10.20 only the alert on the TLS expiry date remains.

### Block 7 (optional). HTTPS without buying a domain
- `DOMAIN=63-180-126-91.sslip.io`, `TLS_MODE=letsencrypt`, `LETSENCRYPT_EMAIL` (the address is given by the owner) → `./scripts/init-letsencrypt.sh`.
- Risk: `sslip.io` has a shared Let's Encrypt limit, which can be exhausted. If it does not work out — do not fight it, postpone until there is a domain.
- If it works out: check HSTS, CSP, the cookie `HttpOnly`/`Secure` (LAUNCH_CHECKLIST:137), repeat Lighthouse.
- This does not close 7.1: the production certificate is only for a real domain.

## What the credits do NOT cover
| Task | Why |
|---|---|
| 7.1 production certificate, alert on the TLS expiry date (10.20) | needs a domain |
| 6.3 Google Search Console, sitemap | needs a domain |
| Cloudflare (LAUNCH_CHECKLIST:191) | needs a domain |
| 10.4 merging PR #38 and automatic deploy from CI | only by an explicit «да» (yes) from the owner; the GitHub environment `production` is set up by the owner |
| 9.54 remove noindex from `/calculator` | after checking the rates with the broker |
| 10.1 calculator result in USD | the owner's decision on the formula |

## After all blocks
- Update `docs/DEPLOY_EC2_CHECKLIST.md` and the statuses in `ROADMAP.md`.
- Remind the owner: stop the server; deactivate the key of `claude-deploy` (it has `IAMFullAccess`).
