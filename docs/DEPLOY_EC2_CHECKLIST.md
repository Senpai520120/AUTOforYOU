# Deploy to AWS EC2 — what the owner has to do (2026-11-16)

> **There is no server right now.** EC2 was deleted on 2026-11-17, and its address was released. Everything below about the running stack, addresses and
> buckets is the history of that stand. For the production server the Hetzner CX23 was chosen: the order is in `docs/LAUNCH_CHECKLIST.md` and
> `DEPLOY_NOTES.md`. This file is needed only if a server in AWS is required again.

> **Correction 2026-11-16.** There is no server for AUTOforYOU yet. `3.72.4.226` was a test stand of another project
> (Users & Roles): it was created by Terraform 13.11 and deleted by `terraform destroy`. There was no `.pem` for it, the login went through EC2 Instance Connect.
> There was no break-in. Hosting has not been chosen yet: according to the business plan the main option is Hetzner CX23 (`DEPLOY_NOTES.md`, `LAUNCH_CHECKLIST.md`),
> EC2 is the alternative. Sections 1 and 3 below apply only if EC2 is chosen; the address and the key are from the new server.

**Owner's decision 2026-11-16: EC2 on the Free plan credits, the server is temporary** — it is brought up for the tasks that need a server,
after them the owner stops it (stop). While it is stopped, credits are charged only for the disk and the Elastic IP (~$8/month).
Server: `i-017e7dfd9fced32f5`, `m7i-flex.large` (2 vCPU, 8 GB), `eu-central-1`, Ubuntu 24.04, gp3 40 GB (encrypted), IMDSv2 hop 2.
Elastic IP `63.180.126.91`. SG `sg-095c0abb3b8fd462c` (22 — only the owner's IP, 80/443 — all). Key: `C:\Users\kirit\.ssh\autoforyou-ec2.pem`.
If the home IP changes → update the rule for 22 in the SG, otherwise SSH will not let you in.

> **State on 2026-11-16 (blocks 0–7 of `docs/archive/EC2_CREDITS_ROADMAP.md` completed).** The stack runs at `https://63-180-126-91.sslip.io` (Let's Encrypt)
> (tag `3de025a`, `~deploy/autoforyou`, branch `finish-site`). S3: buckets `autoforyou-{media,private,backup}-piats1`,
> IAM `autoforyou-app-s3` and `autoforyou-backup-s3`. Details and figures — `PROGRESS.md`, section "EC2 for credits".
> Left for the owner: `createsuperuser` (password), their own `BACKUP_ENCRYPTION_PASSPHRASE` (now generated on the server),
> Healthchecks.io and the uptime monitor, data for `launch_check` (company details, broker), the domain — for HTTPS (7.1) and auto-deploy.
> SSH from Git Bash does not read `.pem` (CRLF) — use `C:\Windows\System32\OpenSSH\ssh.exe`.
Full instructions — `DEPLOY_NOTES.md` and `docs/LAUNCH_CHECKLIST.md`. Here are only the steps that only the owner can do
(the AWS account, the domain, GitHub, passwords). Do not send secrets anywhere: neither to the chat nor to git.

## Blockers before merging PR #38 (10.4)
- 10.2 (red CI on `ssr.spec.ts`) — closed: CI on `5fb3c49` is green, including E2E.
- 10.3 (photos with the address `http://backend:8000`) — fixed 2026-11-16, not yet committed and not run in CI.

## 1. AWS console
- [ ] **AWS Budget** with email alerts — before creating the instance (needs `budgets:*` rights for `claude-deploy`).
- [ ] **Instance** is created by Claude through AWS CLI: key pair (key in `C:\Users\kirit\.ssh\`), gp3 disk 40 GB right away
      (the minimum from `docs/tasks/7.5-deploy.md`), IMDSv2 (hop limit 2, if the containers access S3 through the instance role).
- [ ] **Elastic IP** → Associate with the instance. Without it the public IP changes after stop/start, and the DNS and the certificate break.
- [ ] **Security Group** inbound: `22/tcp` — only «My IP»; `80/tcp` and `443/tcp` — `0.0.0.0/0` and `::/0`. Everything else is closed
      (Postgres and Redis are not published outside).
- [ ] **S3 buckets** in `eu-central-1` (the same region — no traffic fee between EC2 and S3):
  - media: public read of photos → `S3_BUCKET_NAME`, `S3_REGION=eu-central-1`;
  - private files (documents) — a separate bucket without public access → `PRIVATE_S3_BUCKET_NAME`;
  - backups — a separate bucket, the key only for writing to it → `BACKUP_S3_BUCKET`, `BACKUP_S3_ACCESS_KEY_ID`, `BACKUP_S3_SECRET_ACCESS_KEY`;
  - IAM user (or the instance role) with access only to these buckets → `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`.
  - The host of the media bucket (for example `<bucket>.s3.eu-central-1.amazonaws.com`) — in `NEXT_PUBLIC_IMAGE_HOSTS` and `CSP_IMG_SRC_EXTRA` (`https://…`).
- [ ] **`BACKUP_ENCRYPTION_PASSPHRASE`** — think up a long password and save it in the password manager **outside the server**.
      Without it the backup from the cloud cannot be decrypted.

## 2. Domain
- [ ] Buy a domain (if you do not have one yet) and create an **A record** `domain → Elastic IP` (and `www`, if needed, then `DOMAIN_WWW=true`).
      Without a domain Let's Encrypt will not issue a certificate. Check: `nslookup domain` shows the Elastic IP.
- [ ] Email for Let's Encrypt notifications → `LETSENCRYPT_EMAIL`.

## 3. Access for me (Claude) to the server
- [ ] The SSH key is created together with the new instance and saved in `C:\Users\kirit\.ssh\`. So that Claude can run commands
      on the server, the owner allows in the settings a rule like `Bash(ssh -i <key> ubuntu@<Elastic IP> *)`.
- [ ] The repository is private → the server needs a **Deploy key** (GitHub → repository → Settings → Deploy keys, read-only).
      The key is created on the server (`ssh-keygen -t ed25519`), into GitHub goes only its `.pub`.

## 4. GitHub (auto-deploy, after merging PR #38 into `main`)
Settings → Environments → `production` (Deployment branches: only `main`). In the environment:
- [ ] Secrets: `SSH_HOST` (Elastic IP or domain), `SSH_USER` (`deploy`), `SSH_KEY` (the private key of a **separate** pair only for CI),
      `SSH_PORT` (`22`), `SSH_HOST_FINGERPRINT` — the `SHA256:…` string from `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` on the server
      (I will output it after `server-setup.sh`).
- [ ] Variables: `DEPLOY_ENABLED=true`, `DEPLOY_PATH` (for example `/home/deploy/autoforyou`), `SITE_URL=https://domain`.
- [ ] Merging PR #38 into `main` — only with your explicit "yes".

## 5. Monitoring (before opening registration, can be after the first deploy)
- [ ] UptimeRobot on `https://domain/healthz` with an alert in Telegram.
- [ ] Healthchecks.io: two checks → `CELERY_HEARTBEAT_URL` (5 min) and `BACKUP_HEARTBEAT_URL` (1 day).

## What I will do when access is available
1. `sudo ./scripts/server-setup.sh` (Docker, user `deploy`, ufw 22/80/443, auto-updates, swap), disk expansion.
2. `git clone`, `.env` from `.env.example` per `docs/LAUNCH_CHECKLIST.md` (secrets I generate on the server, I will not output them to the chat),
   the first deploy with `C2C_ENABLED=false`, `C2C_PUBLIC_POSTING_ENABLED=false`, `PAYMENTS_ENABLED=false`.
3. `./deploy.sh --build` → `./scripts/init-letsencrypt.sh` → `createsuperuser` (you enter the password) → `backup.sh --now` → `launch_check`.
4. Smoke test: `/healthz`, `/`, `/calculator`, `/privacy`, `/terms` → 200; `/api/v1/local/listings/` → 404, `/ua` → «Скоро» (Soon); HTTPS with HSTS and CSP.
5. Rollback: a second deploy, then `./deploy.sh --rollback` and back, check the tag in `.deploy/previous_tag`.
6. Leftovers "on the server": 6.8 (Lighthouse mobile LCP measurement), 9.55 (drills per `docs/RUNBOOK.md`), 9.54 (remove `noindex` from `/calculator`
   only after checking the rates with the broker).
