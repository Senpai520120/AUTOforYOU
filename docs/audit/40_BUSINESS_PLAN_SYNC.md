# Reconciliation of ROADMAP with the business plan (prompt 02, step 1)

Sources: `docs/BUSINESS_PLAN.md` (sections 1–6, 8–10), `docs/ANSWERS.md` → «Reconciliation with the business plan (owner's decisions)» [Reconciliation with the business plan (owner's decisions)], `ROADMAP.md` (75 tasks, [WAVE-1] = 59 items / 93 sessions, [WAVE-2] = 20 / 34).
The code was not changed. This is a table of discrepancies: the task files and ROADMAP are edited at step 2.

Principle (ANSWERS): the security from the audit stays; the scope and the order — per the business plan (BP).
Notation of «Decision» [Decision]: **ANS** — section «Reconciliation with the business plan»; **Q15/Q16/Q17** — «Decisions after step 14» [Decisions after step 14].

## 0. What was found right away (important for step 2)

1. **Q16 is not applied in ROADMAP.** Q16 moves 2.9 and 3.2b to [WAVE-2], but in ROADMAP both are marked [WAVE-1]. Moreover, ANS is newer and stronger: B2B, dealers, shipments, VIN reports — [FROZEN] (not [WAVE-2]). **ANS applies**; Q16 loses its force in the part «move to [WAVE-2]».
2. **«Seeding» in [WAVE-1] pulls in C2C tasks.** ANS: the ads section is public (viewing, search, card, phone per Q2), and only staff post. The phone for a guest per Q2 is 4.5 (captcha, limit, HMAC-IP), the form and photos for staff are 4.2 and 8.4. All three are now [WAVE-2], and 4.5 depends on 4.3a. It is necessary to decide what of this is mandatory (see §3, line С-1).
3. **Entry via the Telegram bot: ANS ≠ BP.** BP puts it into the MVP (days 5–9) and makes phone confirmation in the lead form «immediately confirmed». ANS: [WAVE-2], mandatory for submitting. For [WAVE-1] the phone in the lead is not confirmed (captcha + honeypot from 2.1).
4. **`cars/`: BP — «delete», ANS — «switched off by a flag».** ANS applies (CLAUDE.md: legacy, kept temporarily; in 2.8 per Q7 `/api/calculate/` is already switched off by a flag). It is necessary to check that the front-end routes are closed too (see §6, code-scout result).
5. **The tags of 2.8–2.11, 3.2, 3.3, 5.2, 6.6 are outdated** relative to ANS (all [WAVE-1][LAUNCH] → [WAVE-1][LAUNCH]).
6. **«Орієнтовно» [Approximate] and the date of the rates** (section 8, «Wrong calculation» [Wrong calculation]) — present in 2.5; the monthly reconciliation with the partner is not code.

## 1. Section 1 of BP: audit, «Minimum changes before the MVP» [Minimum changes before the MVP], modules

### 1.1 Ten MVP items

| # | Requirement of BP | Where in ROADMAP | Status | Decision | What to change |
|---|---|---|---|---|---|
| 1 | Import lead form: ImportLead (name, phone, budget, make/model, timing, UTM, status, lead_id), a button on the calculator and in each ad, a notification in Telegram | 2.1, 2.2, 2.3, 2.4, 2.12, 2.14 | **diverges** (fields, ID, journal — see §3) | ANS «Import lead — attribution» [Import lead — attribution] | 2.1: fields budget, «коли потрібне авто» [when the car is needed], city, ID AFY-…; 2.3: show the code to the client; the button «Пригнати такий же» [Import the same] in the ad card — in [WAVE-2] together with block F7 (in [WAVE-1] the ad card exists only in seeding mode) |
| 2 | Login/phone confirmation via the Telegram bot (share contact) | 5.4 (only texts and commands) | **not in the plan** | ANS: [WAVE-2]; SMS — an adapter, switched off (Growth) | New task 4.10 [WAVE-2], ~2 sessions; the SMS adapter — a Growth line |
| 3 | Close the common LiqPay checkout (`listing_unlock`/`listing_vip`) | 6.7 (flag), 4.1 ([WAVE-2]), 9.39 | **matches** | Q17, ANS «payments are switched off» | 6.7: confirm that creating payments is closed by `PAYMENTS_ENABLED=false`, the callback is accepted with a signature |
| 4 | HTTPS + domain + backups pg_dump → R2 | 7.1, 7.4, 7.5, 7.2 (R2 for media) | **matches** | ANS «deployment» [deployment] | 7.4: check that R2 (S3-compatible) is described as the main option and that there is a monthly trial restore; the R2 account itself — LAUNCH_CHECKLIST |
| 5 | Password reset, email confirmation, free SMTP | 1.6, 1.7, 3.4a | **matches** | — | 3.4a/LAUNCH_CHECKLIST: Brevo/Resend Free as the recommended SMTP, limits ~300/day and ~3000/month — **TO CHECK** (BP itself marks this «from memory») |
| 6 | Hide the VIN stub, keep NHTSA | 3.2a, 3.2b | **diverges** (3.2 builds the whole Opendatabot/carVertical/`/vin-check` contour) | ANS: VIN reports are frozen; `StubVinProvider` is not shown in production; instead of a report — a partner link to carVertical | 3.2a: narrow down to «NHTSA + the stub is forbidden in production + `CARVERTICAL_PARTNER_URL` in .env + a link in the calculator/SEO pages»; Opendatabot and real carVertical — freeze (the adapters stay in 3.1, mode off). 3.2b → [FROZEN]. The critical 03-S2/03-S3 (SSRF/leaks in registries) are closed by the endpoints being behind a flag |
| 7 | Analytics: Cloudflare Web Analytics or GA4 through the ready consent + Sentry | 3.5, 7.6, 1.14, 8.7 | **partial** | ANS: «UTM and counters» [UTM and counters] [WAVE-1] | 3.5: keep GA4 (with consent) and Cloudflare Web Analytics (a script without cookies, in CSP); Meta/TikTok pixels → Growth (BP does not ask for them; the main traffic per BP is SEO and Telegram) |
| 8 | Sole-proprietor details (ФОП [FOP]) and the offer | 1.12 (details), 9.27 (offer, Growth) | **matches** | ANS: payments are switched off → the offer is not needed until they are switched on | 1.12: details in `SiteSettings` (the owner fills the fields after registering the FOP); the offer remains a condition of `PAYMENTS_ENABLED` (9.27) |
| 9 | Tariff «Colour highlight» [Colour highlight], package «TOP + raises» [TOP + raises] | 9.18 (HIGHLIGHT, VIP, promo codes, Growth) | **matches on timing** (Growth), diverges in content | ANS «Tariffs» [Tariffs] | 9.18 to be supplemented: «Швидкий продаж» [Quick sale], guarantee, «Перевірений американець» [Verified American] (see §5) |
| 10 | SEO landing pages «Buy [make] [model] in [city]» and «Import [model] from the USA — all-inclusive price» | 6.3 (sitemap/OG), 9.9 (Growth) | **partial**: «Buy … in [city]» = 9.9 (Growth); «Import …» = **not in the plan** | ANS «30 SEO pages» [30 SEO pages] | New task 2.16 [WAVE-1] (see §4) |

### 1.2 Modules «keep / freeze / delete»

| Module of BP | Decision of BP | Label in ROADMAP now | Decision of ANS | What to change |
|---|---|---|---|---|
| Calculator `/calculator` | keep, the main lead magnet | 2.5, 2.6, 2.7 [WAVE-1] | matches | No changes. The calculation result leads to the lead form (2.3) |
| Lot catalogue `/listings` (Apify, Copart/IAAI photos) | freeze (or without photos) | 2.8 [W1], 2.11 [W1], 3.3 [W1], 5.2 [W1] | FROZEN | Rewrite 2.8: «flag `LOTS_ENABLED=false` → 404, remove from navigation and sitemap, close creation and private fields (04-S1/04-S2)». 2.11, 3.3 → FROZEN (lot photos are off: mode `off` by default). 5.2 → [WAVE-2] (publication to the channel is built on C2C, not on lots) |
| VIN reports | replace with a partner link | 3.2a, 3.2b [W1] | frozen, carVertical link | See §1.1 item 6 |
| b2b, dealers | freeze | 2.9 [W1] (per Q16 — W2) | FROZEN | 2.9 → FROZEN; flags `B2B_ENABLED`, `DEALERS_ENABLED` |
| shipments | freeze | 2.10 [W1] | FROZEN | 2.10 → FROZEN; flag `SHIPMENTS_ENABLED`; remove `/me/shipments` from navigation |
| `cars/` | delete | «do not touch» + flag in 2.8 (Q7) | switched off by a flag | Keep; in 2.8 make sure that both the API and the front end are closed. Physical deletion — a separate Growth item (9.40) |

For each frozen module: the routes return 404 by the flag, not in navigation, not in the sitemap; the code and the tests remain. Critical findings are closed by the flag, the full fix — when unfreezing (ANS).

### 1.3 Composition of the MVP (section 1 + section 10 of BP) against the current [WAVE-1]

| Part of the MVP | In [WAVE-1] now | Excess in [WAVE-1] (per BP/ANS) | Missing |
|---|---|---|---|
| Security, accounts, password, email | 0.x, 1.x | — | — |
| Lead + attribution | 2.1–2.4, 2.12, 2.14 | — | AFY-ID, journal, CSV, qualification, reconciliation statuses, consent for the partner (2.15) |
| Calculator | 2.5–2.7 | — | — |
| SEO of the calculator | 6.3 (sitemap, OG) | — | 30 model pages (2.16) |
| Lot catalogue | 2.8, 2.11, 3.3, 5.2 | all four | — |
| B2B, dealers, containers | 2.9, 2.10 | both | — |
| VIN reports | 3.2a, 3.2b | 3.2b and most of 3.2a | partner link |
| Ads section «seeding» | 6.7 (hidden entirely) | — | the mode «visible, but posting only by staff» (flag `C2C_PUBLIC_POSTING_ENABLED`), the phone for a guest, the form for staff, photos |
| Hetzner deployment, R2, Sentry, UptimeRobot | 7.1–7.7a | — | settings for 4 GB (7.3/7.5) |

## 2. Section 2 of BP: infrastructure (CX23, 4 GB, R2)

| Requirement of BP | Where | Status | What to change |
|---|---|---|---|
| Hetzner CX23 (backup CAX11, ARM) | 7.5 «for any VPS» [for any VPS] | **partial**: the images may not build for ARM | 7.5/7.3: Dockerfiles without architecture-dependent wheels, a build check for `linux/arm64` in CI or a mark «CAX11 not checked». The backup option CAX11 — LAUNCH_CHECKLIST |
| `GUNICORN_WORKERS=2` | 7.3 (the variable exists, «usually 2×cores+1» [usually 2×cores+1]) | **diverges** in value | 7.3: the default value for the production template `2`; a comment about 4 GB |
| Celery `--concurrency=2` | none | **not in the plan** | 7.3: `--concurrency` from `.env` (default 2) |
| Next.js `output: standalone` | 7.3 | **matches** | — |
| Total memory use of 8 containers on 4 GB | none | **not in the plan** | 7.3: `mem_limit` on the services in compose, `vm.swappiness`/swap file — a step in 7.5 or LAUNCH_CHECKLIST; check `docker stats` in 7.7a |
| R2 for photos | 7.2 (STORAGES, `S3_ENDPOINT_URL`, 12-C6), 2.11 (`NEXT_PUBLIC_IMAGE_HOSTS`) | **matches** | move `NEXT_PUBLIC_IMAGE_HOSTS` from 2.11 to 7.2 (2.11 is frozen, but the hosts are needed for ad photos) |
| pg_dump → R2 | 7.4 | **matches** | see §1.1 item 4 |
| Cloudflare in front of the site | 1.5 (NUM_PROXIES, mark), 7.1 (`TLS_MODE=external`) | **partial** | 7.1: with Cloudflare — `real_ip_header CF-Connecting-IP` + `set_real_ip_from` (Cloudflare ranges) in nginx, otherwise the IP in the limits (1.5) and the HMAC-IP (4.5) will be Cloudflare's IP. Now it is a «LAUNCH_CHECKLIST item» — move it into the code of 7.1 |
| UptimeRobot, Sentry | 7.6 + LAUNCH_CHECKLIST | **matches** | — |
| Domain, SSL | 7.1, LAUNCH_CHECKLIST | **matches** | — |
| Phone confirmation: bot + SMS reserve | — | see §1.1 item 2 | 4.10 [W2]; SMS adapter [Growth] |
| ЕСВ (single social contribution), taxes, ПРРО (cash register system) | not code | — | LAUNCH_CHECKLIST section 6 (for the accountant: group 3, КВЭД [economic activity code], whether ПРРО is needed) |

## 3. Section 6 of BP: the import funnel (lead form and attribution)

| Requirement of BP | Where | Status | Decision (ANS) | What to change |
|---|---|---|---|---|
| Entry points: a button in the card, a form after the calculation, the bot `/prigon`, SEO pages | 2.3 (calculator, lot), 2.16 (SEO) | **partial**; the bot `/prigon` — **not in the plan** | a button in the ad card — [WAVE-2] (F7); `/prigon` — Growth | 2.3: the form on the SEO pages (2.16) with the same component; a Growth line «command `/prigon` in the bot → creates a lead» |
| Form of ≤5 fields: phone, make/model, budget, timing, city | 2.1 (name, phone, contact method, consent, email optional) | **diverges**: no budget, timing, city | ANS: phone (required), name, make/model or class, budget «під ключ» [all-inclusive], when the car is needed, city, email (optional) | 2.1/2.3: add `budget_usd`, `needed_when` (choices), `city`; keep the contact method optional (Q4 of step 6). The phone and the consent remain required. Keep «≤5 fields» by order: required — phone + consent, the rest «more» |
| Automatically: UTM, source page, calculation | 2.1 (snapshot, utm, referrer, entry/page url), 2.14 | **matches** | — | — |
| Consent to transfer contacts to the partner [name] | 1.14 (`ConsentRecord`), 2.1 (`consent_at`) | **partial**: consent to processing exists, to transfer to the partner — no; the partner's name in the admin panel — no | ANS: a mandatory checkbox, the name in the admin panel | 1.14: consent type `partner_transfer` with the version of the text; 1.12: field `SiteSettings.partner_name` (+ the partner's legal entity for the policy); 2.1: without this consent — 400; the checkbox text inserts the name |
| Privacy policy naming the partner | 1.12 (§5 of the policy) | **partial** | — | 1.12: the data recipient — «partner (name from settings)» [partner (name from settings)] + the disclaimer «the import service is provided by the partner, not AUTOforYOU» (BP §6 item 8, §8) |
| Unique lead ID AFY-2026-0142 | — | **not in the plan** | ANS: AFY-2026-0001, sequential, unique, shown to the client | 2.1: field `public_id`; generation under `select_for_update` on a counter per year (or a separate counter table), a unique index; not used as a secret/access |
| Promo code for the client: «Назвіть менеджеру код AFY-…» [Name the code AFY-… to the manager] | — | **not in the plan** | ANS (as a promo code) | 2.3: the screen «Заявку прийнято» [Request accepted] shows the code and text; in the email/Telegram to the client — the same code. The $50 discount is a term of the contract, not calculated in the code |
| Journal: a lead with ID and time goes to the Telegram group with the partner | 2.2 (Telegram to the broker), 2.12 (reserve) | **partial**: 2.2 sends to the broker in a personal/service chat, not to the common group with the partner | ANS: the record in the group is proof | 2.2/2.12: setting `LEAD_JOURNAL_CHAT_ID` (may coincide with the broker's chat); the message contains `public_id`, time in UTC, source; **personal data to the group: name, phone — only if the consent `partner_transfer` is given** (the service checks it); `message_id` is written to the lead as a delivery receipt; a retry on failure (2.12) |
| The journal is kept without the possibility of deletion by the broker | 2.1 (`LeadStatusChange`), 2.4 | **partial** | ANS | 2.1/2.4: the broker has no `delete_lead` right; in the admin panel deleting a lead is disabled for everyone except the superuser; anonymisation on account deletion (1.8) does not erase `public_id`, the date and statuses. A 403 test in 1.11 |
| CSV export of the journal | 9.33 (Growth) | **diverges by wave** | ANS: [WAVE-1] | Move the export of leads from 9.33 to 2.15: CSV of leads only (ID, time, status, qualification, source, consent), without extra personal data; access — admin and broker; 🔒 |
| Qualification «hot/cold» by 4 criteria | 2.4 (statuses), 9.23 (CRM, Growth) | **not in the plan** | ANS: a field in the broker's cabinet | 2.15: `qualification` (`hot`/`cold`/`unrated`) + 4 boolean check fields (budget ≥ $8000, timing ≤ 3 months, knows about repairs, ready for a deposit); «hot» = ≥3 of 4 (the threshold 3 and the sum 8000 — settings of the admin panel, not hard-coded); a filter and a column in the list |
| Cold leads — into the bot's mailing | — | **not in the plan** | not decided | Growth line: mailing of selections to cold leads (requires a consent to mailing — a separate one, not the same as the consent to transfer to the partner) |
| Attribution window 6–12 months | — | **not in the plan** (contract) | not code | 2.15: `attribution_until` = `created_at` + N months (N in settings, default 12) — just a visible field in the journal/CSV |
| Statuses of the monthly reconciliation: not reached / thinking / deposit / bought / refusal | 2.4: new, in progress, contract, car bought, on the way, customs clearance, issued, refusal, spam | **diverges**: partly overlap | ANS: «in addition to the stages from the decisions of step 6» | 2.1/2.4: a separate field `partner_status` (not_reached/thinking/deposit/bought/refusal), not to be confused with the internal `status`; both in the CSV. **Open question:** whether to merge them (bought ≈ car bought, refusal is common) — by default we keep two fields, because `status` is changed by the broker, and `partner_status` comes from the partner's report |
| Monthly reconciliation (the partner sends statuses) | — | not code | — | Uploading the partner's report — Growth (9.23). In [WAVE-1] the broker enters `partner_status` manually |
| Metrics of stage 0/1 (leads, qualified, visitors) | 8.7 (counters), 9.32 (dashboard, Growth) | **partial** | BP §9: transition metrics | 2.15: a simple admin page «Funnel for the month» [Funnel for the month]: leads, of them hot, by source, by `partner_status`. No charts (charts — 9.32) |
| Expectations on conversion | — | not code | — | — |
| Contract with the partner (10 items) | — | not code | ANS: LAUNCH_CHECKLIST | Step 2: the checklist of questions for the lawyer/accountant from §6 of BP |
| The partner link to carVertical as income | 3.2a | **partial** | ANS | see §1.1 item 6 |

## 4. Section 4/9/10 of BP: SEO pages and the niche

| Requirement of BP | Where | Status | Decision (ANS) | What to change |
|---|---|---|---|---|
| 30–50 pages «Пригон [model] з США — ціна під ключ» with a real calculation and a lead form | — | **not in the plan** | ANS: 30 pages [WAVE-1], the list of models — in the admin panel, a directory of all makes is not needed | **New 2.16** [WAVE-1], ~3 sessions: model `ModelLandingPage` (make/model — as text, years, typical calculation inputs: the auction price, fuel, volume, location, port — all admin-panel fields, `is_published`, slug, texts); the page `/prigon/<slug>` (SSR/ISR) calls the calculator **on the server** with the saved inputs (a pure function, rates from the DB, `is_estimate: true`, the date of the rates on the page); the lead form (2.3) prefilled with the model; `generateMetadata`, canonical, OG (6.3), inclusion in the sitemap; JSON-LD `FAQ`/`Product` not required (Growth); a command `seed_landing_pages` for the 30 starting models of the niche of BP (the list — data, not code); tests: the page is not published without a calculation, the snapshot gets into the lead. The limit 30 → 50: only the admin panel, no code |
| Evidence calculation «import of an analogue ~$14 200, 2–3 months» | — | delivery timing — **no** | not decided | In `ModelLandingPage` a field «Орієнтовний термін» [Approximate timing] (text, admin panel); not calculated |
| The «American» niche: a field «Пригнано зі США» [Imported from the USA], VIN for the badge, a link to the auction | 9.1 (Growth, «imported from», VIN) | **diverges by wave** | ANS: [WAVE-2] | New **4.11** [WAVE-2], ~2 sessions: field `imported_from_usa`, VIN is mandatory for the badge, `auction_history_url`; depends on 4.2, 8.3. Trim 9.1 accordingly |
| Block «buy ready vs import» on the card (F7) | — | **not in the plan** | ANS: [WAVE-2] | **New 4.12** [WAVE-2], ~2 sessions: a block on the C2C ad card, the calculator's calculation by the ad's inputs (make/year/fuel; the price of an analogue — a setting/estimate, **not** invented), the lead form prefilled. Depends on 2.5, 2.16, 4.11 |
| «Buy [model] in [city]», «Cars from the USA in [city]» | 9.9 (Growth, after 8.1, 8.2) | **matches** (BP: 4–8 months) | Q: 9.9 Growth | No changes |
| Telegram channel with a daily selection «lot + calculation» | 5.2, 5.3, 5.4 | **partial** | — | 5.2 → [WAVE-2] (without lots, on C2C). «Selection with a calculation» — a Growth line (depends on 5.2/5.3). Until then the owner runs the channel manually (LAUNCH_CHECKLIST) |
| Content (2 articles/month) | 9.31 (blog, Growth) | matches in substance | — | In [WAVE-1] articles are not needed: the site has only the pages of 2.13 |
| Import by link at the seller's request | — | **not in the plan** | not decided | Growth line: «import of one's own ad by link» — only at the request of the ad's owner, with confirmation; legally — a question for the lawyer |
| Manual seeding of 30–50 ads | see §0 item 2 | — | ANS | LAUNCH_CHECKLIST + the seeding mode (§6 line С-1) |
| Ban on automatic parsing/cross-posting | — | **matches** (there is no parsing in ROADMAP; 9.22 — CSV and feeds by URL with SSRF protection) | — | 9.22: a mark «only feeds that the seller sent/confirmed themselves» |
| Communities, service stations, partner-importer | not code | — | — | LAUNCH_CHECKLIST: the badge «Restored at [service]» — Growth (a line in 9.24/9.25 where it fits) |

## 5. Section 5 of BP: tariffs and types of promotion

| Requirement of BP | Where | Status | Decision (ANS) | What to change |
|---|---|---|---|---|
| Default prices: raise 25, TOP 7 days 79, TOP 30 days 199, extension 0 for private sellers / 29 for dealerships | 4.1 (tariffs in the DB), 9.16 | **partial**: now 29/49/99/299 | ANS: the default values in the admin panel | 4.1 [WAVE-2]: a data migration with the new values; «extension 0 / 29» requires distinguishing a private seller from a dealership → depends on the «dealership» attribute (the count of active ads > the limit, the limit in settings, 8.5) — in 4.1 only the values, the logic of the distinction — 9.18 |
| Publication: private seller — 0 for up to 3 active, 60 days; dealership — 0 for the first 6 months, then 49–99 UAH | 8.5 (submission limits, settings) | **partial** | not decided in detail | 8.5: the limit 3 and the period 60 days — admin-panel settings; paid publication for dealerships — Growth (line 9.18) |
| Colour highlight 39 UAH, 7 days | 9.18 (HIGHLIGHT) | matches (Growth) | ANS: Growth together with payments | 9.18: default price 39 |
| Package «Швидкий продаж» [Quick sale] 149 UAH (TOP + highlight + 3 raises) | — | **not in the plan** | ANS: Growth | Supplement 9.18 |
| Guarantee «TOP < 100 views — we extend» | — | **not in the plan** | ANS: Growth | Supplement 9.18; depends on 8.8 (events by day). The threshold 100 — a setting |
| «Перевірений американець» [Verified American] 199–299 UAH | — | **not in the plan** | ANS: Growth | **New 9.41** [GROWTH]; depends on 4.11 |
| First 3 months free through a promo code; paid when ≥150 views/7 days for TOP | 9.18 (promo codes) | matches in substance | ANS: Growth | The threshold 150 — a setting (a hint to the owner in the admin panel), there is no automatic enabling of payments |
| Ban on «more expensive than RIA», price comparison | — | not code | — | — |

## 6. Section 8 of BP: risks requiring code

| Risk | What already exists | What needs to change |
|---|---|---|
| The partner «loses» clients | AFY-ID, journal, consent — see §3 | 2.15 |
| 2–3 partners by the 6th month; «the service is provided by the partner» | one `partner_name` | Growth: a directory of partners (`Partner`) and a choice of partner on the lead. In [WAVE-1] one name in the settings; in 2.1 `lead.partner_name` is copied as a snapshot (so that a change of name does not rewrite the history) |
| The catalogue is empty | — | not code; seeding mode |
| Scammers and resellers | 1.6, 1.2, 8.5, 9.3 | entry only through a confirmed phone — 4.10 [W2]; manual moderation of the first ads — provided by staff-only submission in [WAVE-1]; anti-spam «hard» — 8.5 [W2] |
| Photos Copart/IAAI | 2.11 | 2.11 frozen, mode `off` |
| Personal data and transfer to the partner | 1.14, 1.12, 1.8 | see §3 |
| FOP and LiqPay | `PAYMENTS_ENABLED=false` | not code |
| Wrong calculation | 2.5 («орієнтовно» [approximate]), 2.6 | Add to the calculator page and SEO pages the date of the last update of the rates (field `valid_from` of the active rate). In 2.5 check that it is there |
| Hole in LiqPay | 6.7, 4.1, Q17 | see §1.1 item 3 |
| Loss of data | 7.4 | a monthly trial restore: a reminder in LAUNCH_CHECKLIST; the watchdog «backup freshness» — 9.34 (Growth) — **keep Growth**, BP gives only a manual check |
| Load | 7.3, 7.5 | §2 |
| Change of rules/rates | rates in the DB | matches |
| Burnout | 2.2, 8.9, 7.6 (alerts) | matches; «automate notifications» is already closed |
| Hard stop criterion of the 9th month | — | not code; LAUNCH_CHECKLIST |

## 7. Summary

### What to add (new tasks)

| No. | Task | Wave | Sess. | Depends on |
|---|---|---|---|---|
| 2.15 | Lead journal: public_id AFY, partner consent, journal to the group, qualification, `partner_status`, attribution window, CSV, page «Funnel for the month» 🔒 | WAVE-1 | 2 | 2.1, 2.2, 1.14 |
| 2.16 | 30 SEO pages «Пригон [model] з США — ціна під ключ» (admin panel + server calculation + form) | WAVE-1 | 3 | 2.3, 2.5, 2.6, 6.3, 2.13 |
| 4.10 | Entry and phone confirmation via the Telegram bot (share contact) 🔒 | WAVE-2 | 2 | 5.4, 1.6 |
| 4.11 | Field «Пригнано зі США», VIN for the badge, a link to the auction history | WAVE-2 | 2 | 4.2, 8.3 |
| 4.12 | Block «Купити готове vs пригнати схоже» [Buy ready vs import similar] on the card (F7) | WAVE-2 | 2 | 2.5, 2.16, 4.11 |
| 9.41 | «Перевірений американець» — a paid badge | GROWTH | — | 4.11, 4.1 |
| 9.42–9.46 | Growth (lines without files): the command `/prigon` in the bot; mailing to cold leads (with a separate consent); a selection «lot + calculation» to the channel; the SMS adapter for confirmation; import of one's own ad by link | GROWTH | — | where it fits |

Supplements to existing tasks (without new files): 1.12 (`partner_name`, disclaimer, data recipient), 1.14 (consent `partner_transfer`), 2.1 (lead fields, `public_id` in the model), 2.3 (screen with the code, form in 2.16), 2.4 (qualification fields, `partner_status`), 3.2a (narrowing), 3.5 (Cloudflare Web Analytics, pixels — Growth), 4.1 (new prices), 6.7 (flag `C2C_PUBLIC_POSTING_ENABLED`), 7.1 (real IP behind Cloudflare), 7.2 (`NEXT_PUBLIC_IMAGE_HOSTS`), 7.3 (4 GB: workers, concurrency, `mem_limit`), 7.5 (CAX11/ARM), 8.5 (limits), 9.18 (new types), 9.1 (trim — part goes to 4.11).

### What to move between waves and what to freeze

| Task | Was | Becomes | Sess. | Note |
|---|---|---|---:|---|
| 2.8 | W1 | W1, rewrite as «freeze + close creation» | 1 → 2 | flags `LOTS_ENABLED`, `B2B_ENABLED`, `DEALERS_ENABLED`, `SHIPMENTS_ENABLED`, navigation, sitemap, `cars/` |
| 2.9 B2B and dealers | W1 (Q16: W2) | FROZEN | 2 | |
| 2.10 Containers | W1 | FROZEN | 2 | |
| 2.11 Lot photos | W1 | FROZEN | 1 | mode `off` |
| 3.2a | W1 | W1, narrowed | 2 → 1 | NHTSA + stub ban in production + carVertical link |
| 3.2b `/vin-check` | W1 (Q16: W2) | FROZEN | 1 | |
| 3.3 Lot source | W1 | FROZEN | 2 | the dependency of 3.4a on 3.3 disappears |
| 5.2 Publication of lots to the channel | W1 | WAVE-2 | 2 | built on C2C, together with 5.3 |
| 6.6 Mobile panel of the card | W1 | WAVE-2 | 1 | there is no lot card; on the SEO pages its own panel in 2.16 |
| 2.1 | W1 | W1, +1 | 2 → 3 | new fields, `public_id`, consent |
| 6.7 | W1 | W1, +1 | 1 → 2 | submission flag, staff right |
| 4.2 Ad form | W2 | **W1 (seeding)** | 2 | only for staff; **disputed**, see С-1 |
| 4.5 Phone for a guest (part) | W2 | **W1 (seeding)**, split into 4.5a (W1) / 4.5b (W2) | 2 → 1 + 1 | break the dependency on 4.3a or bring the statuses `blocked`/`hidden` into 6.7 |
| 8.4 Photos: resizing, thumbnails | W2 | **W1 (seeding)** | 1 | without it 30 ads with phone photos slow down the mobile version |
| 3.5 Analytics | W1 | W1, narrowed | 1 | pixels → Growth |

### What to freeze (total)

The lot catalogue `/listings` with Apify import and photos; the B2B board; dealers; containers (`shipments`); VIN reports and `/vin-check`; the Opendatabot and real carVertical integrations (mode off); `cars/` (switched off by a flag). In total **8 sessions** are frozen (2.9, 2.10, 2.11, 3.2b, 3.3).

### Session count of WAVE-1

The calculation is approximate — the exact figures at step 2, after the task files are edited.

| | Items | Sessions |
|---|---:|---:|
| Now (ROADMAP) | 59 | 93 |
| Leaves: 2.9, 2.10, 2.11, 3.2b, 3.3 (frozen), 5.2, 6.6 (to W2) | −7 | −11 |
| Narrowing 3.2a (−1) | 0 | −1 |
| Added: 2.15 (2), 2.16 (3) | +2 | +5 |
| Grows: 2.1 (+1), 2.8 (+1), 6.7 (+1) | 0 | +3 |
| Seeding moves from W2: 4.2 (2), 4.5a (1), 8.4 (1) | +3 | +4 |
| **Total WAVE-1** | **57** | **93** (−12 +12) |

So **12 sessions leave WAVE-1** (11 freezing/moving + 1 narrowing) and **12 are added** (5 new + 3 growth + 4 seeding). Without «seeding» (if it turns out not to be needed) WAVE-1 = 89. The estimate of the critical path (18 sessions) does not grow: 3.3 stops standing before 3.4a, and the chain 2.1 → 2.3 → 2.16 is shorter.

**WAVE-2:** 20 items / 34 sessions → 3 items move to W1 (4.2, 4.5a, 8.4: −4 sessions), 5.2 (+2), 6.6 (+1), 4.10 (+2), 4.11 (+2), 4.12 (+2) come in; 4.5b stays (+1). Total ≈ **26 items / 38 sessions**. GROWTH: +6 lines (9.41–9.46), without an estimate.

## 7a. Code facts for the freezing (code-scout)

- There are no module-enabling flags in `core/urls.py` and `core/settings.py`; `listings`, `shipments`, `cars` are connected unconditionally (`core/urls.py:20,21,31,32,34`; `core/settings.py:65-70`). `C2C_ENABLED` does not yet exist in the code (only in task 6.7).
- Navigation: `/listings` — `Header.tsx:42`, also `app/page.tsx:112,130,214`, `error.tsx:30`, `not-found.tsx:18`, `ListingDetail.tsx:24`; `/b2b` — `Header.tsx:49`; `/dealers/apply` — `Header.tsx:51`, `app/b2b/page.tsx:40`; `/me/shipments` — the card `app/me/page.tsx:26`. The footer — only legal links.
- `sitemap.ts:29-56`: static `/listings` and dynamic `/listings/{slug}`, `/local/{id}`; `robots.ts:9` allows `/listings`. For freezing they must be removed; `/local/*` — under flag 6.7.
- The pages `/vin-check` and links to `/cars` do not exist in the front end. The public `cars` — only the API `api/calculate/`, `api/list/` (`cars/urls.py:6-7`).
- `get_vin_provider()` always returns `StubVinProvider` (`integrations/providers.py:244-245`), called in `integrations/views.py:55`. This place must be closed in 3.2a.
- Consequence for 2.8 (extended): the links on the home page (`app/page.tsx`) lead to `/listings`; they must be replaced by the calculator / «Як працює пригон» [How import works].

## 8. Open questions for the owner (for step 2)

1. **Seeding (С-1).** What is mandatory in [WAVE-1] for the public section with staff-only submission: the full bundle 4.2 + 4.5a + 8.4 (+5 sessions) or a lighter option — staff enters ads through the Django admin panel, the phone is shown without a captcha with a strict limit, and 4.2/4.5/8.4 stay in [WAVE-2]? Recommendation: the lighter option, if showing the phone to a guest is not needed in the first weeks (contacts already go through the Telegram channel and the lead form). But then it is necessary to check that the phone is hidden in the public API behind a button (1.9) — this is already in [WAVE-1].
2. **`partner_status` and `status`.** Two fields (recommended) or merge them?
3. **The partner's name** before the contract is signed: what to show in the checkbox. Recommendation: the checkbox is not active while `partner_name` is empty in the settings; `launch_check` (7.7a) catches this.
4. **The Telegram group with the partner.** Pass the name and phone to it (requires the consent `partner_transfer`) or only `public_id`, the budget amount and the city, with the contacts on request? Recommendation: full data, with consent; this is stronger as proof. But the group is outside our control — a question for the lawyer.
5. **The limits of Brevo/Resend/Sentry/R2** in BP are taken «from memory» — check before choosing in LAUNCH_CHECKLIST.
6. **ARM (CAX11).** If Hetzner does not sell CX23, is a build run under `arm64` needed in [WAVE-1]? Recommendation: no, only a mark in LAUNCH_CHECKLIST «for ARM — a separate check».
