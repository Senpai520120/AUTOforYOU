# Owner's answers to docs/QUESTIONS.md

> Owner's decisions. Claude Code applies them in tasks as final.
> Everything about real prices, rates and keys stays configurable (admin or .env)
> and goes into LAUNCH_CHECKLIST.md. The code for this must be fully ready.

**Q1. Token in the repository.** The owner revokes the token in BotFather manually. In task 1.1:
remove `.claude/settings.local.json` from the index, add it and all local settings to `.gitignore`,
add a pre-commit secret check (gitleaks or detect-secrets) and the same check in CI.
Do not rewrite the git history.

**Q2. Bot protection for registration.** Cloudflare Turnstile via an adapter + honeypot field, always.
Without the `TURNSTILE_SECRET_KEY` key only the honeypot works; the site does not break. The same protection applies at login
after 3 failed attempts, on password reset, on the broker lead form and on showing the phone number to guests.

**Q3. Account deletion.** As on large marketplaces — depersonalization:
- listings are unpublished and moved to the archive, personal data is cleared;
- correspondence stays with the counterparty, labelled «Користувач видалений» (User deleted);
- deals and payments are kept depersonalized (accounting and taxes), the retention period is a setting;
- email and phone are freed for re-registration;
- the account is deleted after confirmation with the password and a 14-day "cancellation period" (setting).

**Q4. Lead to the broker from a guest.** Yes, a guest can leave a lead: name, phone (+380, validation),
preferred contact method (call / Telegram / Viber), consent to data processing, anti-spam.
The lead is available from the calculator page and from the lot page. A snapshot of the calculation
and the source (UTM, referrer, page) are attached to it.

**Q5. Customs payments.** Formulas per current Ukrainian legislation; all rates and coefficients
are in the admin with an effective date. The owner checks the final values with the broker before launch
(LAUNCH_CHECKLIST item). Until this is confirmed, the note «орієнтовний розрахунок» (approximate calculation) is shown.

**Q6. Delivery within Ukraine and broker services.** A table in the admin: city → cost or «уточнюйте» (ask for price). The broker service is a fixed amount or a percentage (switch in the admin). The owner fills in the values at the end.

**Q7. Legacy /api/calculate/.** Yes, disable it with a flag (option A); do not touch `cars/`.

**Q8. Copart/IAAI photos.** By default not shown (mode `off`). Modes: `off` / `partner`
(photos uploaded by the broker) / `auction` (enabled only after written confirmation of the rights).
For a catalog without photos — a neat placeholder.

**Q9. Listing term.** 30 days from approval by the moderator (setting). Free renewal
in one click, reminders 3 days before the end and on the last day (email + Telegram), then archive with restore.
The limit of free active listings for a private seller is a setting.

**Q10. Moderator role.** Yes, a separate `moderator` role: moderation queue, reports, blocks.
No access to payments, site settings or broker leads. All actions go to the audit log.

**Q11. Broker rate grid.** Default option: guests get only the calculation result and reference data
without amounts; the full grid is for `staff` and `broker`.

**Q12. Existing users.** Treat their email as confirmed (currently these are test accounts).

**Q13. listing_unlock and listing_vip.** Not needed now. The endpoints stay disabled by a flag;
the tasks are in the ROADMAP section "After launch".

**Q14 (new from 4.1): prices listing_unlock / listing_vip.** See Q13 — postponed.

**Delete the local venv/ (from 0.1).** Yes, it can be deleted. The working environment is `.venv/`.

**Root Dockerfile (12-Q3).** If it is not used anywhere (compose, CI, deploy.sh) — delete it.

**Docker stack after the audit.** `docker compose down` — allowed.
## Decisions from the comparison with the reference (steps 1–3)

**Sold listings (F6, task 4.3).** The «Продано» (Sold) page stays in the index: contacts are hidden,
a block of similar listings and the link «Пригнати схоже зі США» (Import similar from the USA) to the calculator. After N days (setting
in the admin, default 90) — noindex. Change task 4.3 accordingly.

**Phone for guests (F3.2).** Decided in Q2: a guest sees the phone after Turnstile/honeypot, with a limit
of views per day (setting). The current 401 for guests — fix it (tasks 1.6 / 4.5).

**Search and indexes (05-Q12, Н-14).** Split: Н-14a — DB indexes for all filters and sorts —
priority Launch. Н-14b — full-text search, trigram, typos — Growth.

**SEO and link previews.** OpenGraph/Twitter previews with an image for listings, lots and the calculator
(F5.2 and similar) — Launch: the main traffic comes from TikTok, Instagram, Telegram. SEO pages by make
and city (E4.1, F5.1, F5.3) — Growth, stage 8, after Н-1 and Н-2.

**Interface language.** LANGUAGE_CODE and all validation messages — Ukrainian (state language law).
Task 6.4 (or a new one) — priority Launch.
## Decisions from the comparison with the reference (step 4)

**Moderator block (G1.3).** A separate status `blocked` (moderator/ban), different from `hidden`
(hidden by the owner). The owner returns only their own `hidden` to active. `blocked` is lifted only
by a moderator, with an entry in the audit log. Fix it in task 4.3 BEFORE it is done. Priority — Launch.

**Renewals (Q9).** Free renewals without a limit on their number; renewal is manual once per lifetime
period. Setting `LISTING_FREE_RENEWALS`, 0 = no limit (default 0). Reminder thresholds
(N days before and on the last day) are admin settings, not hardcoded.

**Seller cabinet.** A «Приховати» (Hide) button, a «Продано поза сайтом» (Sold off-site) mark with a survey «where did you sell»,
unsubscribe with one link from the email, and a /me/payments page with payment history — priority Launch.

**Statistics.** Event collection (views, phone reveals, favourites, messages by day) — Launch,
from the first day the site works. Charts and reports for the seller — Growth.
## Decisions from the comparison with the reference (step 5)

**Payments are off at launch.** Global flag `PAYMENTS_ENABLED` (default false): all paid
services are hidden in the interface, payment endpoints answer 404/403, listing and renewal are free.
The payment code is still brought to readiness (4.1, 3.4) and covered by tests in sandbox mode.
Enabling — after the accountant answers about fiscalization and the owner confirms the prices.

**Flag "prices confirmed" (Н-20).** Live payment is impossible until the owner marks the rates
as confirmed in the admin. Demo prices from the migration are for sandbox only.

**RENEW tariff.** Deactivate it (renewal is free per Q9) — before task 4.3 is done.

**Fiscalization (I4).** Priority Growth. In the code — only an extension point (PRRO adapter, disabled).
In LAUNCH_CHECKLIST — a section "Questions for the accountant": FOP group and KVEDs; whether PRRO is needed when paying
through LiqPay; a programmatic PRRO or fiscalization via LiqPay; how the income from broker leads is recorded.

**Tariffs valid_from/valid_to (05-C2)** — in Н-20, priority Growth.
**Dealers.** At the start — manual management. Н-22…Н-25 — Growth.
## Decisions from the comparison with the reference (step 6)

**Lead source (Н-26) — Launch.** UTM (source, medium, campaign, content), referrer, entry page
and lead page are saved in Lead (2.1, 2.2, 2.3). The field first_response_at — Launch.

**Email in a lead.** An optional field. The phone is mandatory. A copy of the calculation and the statuses go to the email.

**Reliability of broker notifications (Н-28) — Launch.** Emails are sent asynchronously via Celery, with EMAIL_TIMEOUT.
A backup email to the broker if Telegram is not configured or has failed. Periodic resend of unsent leads.

**Lead statuses.** The full list of stages is put into the model right away (2.4): new, in progress, contract, car bought, in transit, customs clearance, issued, refused. Extended CRM (Н-27: assignment, reminders,
response-speed control) — Growth.

**Trust pages (Н-30).** «Як працює пригон» (How the import works) and FAQ — Launch. Drafts of the texts in Ukrainian
are written by Claude, with the markers [CHECK WITH BROKER] on deadlines and figures. The texts are stored in the admin.
Case studies — Growth.

**Growth:** Н-29 (link to a calculation, PDF), Н-31 (unified notification layer, channels, quiet hours),
a price-drop notification for favourites.

**General rule for broker questions** (K1.2, K4.2, K6.3 and similar): the parameter is made
an admin setting with a reasonable default value and goes into LAUNCH_CHECKLIST.
## Decisions from the comparison with the reference (step 7)

**FOP/TOV details** — SiteSettings fields (1.12), filled in by the owner; until they are filled — visible
placeholders, a LAUNCH_CHECKLIST item.

**Retention periods (admin settings):** logs with IP — 90 days; personal data — while the account
is active, then the Q3 procedure; payment documents — per the accountant's answer (question in LAUNCH_CHECKLIST).

**ANTISPAM_MODE:** prod — hard, dev — soft. The default value in the prod .env template is hard.

**18+:** a mandatory checkbox «Мені виповнилося 18 років» (I am 18 or older) at registration; the text version and date
are recorded (Н-32). Confirmation by a lawyer — a LAUNCH_CHECKLIST item.

**Offer (public offer):** rules and privacy policy — before launch. The section of the offer on paid services is
a mandatory condition for enabling PAYMENTS_ENABLED.

**Prohibited content (Н-36):** a rules item (draft in Ukrainian written by Claude, marked
[CHECK WITH LAWYER]) + a mandatory checkbox on submission: «Авто не в розшуку, не в заставі,
документи в наявності» (The car is not wanted, not pledged, documents are available). Automatic check via Opendatabot — Growth.

**Repeated consent:** required only when the categories of data, the processing purposes, the recipients
of data or the retention periods change. Other edits are a new version without repeated consent, with a notification.
The document version in the admin has the flag «потребує повторної згоди» (requires repeated consent).

**CAPTCHA (Q2):** mandatory at registration, password reset, the broker lead, showing the phone to a guest
and login after 3 failed attempts (Н-33). Fix task 4.5: a guest sees the phone after the CAPTCHA.

**Secrets (Q1):** gitleaks both in pre-commit and in CI (task 1.1).
## Decisions from the comparison with the reference (step 8)

**Visit source (Н-37) — Launch.** UTM, referrer and entry page are saved at registration,
listing submission and the lead. Storage in sessionStorage until the form is sent — without cookie consent
(own data, not passed to third parties). One line about this — in the privacy policy.

**Analytics.** Own daily counters (calculator visits, calculations, leads, registrations,
listings, phone reveals) — Launch, without consent, without personal data.
GA4 — an adapter, Launch, enabled only after cookie consent, ID in .env.
Meta and TikTok pixels — adapters ready for launch, disabled by default (ID in .env later).
Plausible — not needed.

**OG images** for the home page, calculator, lots and listings — Launch (6.3).
A Lighthouse measurement on mobile — in the final check 7.7 (Launch); a performance budget in CI — Growth.

**Integration registry (3.1)** — extensible: an adapter registers itself; CAPTCHA, monitoring,
storage, analytics and pixels are also visible in the integration status.

**Roles at the start:** owner — admin + moderator, broker — broker.

**2026-12-22, owner's decision:** the `broker` role — only for its own employees: it sees and changes the commission.
Partners get a cabinet and the bot. If the role is needed by partners, first close their access to the commission.

**Growth:** owner dashboard (Н-41, except counters), CSV export (Н-42, becomes Launch together
with payments), advertising landing pages (Н-39), blog and banners (Н-40).
## Decisions from the comparison with the reference (step 9)

**Order:** 0.1 first; backups (7.4), monitoring (7.6), /healthz and healthchecks (7.3) — before registration opens.

**PAYMENTS_ENABLED** — include in 4.1 and Н-20 (see the decisions of step 5).

**Launch:** Н-44 (accounting of failed Celery tasks, dead queue, alerting), Н-46 (bottom bar
«Подзвонити / Написати» (Call / Write) on the mobile card), mobile Playwright projects (iPhone and Android)
in task 0.4, fixes 7.7, 4.3, 7.1, 6.5, 6.2 from report 39.

**External uptime monitoring** (a free service, a check of /healthz, an alert in Telegram) — an item of
LAUNCH_CHECKLIST. Н-43 (internal watchdog) — Growth.

**Growth:** Н-45 (feature flag registry), Н-47 (feedback form), Н-48 (design system).
Contacts and the Telegram link in the footer — Launch.
## Site opening order (decision after step 10)

All three directions stay and are brought to completion. The site opens in two waves.

**[WAVE-1] Import from the USA.** Calculator, broker lead, broker cabinet, broker notifications with a backup,
trust pages (how the import works, FAQ), lot catalog, account security (stage 1),
minimum legal requirements (rules, policy, consents, 18+, details), Ukrainian language, UTM and counters,
OG previews, mobile version, deployment, backups, monitoring, healthchecks.
The section of listings in Ukraine is hidden by a flag (or a "coming soon" page).

**[WAVE-2] Listings in Ukraine.** Directories of makes and localities, submission, photos, moderation,
anti-fraud, search and filters, card, seller cabinet, deals, correspondence, Telegram channel.
Enabled by a flag after readiness, on the working site.
**[GROWTH]** — after the opening, by priority.

At step 14: each task gets a label [WAVE-1], [WAVE-2] or [GROWTH]. Tasks that WAVE-1 depends on
are also WAVE-1. Separately — the critical path of WAVE-1 and its estimate in sessions.
## Decisions before step 14

**Signature of a deleted user** — «Користувач видалений» (User deleted) everywhere (1.8, 1.9 and others).
**Н-12b (SEO by make and city)** — stage 9 Growth.
**8.8** — a direct atomic UPDATE is confirmed; a buffer via Celery — Growth. Bring Н-17a into line.
**Broker service (2.7)** — by default a fixed amount; the "percent" mode is calculated from the car's purchase price
at auction. The mode and value are in the admin; confirmation by the broker — LAUNCH_CHECKLIST.
**Guest's IP (4.5)** — store an HMAC hash with a salt from .env, not the IP itself.
**Survey «Де продали?» (Where did you sell?) (4.3)** — «На AUTOforYOU», «На іншому сайті» (On another site), «Знайомим / офлайн» (Friends / offline),
«Передумав продавати» (Changed my mind), «Не хочу відповідати» (Do not want to answer). The options are edited in the admin.
**9.40 (DatabaseScheduler)** — already in core/settings.py:368; if it works — mark it done.
## Decisions after step 14

**Q15.** The audit log (1.13) — WAVE-2.
**Q16.** The B2B board (2.9) and the VIN check page (3.2b) — move to WAVE-2. Update ROADMAP:
labels, critical path, the WAVE-1 estimate.
**Q17.** The LiqPay callback is accepted at any value of the flags (with a mandatory signature check);
the flags close only the creation of new payments.
## Reconciliation with the business plan (owner's decisions)

**Principle.** Security from the audit (stage 0, critical and important findings of stage 1, 1.10, 4.1) remains
mandatory. Scope and order — per the business plan (docs/BUSINESS_PLAN.md).

**WAVE-1 = MVP of stage 0 of the business plan.** Composition:
- security and accounts (stages 0–1), password reset, email confirmation;
- calculator (correctness, the «орієнтовно» (approximate) mark, rate date, tariffs in the admin);
- import lead with attribution (see below) + notification to the broker + broker cabinet;
- 30 SEO pages «Пригон [модель] з США — ціна під ключ» (Import [model] from the USA — turnkey price) for the niche's list of models (the list is in the admin),
  with a ready calculation and a lead form. A directory of all makes is not needed for them;
- payments are off (PAYMENTS_ENABLED=false), the general checkout is closed, cars/ is disabled by a flag;
- the VIN stub (StubVinProvider) is never shown in production: only the NHTSA decoder;
- legal pages, consents, 18+, details, the disclaimer "the import service is provided by a partner";
- UTM and counters, OG previews, mobile version, the pages «Як працює пригон» (How the import works) and FAQ;
- deployment on Hetzner CX23 (or CAX11) with settings for 4 GB: GUNICORN_WORKERS=2, Next.js standalone,
  Celery --concurrency=2; backups pg_dump → Cloudflare R2; Sentry; /healthz; UptimeRobot.

**Listings in Ukraine in WAVE-1 — "seeding" mode.** The section is public (viewing, search, card,
phone reveal under the Q2 rules), but only staff/admin can post — the owner enters the listings
of sellers manually with their consent. Self-service submission by users — WAVE-2.
Flag: C2C_PUBLIC_POSTING_ENABLED=false (together with 6.7: the section is visible, submission is closed).

**WAVE-2 — opening listing submission and the "Americans" niche:**
- login / phone confirmation via the Telegram bot («Поділитися контактом» (Share contact)), mandatory for submission;
  SMS — an adapter, disabled (Growth);
- the field «Пригнано зі США» (Imported from the USA), VIN is mandatory for the badge, a link to the auction history;
- a block on the card «Купити готове vs пригнати схоже» (Buy ready vs import similar) with the calculator result (F7);
- moderation, anti-fraud, the rest from the current WAVE-2.

**FROZEN** (the code stays, routes return 404 by flag, not in navigation or sitemap):
the lot catalog /listings with the Apify import, the B2B board, dealers, shipments (container tracking),
VIN reports (instead of them — the partner link carVertical, the address in .env).
Critical findings in frozen modules are closed by the flag; full fixes — when unfrozen.

**Import lead — attribution (section 6 of the business plan):**
- lead ID of the form AFY-2026-0001 (sequential, unique), shown to the client after sending
  as a promo code «Назвіть менеджеру код AFY-…» (Give the manager the code AFY-…);
- fields: phone (required), name, make/model or class, budget «під ключ» (turnkey), when the car is needed, city,
  email (optional); automatic: UTM, page, calculation snapshot;
- a mandatory checkbox of consent to pass contacts to the partner (the partner's name is in the admin);
- journal: each lead with its ID and time goes to the Telegram group with the partner (the record is the proof)
  and is stored in the DB without the possibility of deletion by the broker; CSV export of the journal — WAVE-1;
- qualification (hot/cold by the 4 criteria of section 6) — a field in the broker cabinet;
- statuses for the monthly reconciliation: not reached «не дозвонились», thinking «думає», deposit «депозит», bought «куплено», refused «відмова»
  (in addition to the stages from the decisions of step 6).

**Promotion tariffs** — the prices from section 5 of the business plan as default values in the admin
(bump 25, TOP 7 days 79, TOP 30 days 199, renewal 0 for private sellers / 29 for platforms).
New types (colour highlighting «виділення кольором», package «Швидкий продаж» (Quick sale), guarantee, «Перевірений американець» (Verified American)) — Growth,
together with enabling payments. Promo codes for free promotion — Growth.

**Not code (LAUNCH_CHECKLIST, owner's actions):** a contract with the partner under section 6 of the BP, FOP 3rd group
(KVEDs 63.12, 73.11 — confirm with the accountant), domain, Hetzner, Cloudflare (DNS, SSL, R2),
Search Console, seeding of 30 listings, the stop criterion for the 9th month.## Decisions after prompt 02

They close the open questions of the reconciliation with the business plan (`docs/audit/40_BUSINESS_PLAN_SYNC.md` §8, `ROADMAP.md`).

1. **Seeding — the light variant.** Staff enter listings through the Django admin. Tasks 4.2, 4.5a, 8.4 — in WAVE-2. The listings section in WAVE-1 is public (viewing, search, card), the phone — only for logged-in users.
2. **Listing term** — 60 days (setting in the admin), renewal free. This replaces Q9 (30 days) and closes 05-Q6.
3. **`VIN_REPORTS_ENABLED`** confirmed, default `false`.
4. **4.1** uses the same `PAYMENTS_ENABLED` that 6.7 introduces.
5. **Two fields:** `status` and `partner_status`.
6. **To the Telegram group with the partner** — only the AFY-ID, make/model, budget, city, time. Without name and phone. The broker gets the contacts in a personal notification and in the cabinet.
7. **Limits of Brevo/Sentry/R2** — a LAUNCH_CHECKLIST item "check at registration". Server: CX23 main, CAX11 backup; in 7.3 — building images for amd64 and arm64.
8. **6.7:** if it exceeds 2 sessions, split it into 6.7a/6.7b.
## Decisions from the review of 2026-11-11 (stage 10)

**10.1 (2026-11-19).** The total in USD («РАЗОМ» (TOTAL)) — the full amount with excise, VAT and the pension fee at the rate of the calculation snapshot (the same as for `total_uah`). The old value (without customs payments) stays in the snapshot under the old name `total_usd`; the new field is `total_usd_full`. Task: `docs/tasks/10.1-total-usd-full.md`.

**The owner's decisions of 2026-11-20.**
- Confirmed: the thresholds of the "no response" alerts 2 h / 24 h (10.6); the lead duplicate window 60 min (10.13); the minimum unique landing text length 600 characters (10.10); the texts of `title`/`h1`/`description` of the home page (10.9).
- On a Redis throttle failure the lead and the calculator are fail-open; the CAPTCHA — 503 and a backup contact (10.16).
- To the broker in Telegram, the email and the lead list — the full amount with customs `{total_usd_full}` (commit `7545dfa`).
- Photos of listings with `rejected` and `sold` are deleted after `LOCAL_LISTING_PHOTO_PURGE_DAYS` (30) days; `hidden`/`expired` are not touched (restorable); there is no `archived` status.
- The unused `nginx/nginx.conf` is deleted (10.21, commit `0a076e6`).
- The owner will fill in the admin personally: the «Довіра» (Trust) block, tips «як перевірити авто» (how to check a car), the moderation term, the backup broker chat_id.
- Hybrid excise: under items 215.3.5-1 of the PKU (Tax Code of Ukraine, tax.gov.ua) hybrids 8703 40/50/60/70 are calculated by the ICE formula (base per ICE type × volume/1000 × age coefficient K); petrol ≤3000 — base €50 (€5 per 100 cm³), >3000 — €100 (€10 per 100 cm³). Corrected in the seed (migration `pricing/0013`). Open questions for the broker (diesel hybrid, PHEV) — `docs/LAUNCH_CHECKLIST.md`, section 4.1.

## Test stack and the live .env
The e2e stack must not read the live .env. In docker-compose — a separate environment file for e2e
(for example docker-compose.e2e.yml with env_file: .env.e2e, template .env.e2e.example without keys).
Do it in task 7.3 (or earlier, if the task itself brings up the e2e stack). Resetting the throttling
(redis FLUSHALL) — a step before an e2e run in the test documentation.

**2026-10-13:** done in task 0.6 (moved from 7.3 after the plan review). In 7.3 — only do not break the override.
