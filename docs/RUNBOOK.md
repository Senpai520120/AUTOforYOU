# RUNBOOK: something broke — what to do

For one person running the server, with no system administration experience. All commands are run from the project folder on the VPS.
The commands were checked against the scripts and `docker-compose.yml`, but they have not yet been run on a real server: during the first drills (end of the file), fix here whatever differs.

## Before any action

```bash
docker compose --profile letsencrypt ps        # who is running (without the profile certbot is not visible)
docker compose logs --tail 100 <service>       # db, redis, backend, frontend, nginx, bot, celery_worker, celery_beat, backup, certbot
df -h                                          # disk space
./scripts/check-memory.sh                      # container memory
```

**Never run `docker compose down -v`: `-v` deletes the database volume.**

Before manual `docker compose up …`, take the tag of the working images, otherwise Compose will look for the `:local` image:

```bash
export IMAGE_TAG=$(cat .deploy/current_tag)
```

A deploy does not take the site down: the new backend and then the new frontend start next to the old ones, which are removed only when the new ones are healthy; nginx reloads. So for a minute the old code works with the new database schema. **Every migration must be backward compatible** (DEPLOY_NOTES.md, section 6). One that is not is deployed with a gap of a minute or two:

```bash
./scripts/auto-deploy.sh --pause   # otherwise the timer deploys it the usual way right after the merge
./deploy.sh --pull --build --recreate
./scripts/auto-deploy.sh --resume
```

A failed new container is removed and the old one keeps serving. If the script was killed halfway, two containers of one service can stay: run `./deploy.sh` again, it removes the extra one. «the new nginx config was not loaded» means nginx refused the templates: the site runs on the old config (the automatic rollback reports the same, as it does not return the files, see below).

Code rollback: `./deploy.sh --rollback` brings up the images of the previous deploy. It does not roll back the database data.

A rollback returns the images only: `docker-compose.yml` and `nginx/` stay as in the current checkout (the same is true for the automatic rollback after a failed deploy). If the broken release changed them, return the files too, then roll back:

```bash
git restore --source="$(cat .deploy/previous_tag)" --staged --worktree docker-compose.yml nginx
./deploy.sh --rollback
```

Before the next deploy put them back with `git restore --source=HEAD --staged --worktree docker-compose.yml nginx`, otherwise `git pull` refuses to run over the local changes. A variable that only the newer release needs can stay in `.env`.

Rollback limitation: tasks of the new version that are still in the Redis queue, and the old worker with unknown names or arguments, will not run them and will lose them. After a rollback, check the `celery_worker` logs for unregistered/TypeError errors.

After a deploy, run `docker compose exec backend python manage.py repeat_lead_erasure`: it finishes erasing the leads that the old worker erased during the deploy (running it again is harmless).

## First 15 minutes

The order for any incident. First look and write down, then fix.

1. **0–2 min. What exactly is broken.** `curl -I https://your-domain/healthz`, `docker compose --profile letsencrypt ps`. Record the time and the symptom.
2. **2–5 min. Save the traces.** Container logs rotate, so make a copy first. It contains personal data: do not commit it or send it anywhere.

   ```bash
   (umask 077; docker compose logs --no-color --timestamps > ~/incident-$(date +%F-%H%M).log)
   ```
3. **5–7 min. Is this a leak or a break-in?** Foreign logins, unknown processes or users, changed files, a secret in a public place, data in the hands of an outsider → go straight to the section "Personal data leak".
4. **7–12 min. Restore the service.** Just deployed → `./deploy.sh --rollback`. Otherwise find the symptom in sections 1–8. Before any action on the database: `./scripts/backup.sh --now`.
5. **12–15 min. Warn and record.** If leads may not have reached the broker, tell the broker and, after recovery, check them in the admin. Record what was done and whether it helped.

## Personal data leak

What it is: data of users (leads, accounts, correspondence, documents from `private_media`, backups) was obtained, or may have been obtained, by an outsider. Treat a suspicion the same way as a fact.

1. **Record it.** Date and time of discovery, who discovered it, what they saw. The lawyer counts the deadlines from this moment.
2. **Preserve the evidence.** A copy of the logs (command above), `./scripts/backup.sh --now`. Delete nothing, do not run `docker compose down`.
3. **Stop the leak** — by its source:
   - a site vulnerability: `docker compose stop nginx` (the site is closed entirely), and if needed also `docker compose stop bot celery_worker celery_beat`;
   - a foreign employee account: admin → users → clear «активный» (active), change the password;
   - access to the server: remove extra keys from `~/.ssh/authorized_keys`, check the users and `docker compose ps`;
   - a secret got into git, a chat or a log: reissue it (step 4). Deleting it from the file or from the history does not help; the secret is considered exposed.
4. **Reissue the keys**, starting with the exposed one; if the server was accessed — all of them. New values go into `.env` and the password manager.
   - `SECRET_KEY` (all users will be logged out of their accounts);
   - `POSTGRES_PASSWORD`: first in the database itself — `docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -c "\password"'`, then in `.env` (`POSTGRES_PASSWORD` and `DATABASE_URL`);
   - `REDIS_PASSWORD` and `REDIS_URL`; `INTERNAL_SSR_KEY`; `PHONE_LOG_IP_SALT` (this resets the anomaly statistics);
   - in the service dashboards: `TELEGRAM_BOT_TOKEN` (BotFather), `TELEGRAM_WEBHOOK_SECRET`, `EMAIL_HOST_PASSWORD`, S3/R2 keys (`BACKUP_S3_*` and the photo storage), `LIQPAY_PRIVATE_KEY`, `TURNSTILE_SECRET_KEY`, `OPENDATABOT_API_KEY`, `APIFY_TOKEN`, `CARVERTICAL_API_KEY`, `OIDC_CLIENT_SECRET`, `SENTRY_DSN`, the watchdog addresses (`*_HEARTBEAT_URL`);
   - `BACKUP_ENCRYPTION_PASSPHRASE`: do not throw away the old one, the earlier copies cannot be decrypted without it;
   - SSH keys and `SSH_KEY` in GitHub, VPS passwords, Cloudflare, the registrar, GitHub.

   Apply: `docker compose up -d` (recreates the containers with the changed `.env`).
5. **Estimate the scope.** Which data, how many people, over what period, how it is known: admin → audit log, nginx and backend logs, hosting and Cloudflare logs.
6. **Notify.** ⚠ **QUESTION FOR THE LAWYER, before launch:** whom to notify (the Ukrainian Parliament Commissioner for Human Rights, the cyberpolice, the people themselves, EU regulators), within what deadlines and in what form. While there is no answer, contact the lawyer on the day of discovery. Enter the answer here.
7. **Restore the service and investigate.** Close the cause, bring the services up (`docker compose up -d`), check the login and a lead, and record: what happened, what is affected, what was done, what we are changing.

## 1. The site does not open

- **Check:** `curl -I https://your-domain/healthz`. A Cloudflare error 52x means Cloudflare is working, but the server is not responding.
- **Action:** `docker compose up -d nginx`. If there is no SSH connection — reboot from the Hetzner console.
- **Rollback:** if it broke after a deploy — `./deploy.sh --rollback`.

## 2. Backend returns 502

- **Check:** `docker compose logs --tail 100 backend nginx`. If you suspect a lack of memory — `./scripts/check-memory.sh`.
- **Action:** `docker compose restart backend`.
- **Rollback:** `./deploy.sh --rollback`. If a new migration has already been applied — `./scripts/restore.sh backups/<dump from before the deploy>.dump`.

## 3. Database

- **Check:** `/healthz` returns 503; `docker compose exec db pg_isready`.
- **Action:** `docker compose restart db`.
- **Rollback:** `./scripts/restore.sh backups/<file>.dump` (it first makes a safety dump by itself). An off-server copy: `.dump.gpg` from R2, order — `DEPLOY_NOTES.md`.

### Slow queries

The database writes query errors without the query text and without the `DETAIL` line (they can contain people's data); find the query itself in the `backend` log or in Sentry.

By default the log is off: values (name, phone, email) are substituted directly into the query text and would get into the log. Bind parameter values are not logged, but this setting cannot remove that substitution. Enable it only for the time of the analysis:

1. In `.env`: `POSTGRES_SLOW_QUERY_MS=1000` (threshold in ms), then `docker compose up -d --no-deps db` (the database restarts, the site responds with 503 for a few seconds).
2. `docker compose logs db | grep 'duration:'`.
3. Set it back to `-1` and repeat the command from step 1. The records are deleted together with the recreated container; do not keep extracts with people's data.

## 4. Redis or Celery: leads do not reach the broker, the watchdog sent an alert

`/healthz` checks only the database and Redis, so with dead Celery the site looks healthy. This is reported by the watchdog service (`CELERY_HEARTBEAT_URL`).

- **Check:**
  - `docker compose exec celery_worker celery -A core inspect ping`
  - `docker compose exec redis redis-cli LLEN celery` (the queue; the container takes the password itself from `REDISCLI_AUTH` in docker-compose.yml, it is not on the command line)
  - admin → «Невдалі завдання» (Failed tasks)
- **Action:** `docker compose restart celery_worker celery_beat`.
- **What about the leads:** they are in the database and are resent automatically (`resend-undelivered-leads`); manually — «повторно» (retry) in the admin.
- **Alert «ростуть невдалі завдання» (failed tasks are growing)** (`FAILED_TASK_ALERT_*`): it arrives every 10 minutes of checking, if at least the threshold number of tasks failed within the window; the same set of tasks is not sent again for 6 hours. The message contains the task names and the counter. Look at: admin → «Невдалі завдання» (Failed tasks), then `docker compose logs --tail 200 celery_worker`. Fix the cause, then admin → «Невдалі завдання» (Failed tasks) → action «Повторити вибрані завдання» (Retry selected tasks) (permission `task_ledger.retry_failedtask` + the admin role; only the safe tasks from `task_ledger/retry.py` without hidden arguments, once per record, written to the audit log). Repeat the others manually according to their description; the alert does not stop by itself while there are records in the window, this is normal. It is better to set up both channels (Telegram and email): the email is put in the queue, and if it fails, the repeated alert will come only after a pause.
- **Alert «заявка не доставлена брокеру» (lead not delivered to the broker) / «заявки без відповіді» (leads without a reply)** (`FAILED_TASK_ALERT_*`): the first — the lead number and a link; Telegram and email to the broker failed after all attempts: check `TELEGRAM_BROKER_CHAT_ID` / the broker's address in admin «Налаштування сповіщень» (Notification settings), contact the broker directly, in the admin — «повторно» (retry). The second (once an hour, not more often than once per 6 hours for the same set) — the number of leads without a reply for longer than 2 and 24 hours, and a link to the list: call the broker; the thresholds — `LEAD_UNANSWERED_*`.

### Internal watchdog (messages «AUTOforYOU: сторож виявив проблему» (watchdog detected a problem), 9.34)

- **Backup** (no marker, old, directory unavailable): section 8. The watchdog marker lies in the `backup_status` volume: `docker compose exec celery_worker ls -l /backup_status`.
- **The Celery queue is long or lagging:** `docker compose logs --tail 200 celery_worker`, then the checks from this section.
- **What the watchdog does not see:** it itself stands in the same queue, so with a hung worker it does not run and stays silent. Only the uptime monitor on `"beat": "ok"` (or `CELERY_HEARTBEAT_URL`) catches this.
- **`/healthz` returns `"beat": "stale"`:** beat, worker or Redis is not working: `docker compose restart celery_worker celery_beat`. `"unknown"` — the cache (Redis) is not readable.
- While the problem persists, a reminder arrives once a day (`WATCHDOG_REMIND_HOURS`).
- **A lead in the `sending` status:** «Повторити» (Retry) in «Невдалі завдання» (Failed tasks) will not send it, although the record will be marked as queued. It is picked up by the resend `resend-undelivered-leads`, while attempts remain.

## 5. The bot is silent

- **Check:** `docker compose ps bot`. In webhook mode the container being in state Exit 0 is normal.
- **Action:** `docker compose restart bot`; in webhook mode — `docker compose exec backend python manage.py set_webhook`. Token revoked — a new token into `.env`, then `docker compose up -d bot backend celery_worker`.
- **What about the leads:** the worker sends them to the broker; if Telegram fails, a backup email is sent (2.12).

## 6. The disk is full

- **Alert:** the task `core.tasks.alert_disk_usage` every 30 minutes sends a message to Telegram/email (`FAILED_TASK_ALERT_*`) when the disk is filled to `DISK_ALERT_THRESHOLD_PERCENT` (85%) or more; a repeat no more often than once per `DISK_ALERT_COOLDOWN_MINUTES` (360).
- **Check:** `df -h`, `docker system df`, `du -sh backups`.
- **Media archives** (`backups/autoforyou-media_*`): `BACKUP_KEEP_MEDIA` (2) newest are kept locally. They are not deleted while the off-server copy fails, so check the `backup` log first. If a new archive is less than half the size of an older one, the largest stays and the log says `WARNING`: check the media volumes, and delete it by hand if the loss of files is intended.
- **Action:** `docker image prune` (do not delete the tags of the current and previous deploy: they are needed for rollback), `journalctl --vacuum-size=200M`.
- **Then:** `docker compose restart db backend`.

## 7. HTTPS certificate

The watchdog reported that the certificate check ping is missing — this means `./scripts/check-tls.sh` from cron failed (or cron does not work): run it manually, it will name the cause.

- **Check:** `echo | openssl s_client -connect your-domain:443 2>/dev/null | openssl x509 -noout -dates`; `docker compose --profile letsencrypt logs --tail 100 certbot`.
- **Action:** port 80 must be open, then:
  - `docker compose --profile letsencrypt run --rm --entrypoint certbot certbot renew --webroot -w /var/www/certbot`
  - `docker compose exec nginx nginx -s reload`
- **If it did not help:** `./scripts/init-letsencrypt.sh` (first with `LETSENCRYPT_STAGING=true`).

## 8. The watchdog reported that there was no backup

- **Check:** `docker compose logs --tail 100 backup`, `ls -l backups/.last_success`.
- **Action:** the container itself catches up the missed window after start and retries the failure after 30 minutes (`docker/backup/loop.sh`). Manually: `./scripts/backup.sh --now`; checking the copy — `./scripts/backup-verify.sh`.

## 9. The admin asks for a code and no letter arrives

Applies with `ADMIN_EMAIL_CODE_ENABLED=true`: after the password `/admin/` asks for a 6-digit code from the email.

- **Check:** the message on the code page says whether mail is not configured, the account has no email or sending failed; `docker compose logs --tail 100 backend` for `Email: sending error`.
- **Action (way in without mail):** `docker compose exec backend python manage.py admin_login_code you@your-domain` prints a code. Then sign in with the password and enter it. It works once, for 10 minutes; the command also lifts the block after too many wrong tries, and the issue is written to the audit log.
- **Limits:** one letter a minute and 5 an hour; 5 wrong tries cancel a code, 15 wrong tries an hour block code entry for up to an hour (the command above lifts the block). A passed code holds 12 hours (`ADMIN_EMAIL_CODE_SESSION_HOURS`).
- A code you did not ask for means somebody knows the password: change it at once.
- **If Redis is down** the codes do not work at all: restore Redis first (section 4).

## If you are not available

All access is in the password manager: VPS, Cloudflare, the domain registrar, BotFather, R2, GitHub, the backup encryption password. Emergency access is held by a trusted person. **Without the backup encryption password the copy in R2 cannot be restored.**

## Drills (after a deploy, then once a quarter)

1. `docker compose stop celery_worker` → the watchdog alert arrives → `docker compose start celery_worker`.
2. `docker compose stop backend` → the uptime monitor alert arrives → `docker compose start backend`.
3. `./scripts/backup-verify.sh --from-remote` passes on the real R2.
4. The commands of this file match reality; discrepancies are fixed here.
