# 31. Audit leftovers (phase F, step 11)

Part 1 of step 11. It collects the notes of the task authors, the owners of the duplicate groups, the decision on withdrawing cookie consent, the check of the configuration against the checklist and the corrected line numbers. The sections on the "desirable" findings (06-S11 and further) are added by the next agent below, starting from section 6. The project code was not changed. The task files were edited only in the part of the references «Дубль» (Duplicate) (section 2) and the decision on 23-P7 (section 3).

Status "decision": "in ROADMAP" means that step 14 (Opus) makes the edit when rewriting `ROADMAP.md`; ROADMAP was not changed here.

Codes in the decision column: **T** — in the task (T X.Y); **S9** — stage 9 «After launch»; **N** — not doing, the reason in one phrase.

## 1. Notes for ROADMAP

Source: the section «Примечание для ROADMAP» (Note for ROADMAP) in `docs/tasks/*.md` (26 files, 29 entries; the entries in 2.10, 4.1 and 6.3 outside the heading are references to the same note).

| Task | Note | Decision (where and what to change) |
|---|---|---|
| 0.4 | The estimate of 2 sessions holds when split into "backend and CI / Playwright". The `firefox` project on top of 23_TESTS covers part of 13-Q18. If CI slows down, `firefox` only on `@smoke` or in the nightly run | The estimate does not change. Add 13-Q18 (part) to the column "Findings" of 0.4 in ROADMAP |
| 1.4 | If it does not fit into 2 sessions: 1.4a (`client.ts`, `auth-context`, logout, single-flight, 401 without redirect, `AUTH_TOKENS_IN_BODY=False`) and 1.4b (`useRequireAuth`, `?next=`, `serverGetAuthed`, texts of `/cookies`, 23-P4) | Estimate 2 sessions, specify the fallback split a/b in ROADMAP. The dependency on 1.3 is kept |
| 1.6 | On the border of 2 sessions: 1.6a (email confirmation) and 1.6b (CAPTCHA adapter, `/auth/config/`, `Captcha` component, 01-S11) | Estimate 2, fallback split a/b. CAPTCHA per Q2: the other anti-bot points (M1 of the benchmark) — Н-33, to be considered at step 13 |
| 1.8 | Add 1.7 to "Depends on" (the common service for revoking sessions). The display-name helper «Видалений користувач» (Deleted user) relies on 1.9; if 1.9 is not done, the helper is created in 1.8, and 1.9 extends it | In ROADMAP: dependency 1.8 ← 1.7. The order of 1.8 and 1.9 is free |
| 1.9 | Introduces the field `is_owner` and switches `LocalListingDetail.tsx:38` (part of 05-Q10/10-Q2 from 4.2); the rest of the owner logic remains in 4.2 (`LocalListingDetail.tsx:181-202`) | In ROADMAP: 4.2 depends on 1.9; 05-Q10 and 10-Q2 are assigned to 1.9 (owner of group G10). The "Duplicate" reference in 4.2 is added |
| 1.10 | If it does not fit: 1.10a (service, field, points 1–6, `upload_lot_photos`, tests 23-D19/D55/D63; closes 05-S1, 05-S2, 03-S5, 13-S8 and 04-S4 except privacy) and 1.10b (private storage of tracking photos, protected endpoint, nginx `internal`/`nosniff`, `sanitize_existing_images`; the rest of 04-S4, 12-S7, 23-P53). 3.3 depends only on 1.10a | In ROADMAP: estimate 2, fallback split a/b; 3.3 depends on 1.10a. 12-S7 and 23-P53 are assigned to 1.10b |
| 1.12 | The earlier addition "Author 0.5 did not find the cookie withdrawal" was wrong (the button exists) | Corrected in section 3. Add the field `legal_docs_version` to 1.12 in ROADMAP (N3.2 of the benchmark, 37_PARITY_M_N) |
| 2.5 | If it does not fit: 2.5a (steps 1–4, 6–8, 10: selection, periods, rate, EV, snapshot) and 2.5b (step 5: `CustomsCalcRule`, formulas per Q5) | Estimate 2, fallback split a/b |
| 2.6 | The upper bound of 2 sessions. Split: 2.6a (backend: steps 1–6, 12–13: `is_verified`, `/rates/` per Q11, 02-S1, 02-S2, settings) and 2.6b (front end: steps 7–11 and Playwright). 2.7 waits for the directory of delivery in Ukraine in `/rates/`; per Q11 anonymous users get only cities/zones without sums, the sum is in the calculation | Fallback split a/b. In the wording of 2.7 reflect that the sums of delivery in Ukraine come in the calculation, not in `/rates/` for an anonymous user. Dependency 2.7 ← 2.6 |
| 2.9 | Add 2.2 to "Depends on" (the Telegram notification to the manager 20-G1 uses the broker channel) or explicitly postpone the Telegram part. Scope 2 sessions; if 1.4 did not give a server helper with the cookie, +0.5 session | In ROADMAP: dependency 2.9 ← 2.2 (Telegram part) and ← 1.4 (cookie helper for SSR). Estimate 2, possibly +0.5 |
| 2.10 | Linking the client to a container from the request (20-G3) requires the request model from 2.1. Either add 2.1 to "Depends on" of 2.10, or close 20-G3 partly (notification when a watcher is added), and give the action "from the request" to 2.4 | I choose the first option: dependency 2.10 ← 2.1 (2.1 goes earlier by stage). If the order is broken, the action "from the request" moves to 2.4 |
| 2.11 | Add 1.12 to "Depends on" (flag in the admin). In 5.2 state that the photos for the channel are selected via `vehicles/photos.py::shareable_images` from 2.11. In "Findings" add the desirable 08-C8, 08-S10 | In ROADMAP: dependencies 2.11 ← 1.12, 5.2 ← 2.11; findings 08-C8 and 08-S10 in 2.11 (distribution of the desirable ones — section 6) |
| 3.2 | Estimate 3 sessions (new page `/vin-check` for 23-P25/P26). Split: 3.2a (backend: adapters, validation, cache, migrations, tests) and 3.2b (page `/vin-check`, `LocalListingForm`, Playwright). 03-Q5 (`autoretry_for`) conflicts with 3.4 in `integrations/tasks.py` | In ROADMAP: estimate 3 (was 2), split a/b. 3.2 and 3.4 are executed sequentially, not in parallel |
| 3.4 | Four providers in different applications: 3 sessions instead of 2. Split: 3.4a (NBU + SMTP, `OutboxMessage`, `ExchangeRate.source`) and 3.4b (LiqPay + Telegram, `payments/providers.py`, `telegram_bot/provider.py`). 4.1 depends on 3.4b, 5.4 — on 3.4b | In ROADMAP: estimate 3 (was 2), split a/b; dependencies 4.1 ← 3.4b, 5.4 ← 3.4b |
| 4.1 | Prices for `listing_unlock`/`listing_vip` (06-C1) do not exist; a question to the owner is needed, until the answer the endpoint is off; with "yes" — a separate task of stage 4 (1 session) | The question is already filed as Q13 in `docs/QUESTIONS.md` (flag `PAYMENTS_LEGACY_CHECKOUT_ENABLED=false`). A new question is not needed. In ROADMAP: a conditional task "price of listing_unlock/VIP", 1 session, only if the answer to Q13 is "yes" |
| 4.3 | The upper bound (2–3 sessions). Split: 4.3a (backend: statuses, renewal, soft deletion, promotion by status) and 4.3b (front end: SSR with the cookie, page «Продано» (sold), cabinet buttons, Playwright) | Estimate 2, fallback split a/b |
| 4.7 | The upper bound of 2 sessions. If 06-C5 (model `NotificationTemplate`) does not fit, it is moved to a separate task of stage 4 or 6 (1 session) | Fallback option: a separate task "Notification templates", 1 session. Decide when executing 4.7 |
| 5.2 | Estimate 2 holds if `ChannelPost` is common for `Listing` and `LocalListing` at once (5.3 only connects C2C). If 07-Q4 does not fit, move the update/deletion of posts to 5.2b | Fallback split 5.2/5.2b. In ROADMAP: 5.3 depends on 5.2 (common model) |
| 5.4 | In ROADMAP the estimate is 1, but with the desirable findings (07-S6, 07-S7, 07-Q11–Q13, 08-C4) and Playwright 23-P41 it is really 2. Split: 5.4a (texts in the admin, command menu, `set_webhook`/`unset_webhook`) and 5.4b (POST linking, `/unlink`, status `/me/telegram`, Playwright) | In ROADMAP: estimate 2 (was 1), split a/b |
| 6.2 | If 10 cabinet pages and C2C do not fit: 6.2a (components, `lib/errors.ts`, `/me/*`) and 6.2b (C2C states, `ConfirmDialog`) | Fallback split a/b. 6.5 depends on 6.2 (see below) |
| 6.3 | JSON-LD (11-Q7, 09-Q14, 10-Q11), default OG image (11-Q8) remain outside the task. A separate task for 1 session after 1.12 (details for `Organization`) and 2.11 (decision on photos Q8) | Not in 6.3. Decision: stage 8 "Parity" (SEO E4/F5/O1 of the benchmark) or stage 9; the final decision is made by step 13 (phase H). Dependencies of the new task: 1.12, 2.11, 6.3 |
| 6.4 | Add 2.6 to "Depends on" (G21, demo mark by data). If the translation of the backend (~49 places) does not fit: 6.4a (contacts, configuration, `lib/config.ts`, `/rules`, `/refund`; 2 sessions) and 6.4b (single Ukrainian language, `LANGUAGE_CODE`; 1 session) | In ROADMAP: dependency 6.4 ← 2.6. Estimate 2–3, split a/b. The "Duplicate" reference (G21) in 6.4 is added |
| 6.5 | Estimate 1 is real only if 6.2 gave `ConfirmDialog`/`Spinner`; otherwise 2 sessions or 6.5a (accessibility: Modal, label, axe) and 6.5b (speed: 08-Q19, 10-Q12, 08-Q13, 08-Q14). Add 6.2 to "Depends on" | In ROADMAP: dependency 6.5 ← 6.2; estimate 1–2, split a/b |
| 7.2 | In ROADMAP 1 session; with S3 via `STORAGES`, the personal-data filter and tests via subprocess it is really 1–2. The logs (12-S8, 01-S14, 03-S4, 07-S9) can be split into 7.2b without changing dependencies | Estimate 1–2, fallback 7.2b (logs) |
| 7.5 | 2 sessions are realistic with a minimal `scripts/server-setup.sh`. CI hygiene (12-S11: dependabot, pip-audit, npm audit) if there is not enough time, move to a separate task without dependencies | Fallback separate task "CI hygiene", without dependencies |
| 7.6 | In ROADMAP 1 session; with the front end (08-Q17, `client-errors`, `instrumentation.ts`) it is really 1–2. The front-end part can be split into 7.6b (depends on 7.6) | Estimate 1–2, fallback 7.6b |
| 7.7 | 2 sessions: templates, completeness test, `launch_check`, checklist; the final run. Bugs found are filed as new tasks | Estimate does not change |

Summary of the estimates that change: 3.2 (2 → 3), 3.4 (2 → 3), 5.4 (1 → 2), 6.4 (2 → 2–3), +0.5 to 2.9 possible. New dependencies: 1.8 ← 1.7; 2.9 ← 2.2, 1.4; 2.10 ← 2.1; 2.11 ← 1.12; 5.2 ← 2.11; 6.4 ← 2.6; 6.5 ← 6.2; 4.1 ← 3.4b; 5.4 ← 3.4b; 3.3 ← 1.10a; 4.2 ← 1.9. All of them are entered into ROADMAP at step 14.

## 2. Duplicate groups

Rule: each group from `24_TRACEABILITY.md` has one owner task. The other tasks only refer to it. Where a group is split by layers (server and client part), the owner is the task with the mechanism; the second one does only its own layer and does not rewrite the mechanism. In the files of the non-owner tasks a line «Дубль (группа Gn): …» (Duplicate (group Gn): …) is added under the heading (except for the cases where the reference was already in the text: marked "есть" (present)).

| Group | Essence | Findings | Owner | Others (reference only) | Reference in the file |
|---|---|---|---|---|---|
| G1 | JWT in localStorage → httpOnly cookie, CSRF | 01-S1, 08-S1, 08-S3, 09-S1, 10-S2, 11-S5 | 1.3 | 1.4 (client part) | added to 1.4 |
| G2 | No request to the broker after the calculation | 02-Q1, 07-Q2, 09-Q1 | 2.1 | 2.2 (notification), 2.3 (form and client cabinet) | added to 2.2, 2.3 |
| G3 | No broker role | 01-S7, 02-S6, 06-S9, 08-Q8 (06-C8) | 1.2 | 2.4 (cabinet), 4.7 (06-S9 in dialogues) | added to 2.4; in 4.7 there is a reference to 06-S9 |
| G4 | Account deletion and export | 01-S6, 08-S6, 11-S2 (06-S11) | 1.8 | — (the whole group in one task) | not needed |
| G5 | Password reset, session revocation | 01-S3, 08-S5 | 1.7 | — | not needed |
| G6 | Email confirmation and CAPTCHA | 01-S4, 01-S5, 08-S4 | 1.6 | — (other CAPTCHA points — Н-33, step 13) | not needed |
| G7 | Photo upload: type, size, EXIF, names | 03-S5, 04-S4, 05-S1, 05-S2, 13-S8 (12-S7) | 1.10 | 3.3 only uses the service (depends on 1.10a) | 3.3 has a dependency on 1.10 |
| G8 | Email of counterparties, listing-buyers | 06-S5, 10-S3, 13-S1 (08-S11) | 1.9 | — | not needed |
| G9 | `owner_name` reveals the email | 05-S3, 10-S1 | 1.9 | — | not needed |
| G10 | The owner of C2C is determined by name | 05-Q10, 10-Q2 (10-S4) | 1.9 (field `is_owner`, `LocalListingDetail.tsx:38`) | 4.2 (the rest of the owner logic) | added to 4.2 |
| G11 | Any logged-in user creates a Listing, publication without moderation | 04-S1, 07-S1 (13-S12, 02-S5) | 2.8 (closing `listings/create/`) | 5.2 (conditions of publication to the channel), 3.3 (07-S1 as to the source) | added to 5.2 |
| G12 | VIN of all cars in the public `/api/v1/vehicles/` | 04-S2, 13-S5 | 2.8 | — | not needed |
| G13 | EV excise always 0 (no battery capacity) | 02-Q3, 09-Q4 | 2.5 (calculation and field `battery_capacity_kwh`) | the calculator form uses the field (the front-end part is included in 2.5) | not needed |
| G14 | Checkout: sum from the client (#24) | 06-S2, 13-S6 (06-C1) | 4.1 | — (Q13 about listing_unlock/VIP) | not needed |
| G15 | C2C is not published to the Telegram channel | 05-Q11, 07-Q3 | 5.3 | 5.2 (common model `ChannelPost`) | added to 5.2 |
| G16 | No CSP and security headers | 01-S9, 12-S3 (08-S9) | 7.1 | — | not needed |
| G17 | Non-numeric price filter → 500 | 04-Q1, 05-Q4 | 2.8 (approach: validation of query parameters by the serializer) | 4.4 (the same approach for `LocalListingFilter`) | added to 4.4; 4.4 already had a phrase about 2.8 |
| G18 | Front end reads `err.detail` instead of `err.data` | 09-Q8, 10-Q6 | 2.9 (creates the common helper for parsing errors) | 4.2 (`ReportButton` uses it), 6.2 (`lib/errors.ts` is built on top of the helper, does not replace it) | added to 4.2, 6.2, 2.9; in 2.3 there is a reference |
| G19 | Any 401 takes a guest to `/login` | 08-Q2, 09-Q7 | 1.4 (front end) | 1.3 (server part only: invalid cookie → anonymous, already described explicitly in 1.3), 2.3 (requires the result) | present in 1.3 and 2.3 |
| G20 | API errors are passed off as an empty state | 08-Q6, 09-Q10, 10-Q7 | 6.2 (components and pages `/me/*`, C2C) | 2.9 (only `/b2b`, does not use the common component if 6.2 is not yet there) | added to 6.2 and 2.9; 6.2 already excluded 09-Q10 |
| G21 | Demo flag — build variable | 09-C3, 12-C2 (02-C2, 02-C3, 08-C2, 11-C11) | 2.6 | 6.4 (texts), 7.3 (Docker pass-through, only if 2.6 did not close it), 7.7 (final check) | added to 6.4, 7.3, 7.7 |
| G22 | Self-chosen `role` as a sign of rights | 01-Q3, 09-S2 (04-S6, 05-Q22) | 1.2 | 2.9 (if 1.2 is not done, the `/b2b` fix is forced here) | added to 2.9 |

Notes:
- Group G13: in ROADMAP the number of reference tasks does not change, the owner is 2.5; the front-end part (the battery field in the form) belongs to 2.5, not to a separate task.
- Group G19: the owner is 1.4 per the register. The server handler for an invalid cookie in 1.3 remains: it is a mechanism, not a repetition of the edit of `client.ts`.
- "Duplicate" references are added to the files: 1.4, 2.2, 2.3, 2.4, 2.9, 4.2, 4.4, 5.2, 6.2, 6.4, 7.3, 7.7.

## 3. Cookie consent (23-P7)

**Question:** is withdrawing cookie consent in the interface a separate task of stage 6 or a merge with N4 of the benchmark?

**Facts (checked):**
- The button «Відкликати згоду» (Withdraw consent) already exists on `/cookies`: `frontend/components/ui/CookieSettings.tsx:54-58` (in audit 11 it is given as `:107-114`), `clearConsent()` in `frontend/lib/consent.ts:53-58` brings the banner back. Audit 11 ("withdrawal of consent — done") and `37_PARITY_M_N.md` (N4.4, finding 5) confirm this.
- The addition to 1.12 ("there is no withdrawal in the interface") and the condition `fixme` in 0.5 were wrong.
- Missing: the link «Налаштування cookie» (Cookie settings) in the footer on all pages, the version and date of consent (11-S7, N4.3), test 23-P7.

**Decision:** a separate task of stage 6 is not needed. Merge with N4 of the benchmark: the link in the footer and the version/date of consent (`{level, version, ts}`) — into the new task Н-32 (consents: version, date, method; created at step 13). The minimal `legal_docs_version` is a field in 1.12. Test 23-P7 — in 0.5 as an ordinary test (not `fixme`).

**What was corrected:**
- `docs/tasks/1.12-site-settings-legal.md` (section "Addition after the check of tasks"): the wrong addition is replaced by a clarification with references.
- `docs/tasks/0.5-e2e-baseline.md` (23-P7 and the list of `fixme`): the withdrawal of consent is checked as an existing function.

## 4. Check of 22_CONFIG ↔ LAUNCH_CHECKLIST

Checked by the sections of 22_CONFIG: («а») variables `.env`, («б») models of the admin, («в») external accounts, («г») hard-coding (future variables), («д») owner's decisions.

**Matches without edits:** all Django, database, Redis, nginx, front-end, S3, SMTP, LiqPay, Telegram, external API variables; the block of fine tuning `THROTTLE_*`, `LOCAL_LISTING_*`, `SELLER_BADGE_THRESHOLD`, `ANTISPAM_MODE`, `AUCTION_DEFAULT_MEMBER_TYPE`; all 13 models of the admin (section 4.1 of the checklist); all 15 external accounts and GitHub secrets; decisions («д») 1–11 (item 4 "the tariff grid is a secret" — this is Q11 in QUESTIONS, the checklist refers to the questions).

**Discrepancies and what was done:**

| № | Discrepancy | Decision |
|---|---|---|
| 1 | The LiqPay callback address in the checklist and in 22_CONFIG: `/api/v1/payments/callback/`. The actual route: `payments/urls.py:7` + `core/urls.py:22` → `/api/v1/payments/liqpay/callback/` (the same in task 4.1) | Corrected in `LAUNCH_CHECKLIST.md` (section 2, LiqPay) and in `22_CONFIG.md` (section «в») |
| 2 | The checklist has no `PORT`, `INTERNAL_API_URL` (in 22_CONFIG — service ones) | Added to section 3.3 with the note "do not change" |
| 3 | The checklist has no `GUNICORN_TIMEOUT` (22_CONFIG, line г-70, 12-C10) | Added to section 3.3 as "may appear after 7.5" |
| 4 | The checklist has no `E2E_BASE_URL`, `CI`, `NODE_ENV` (warning 13-S10: do not specify the production domain) | Added to section 3.11 |
| 5 | No `LOCAL_LISTING_EXPIRY_WARN_DAYS` (22_CONFIG, line г-40, 05-C4) | Added to section 3.10 |
| 6 | No list of hosts `remotePatterns` (22_CONFIG, line г-55, 08-C8) | Added to section 3.10 ("may appear after 2.11") |
| 7 | The checklist has no `PAYMENTS_ENABLED`, `LIQPAY_MODE`, `SITEMAP_MAX_URLS`; they appear from the tasks (4.1, 3.4, 6.3), 22_CONFIG does not have them | Added to section 3.10 with a note; the exact list of variables will be specified by 7.7 and step 14 |
| 8 | Checklist → 22_CONFIG: all the content of the checklist (including `PASSWORD_RESET_TIMEOUT`, `DATA_RETENTION_YEARS`, `REDIS_PASSWORD`, `LIQPAY_SERVER_URL`, `VIN_REPORT_CACHE_DAYS`, `CELERY_EAGER`, `DOMAIN`) is present in 22_CONFIG (sections «а» and «г») | No discrepancies |

Remains for step 14 (phase H, item 5): the full regrouping of the checklist and the variables that the new tasks (Н-32, Н-33 and others) will introduce.

## 5. Corrected line numbers

Checked against the current code. Corrections are made in `docs/audit/*.md`.

| Code file | What was in the audit | Actually | Where corrected |
|---|---|---|---|
| `frontend/app/rules/page.tsx` | `:200` (details `[вписати…]`) | `:110` | `11_fe_legal_seo.md` (11-C1, 11-S1 and tables), `21_SECURITY.md:88`, `22_CONFIG.md` (line г-52) |
| `frontend/app/rules/page.tsx` | `:229` (`{LOCAL_LISTING_MAX_ACTIVE}`) | `:33` | `11_fe_legal_seo.md` (11-C6, table), `22_CONFIG.md` (г-57) |
| `frontend/app/rules/page.tsx` | `:185` («30 днів» (30 days)) | `:95` | `11_fe_legal_seo.md` (11-C7, table), `22_CONFIG.md` (г-57) |
| `frontend/app/rules/page.tsx` | `:207-210` (label «Шаблон» (Template)) | `:11-14` | `11_fe_legal_seo.md` (§2, 11-C5), `22_CONFIG.md` (г-62) |
| `frontend/app/rules/page.tsx` | `:263` (link to `/refund`) | `:67` | `11_fe_legal_seo.md` (cross-references) |
| `frontend/app/terms/page.tsx` | `:86` (`[дата — заповнити]`) | `:85` | `11_fe_legal_seo.md` (table of documents, 11-C4), `22_CONFIG.md` (г-61) |
| `frontend/app/terms/page.tsx` | `:10-12` (label) | `:11` | `11_fe_legal_seo.md` (§2, 11-C5), `22_CONFIG.md` (г-62) |
| `pricing/views.py` | `:340-341` (`rates_validity_date`, `exchange_rate_date`) | `:342-343` | `09_fe_import.md:48` |
| `pricing/views.py` | `:342-346` / `:342-348` (text of `warning`) | `:344-348` | `09_fe_import.md` (09-C6), `22_CONFIG.md` (г-15) |
| `Dockerfile.frontend` | `15-19`, `18-19`, `26` | matches (ARG/ENV on 15-16 and 18-19, `NODE_ENV` on 26) | No fix needed. Deviations are only in the tasks: `6.4-texts-language.md:20` (`:17-18`, correct `:18-19`) and `2.6-calculator-config-ux.md:9` (`:14-20`, the allowed range with a comment). Will be fixed by step 12 (phase G) |
| `frontend/app/robots.ts`, `sitemap.ts`, `HeartButton.tsx` | `robots.ts:10-11`, `sitemap.ts:27`, `components/local/HeartButton.tsx` | `robots.ts:11-12`, `sitemap.ts:36`, `components/favorites/HeartButton.tsx` (per the entries of the authors of 6.3 and 6.2; not re-checked at this step) | Tasks 6.3 and 6.2 already have the correct values. In `11_fe_legal_seo.md` and `10_*` nothing was edited: the findings 11-Q4, 11-Q5, 10-Q7 are affected |

For `terms/page.tsx:78-81` (email) and `terms:80` the numbers are correct. The remaining references to `privacy:77/85/101`, `refund:116/140`, `cookies:159` match the code.

Side findings: in `cookies:11-13` and `privacy:11-13` the label «Шаблон» was checked by the text (`cookies:13`, `privacy:12`, `refund:12`).

## 6. Desirable findings and C-findings without a level

Part 2 of step 11. Source: reports `01_*.md` … `13_*.md`, lines with the level «desirable» (173) and C-findings without a level (109; seven C with the level «important» — 01-C1, 03-C1, 09-C1…C3, 12-C1, 12-C2 — are already in the register `24_TRACEABILITY.md` and are not included here). The project code was not changed.

Decisions:
- **T X.Y** — into the task. "already" — the finding is mentioned in the task file; "addition" — a short line is added to the task file at this step (section "From the audit leftovers", before "Steps").
- **S9** — stage 9 «After launch» (step 13 will add a short line to the description of the stage).
- **N** — not doing, the reason in one phrase.

Links to the benchmark: Н-1 catalogue of makes, Н-11 filters, Н-12 SEO and JSON-LD, Н-14 search, indexes, counter cache (E5, E9), Н-32 consents (version, date, method; N3/N4), Н-35 texts of documents in the admin.

### 6.1 Total

| Category | Desirable (173) | C without level (109) | Total (282) |
|---|---|---|---|
| Into task X.Y | 156 | 99 | 255 |
| Stage 9 | 12 | 2 | 14 |
| Not doing | 5 | 8 | 13 |

Of the 255 "into a task": an "addition" was entered for 39 findings (list in 6.5), the others were already in the task files.

### 6.2 Mandatory leftovers (review by the assignment)

| ID | Essence | Decision | Where |
|---|---|---|---|
| 06-S11 | Deleting a user cascades to delete deals, messages, reviews of the other side | T | 1.8 (already): `SET_NULL`/anonymisation and data export |
| 06-S12 | `SellerRatingView` is open to anonymous users for any `user_id` (enumeration of users, only counters leak) | T | 1.9 (addition): rating only for sellers with public ads, otherwise 404 |
| 06-Q10 | Duplicate `get_subject_title`/`get_subject_url` in two serializers | S9 | Refactoring without changing behaviour |
| 06-Q11 | `mark_as_read` in GET; staff who opened an import dialogue marks it as read | T | 4.7 (addition): a separate POST «прочитано» (read), for staff without marking |
| 06-Q15 | A mix of Russian and Ukrainian in `verbose_name` of payments | T | 6.4 (addition): single Ukrainian |
| 06-Q16 | Import inside the function `ReviewSerializer` | N | Style, does not change behaviour |
| 06-C1 | No price for `listing_unlock`/`listing_vip` | T | 4.1 (already): the endpoint is switched off by a flag until the answer to Q13; prices only with "yes" (a separate task, 1 session, see section 1) |
| 06-C8 | The recipient of import dialogues is "the first `is_staff` by pk" | T | 4.7 (addition): the recipient is the user with role `broker` from 1.2; dependency 4.7 ← 1.2 |
| 06-C10 | `LIQPAY_*`, `THROTTLE_MESSAGES_RATE`, `ANTISPAM_MODE`, `SELLER_BADGE_THRESHOLD` are not described in the checklist and `.env.example` | T | The checklist already contains them (section 4 of this file); `.env.example` is supplemented by 7.7 (addition) |
| 05-S8 | VIN prefill is open to anonymous users without throttle, the VIN is not checked for symbols | T | 3.2 (addition): VIN validation and throttle `expensive` in the common `/vin-check` and prefill |
| 05-S10 | A report accepts any id (hidden ads, admins): enumeration by 400/201 | T | 4.5 (addition): queryset only `active` and not staff |
| 05-Q12 | `icontains` does not use indexes, no composite `(status, created_at)` | S9 | Н-14 (E5 search, E9.1 indexes); on a small database `icontains` is enough |
| 05-Q17 | `ReportSerializer` is not used; the author does not see the status of their reports | T | 4.5 (addition): delete the dead code; "my reports" — S9 |
| 05-Q19 | The sitemap takes only the first page of C2C | T | 6.3 (addition): all pages taking `SITEMAP_MAX_URLS` into account |
| 05-Q20 | Anti-spam `tg` without a word boundary; `contact_phone` without format validation | T | 4.5 (addition): word boundary and phone format |
| 05-Q22 | The user sets `seller_type=dealer` themselves | T | 1.2 (addition): `dealer` only with `is_verified_dealer`, otherwise 400 |
| 05-C1 | Placeholder prices of promotion tariffs (49/29/99/299) are issued as real | T | 4.1 (addition): flag `is_demo` in `/tariffs/`, the prices are set by the owner in the admin |
| 05-C2 | `PromotionTariff` has no `valid_from`/`valid_to` (CLAUDE.md, principle 3) | T | 4.1 (addition): period fields and selection of the active tariff by date |
| 10-Q15 | Dead `localApi.list`, `localApi.myListings`, `dealsApi.sellerRating`; `PhotoUploadBlock` promises drag-and-drop without a handler | T | 4.2 (addition): remove the note about drag-and-drop or implement it; cleaning of dead methods — S9 |
| 10-Q16 | `seller_avg_rating && …` with 0 displays "0"; an extra `useEffect` in edit | T | 4.2 (addition) |
| 10-S4 | "I am the owner" by name match | T | 1.9 (already): field `is_owner`, `LocalListingDetail.tsx:38` (group G10) |
| 11-S7 | Cookie consent without version and date | T | 1.12 (already): `legal_docs_version`; the client part `{level, version, ts}` and the link «Налаштування cookie» in the footer — Н-32 (section 3) |
| 08-S11 | Display of counterparties' email in `/me/deals` and in the modal «продано» (sold) | T | 1.9 (already), group G8 |
| 13-S12 | `POST /listings/create/` is allowed to any logged-in user, no test | T | 2.8 (addition): test «buyer → 403», closing of the endpoint in 2.8 (group G11) |
| 02-S5 | `Listing.calculation` accepts someone else's calculation pk | T | 2.8 (addition): validation `calculation.user == request.user` (if the endpoint is not closed entirely) |
| 04-S6 | The B2B front end decides access by `role === 'admin'` instead of `is_staff` | T | 1.2 and 2.9 (already), group G22 |
| 12-Q3 | The root `Dockerfile` is dead and broken | T | 7.3 (already): delete or rewrite |
| 12-S7 | `/media/` without `nosniff`, `tracking_photos/` is public | T | 1.10b (already) and 7.1 (already): private photos via `X-Accel-Redirect` after checking rights, `nosniff` |
| 23-P53 | Scenario «Private media»: public ad photos open, `/media/tracking_photos/…` is unavailable to someone else | T | 1.10b (already): Playwright test together with the protected endpoint |

### 6.3 Desirable findings by reports

Format: ID | essence | decision | where.

**01 Accounts and core**

| ID | Essence | Decision | Where |
|---|---|---|---|
| 01-S11 | Registration reveals whether an email exists | T | 1.6 (already) |
| 01-S12 | Ban does not revoke refresh tokens | T | 1.7 (already) |
| 01-S13 | Logout blacklists someone else's refresh, the exception text goes to the client | T | 1.3 (already) |
| 01-S14 | No `LOGGING` and no personal-data filter | T | 7.2 (already), DSN — 7.6 |
| 01-S15 | Swagger/Redoc are open to everyone in production | T | 7.2 (addition): flag `API_DOCS_PUBLIC`, by default only for admins |
| 01-S16 | Admin on `/admin/` without an attempt limit | T | 1.5 (already) |
| 01-S17 | `phone`/`contact_phone` without format validation | T | 1.8 (already) |
| 01-S18 | HSTS preload is on without the owner's decision | T | 7.1 (already) |
| 01-Q4 | Ban logic is duplicated, unban includes everyone | T | 1.7 (addition): one service of ban/unban |
| 01-Q5 | N+1 in the admin | S9 | Optimisation `list_select_related`, does not interfere at small volumes |
| 01-Q6 | `created_at` duplicates `date_joined` | N | A migration for cosmetics |
| 01-Q7 | `last_login` is not updated | T | 1.3 (addition): `UPDATE_LAST_LOGIN` in the JWT settings |
| 01-Q8 | The sign of a test run is computed twice | N | Tests run through `manage.py test`, the behaviour is correct |
| 01-Q9 | Inaccurate comment about `ALLOWED_HOSTS` | T | 7.2 (addition): check of an empty value when `DEBUG=False` |
| 01-Q10 | Approval of a dealer without `transaction.atomic` | T | 1.2 (already) |
| 01-Q11 | `DealerApplication.documents` — an arbitrary URL | T | 2.9 (addition): restrict the scheme and domain |

**02 Calculator**

| ID | Essence | Decision | Where |
|---|---|---|---|
| 02-S3 | `/rates/` anonymously gives out the whole tariff grid | T | 2.6 (already), per Q11 |
| 02-S4 | In the admin, `Calculation` sums are editable | T | 2.5 (already) |
| 02-S5 | `Listing.calculation` accepts someone else's pk | T | 2.8 (addition) |
| 02-Q8 | Dead `ActiveRatesSerializer` | T | 2.6 (already) |
| 02-Q9 | `inputs_dict`: `'None'` as a string | T | 2.5 (already) |
| 02-Q10 | The actual rate date is not written into the snapshot | T | 2.5 (already) |
| 02-Q11 | `ExchangeRate` grows, is cached entirely | S9 | With 3 rows per day there is no problem, an archive/index is needed later |
| 02-Q12 | `update()`/`bulk_create` do not reset the cache | S9 | The owner's edits go through the admin, where signals work |
| 02-Q13 | NBU: empty response, no warning about the age of the rate | T | 3.4 (already) |
| 02-Q14 | `calculation_date` is not limited | T | 2.5 (addition): the admissible date range is a setting |
| 02-Q15 | `float` in the model's `__str__` | T | 2.5 (addition): replace with `Decimal` (principle 2 of CLAUDE.md) |

**03 Integrations**

| ID | Essence | Decision | Where |
|---|---|---|---|
| 03-S4 | `telegram_id` and pk in the log | T | 7.2 (already), 3.4 (already) |
| 03-S6 | `VinDecodeView` gives out the exception text | T | 1.1 (already) |
| 03-S7 | Fake VIN report when there is no provider | T | 3.2 (already) |
| 03-Q7 | Dead code (`import_lot_task`, stub) | T | 3.3 (already) |
| 03-Q8 | Race in `VinDecodeView` (`create` against `get_or_create`) | T | 3.2 (already) |
| 03-Q9 | The empty NHTSA response is cached | T | 3.2 (already) |
| 03-Q10 | `RegistryReport` without indexes and uniqueness | T | 3.2 (already) |
| 03-Q11 | `import_lot` without `transaction.atomic` | T | 3.3 (already) |
| 03-Q12 | Providers log nothing | T | 3.1 (already) |
| 03-Q13 | Price = `final_bid`, at 0 the price is 0 | T | 3.3 (already) |
| 03-Q14 | `send_notification` duplicates `telegram_bot` | T | 3.4 (already) |
| 03-Q15 | `LotImportView` without throttle | T | 3.3 (already) |

**04 Import and catalogue**

| ID | Essence | Decision | Where |
|---|---|---|---|
| 04-S5 | `seller` and `calculation` in the public serializer | T | 2.8 (already) |
| 04-S6 | B2B by `role === 'admin'` | T | 1.2, 2.9 (already) |
| 04-S7 | Revocation of dealer verification only manually | T | 2.9 (already) |
| 04-Q4 | `MyShipmentsView` duplicates `ShipmentListView` | T | 2.10 (already) |
| 04-Q5 | N+1 in the admin of shipments | T | 2.10 (already) |
| 04-Q6 | The request `status` is edited in the form | T | 2.9 (already) |
| 04-Q7 | No index `-created_at` on Listing and `Shipment.status` | S9 | Together with the indexes of 05-Q12 (Н-14, E9.1) |
| 04-Q8 | Filters are not validated against choices | T | 2.8 (already) |
| 04-Q9 | `/me/shipments` without event history | T | 2.10 (already) |
| 04-Q10 | Mixed languages in comments | N | Comments are not visible to the user |
| 04-Q11 | Legacy `cars` | N | Left as decided by the owner |

**05 C2C ads**

| ID | Essence | Decision | Where |
|---|---|---|---|
| 05-S8 | VIN prefill without throttle and symbol check | T | 3.2 (addition) |
| 05-S9 | Photos change without re-moderation | T | 4.3 (already) |
| 05-S10 | A report accepts any id | T | 4.5 (addition) |
| 05-Q12 | Indexes and `icontains` | S9 | Н-14 (E5, E9.1) |
| 05-Q13 | The catalogue does not check `expires_at` | T | 4.3 (already) |
| 05-Q14 | Status change in the admin bypasses the service | T | 4.3 (already) |
| 05-Q15 | Notification errors are swallowed | T | 4.5 (already), 4.4 (already) |
| 05-Q16 | Race on a double report | T | 4.5 (already) |
| 05-Q17 | `ReportSerializer` is not used | T | 4.5 (addition); "my reports" — S9 |
| 05-Q18 | `ban_reported_user` without confirmation | T | 4.5 (already) |
| 05-Q19 | Sitemap has only the first page | T | 6.3 (addition) |
| 05-Q20 | Anti-spam `tg`, phone without format | T | 4.5 (addition) |
| 05-Q21 | `description` in the list, favourites without pagination | T | 4.4 (already) |
| 05-Q22 | `seller_type=dealer` without a check | T | 1.2 (addition) |

**06 Deals, correspondence, payments**

| ID | Essence | Decision | Where |
|---|---|---|---|
| 06-S10 | The LiqPay signature is compared via `!=` | T | 4.1 (already) |
| 06-S11 | Cascade deletion of other people's deals | T | 1.8 (already) |
| 06-S12 | `SellerRatingView` for any `user_id` | T | 1.9 (addition) |
| 06-S13 | The callback reveals `order_id` and the error text | T | 4.1 (already) |
| 06-Q7 | `.delay()` inside `atomic` | T | 4.7 (already) |
| 06-Q8 | Non-numeric `listing_id` → 500 | T | 4.6 (already), 4.7 (already) |
| 06-Q9 | Race when creating `Conversation` | T | 4.7 (already) |
| 06-Q10 | Duplicate `get_subject_title`/`get_subject_url` | S9 | Refactoring |
| 06-Q11 | `mark_as_read` in GET | T | 4.7 (addition) |
| 06-Q12 | Repeated cancellation of a deal | T | 4.6 (already) |
| 06-Q13 | No index `(user, is_read)`, no pagination of messages | T | 4.7 (already) |
| 06-Q14 | Payment business logic outside the service layer | T | 4.1 (already) |
| 06-Q15 | Mixed languages in `verbose_name` | T | 6.4 (addition) |
| 06-Q16 | Import inside a function | N | Style |

**07 Telegram bot**

| ID | Essence | Decision | Where |
|---|---|---|---|
| 07-S4 | Linking token without lock and transaction | T | 5.1 (already) |
| 07-S5 | A foreign deep-link links Telegram to an account | T | 5.4 (already) |
| 07-S6 | Old tokens are not invalidated, GET creates a record | T | 5.4 (already) |
| 07-S7 | The admin shows tokens in full and allows editing them | T | 5.4 (already) |
| 07-S8 | The webhook secret is compared via `!=` | T | 5.1 (already) |
| 07-S9 | `telegram_id` in logs | T | 7.2, 3.4 (already) |
| 07-Q7 | `Retry` is swallowed by an outer `except` | T | 5.2 (already) |
| 07-Q8 | N+1, loaded photos do not reach the channel | T | 5.2 (already), 2.11 (already) |
| 07-Q9 | `delete_webhook(drop_pending_updates=True)` loses updates | T | 5.1 (already) |
| 07-Q10 | `send_photo` is swallowed without a log | T | 5.2 (already) |
| 07-Q11 | Extra SQL in the middleware | T | 5.4 (already) |
| 07-Q12 | `set_webhook --delete` duplicates `unset_webhook` | T | 5.4 (already) |
| 07-Q13 | No handling of `TelegramForbiddenError` | T | 5.4 (already), 2.10 (already) |
| 07-Q14 | A mass import floods the channel | T | 5.2 (already) |

**08 Front end: account and shell**

| ID | Essence | Decision | Where |
|---|---|---|---|
| 08-S7 | Private pages are only checked on the client | T | 1.4 (already), 0.5 (already) |
| 08-S8 | Any login error = «Невірний email або пароль» (wrong email or password) | T | 1.5 (already) |
| 08-S9 | No Next security headers | T | 7.1 (already) |
| 08-S10 | `remotePatterns` with `*.cloudfront.net`, `*.amazonaws.com` | T | 2.11 (already) |
| 08-S11 | Counterparties' email in the cabinet | T | 1.9 (already) |
| 08-S12 | `router.push(item.link)` without a check of the relative path | T | 1.4 (addition): a common check of the relative path together with `?next=` |
| 08-Q3 | Two implementations of refresh | T | 1.4 (already) |
| 08-Q10 | `/login?registered=1` is not handled | T | 1.6 (already) |
| 08-Q11 | Accessibility: `label`, `role="dialog"`, `aria-label` | T | 6.5 (already) |
| 08-Q12 | Mixed languages in the UI | T | 6.4 (already) |
| 08-Q13 | `DealCard` inside render, duplicate `timeAgo` | T | 6.5 (already) |
| 08-Q14 | The home page duplicates the server fetch | T | 6.5 (already) |
| 08-Q15 | No pagination in the cabinet | S9 | Small volumes at launch |
| 08-Q16 | `statusText`, extra `Content-Type` on GET | T | 1.4 (already), 6.2 (already) |
| 08-Q17 | `error.tsx` without monitoring | T | 7.6 (already) |
| 08-Q18 | Deletion without confirmation | T | 6.2 (already) |
| 08-Q19 | Polling of counters in background tabs | T | 6.5 (already) |
| 08-Q20 | Empty screen while the profile loads | T | 6.2 (already) |

**09 Front end: import, calculator**

| ID | Essence | Decision | Where |
|---|---|---|---|
| 09-S4 | `seller` and `calculation` in the RSC payload | T | 2.8 (already) |
| 09-S5 | Raw `JSON.stringify(err.data)` in the UI | T | 2.6 (already) |
| 09-Q9 | The dealer application does not check the current application | T | 2.9 (already) |
| 09-Q11 | Russian in the calculator and filters | T | 6.4 (already), 2.6 (already) |
| 09-Q12 | `label` without `htmlFor`; no sorting, make, year | T | `label` — 6.5 (already); sorting and make — Н-11 |
| 09-Q13 | Pagination without a NaN check | T | 4.4 (addition): the same approach for `ListingsGrid` |
| 09-Q14 | Canonical and slug, no JSON-LD | T | 6.3 (already); JSON-LD — Н-12 |
| 09-Q15 | Mobile layout of the calculator | T | 6.1 (already) |
| 09-Q16 | Status dictionaries duplicated in 4 places | T | 4.4 (addition): common `lib/labels.ts` (together with 10-C5) |
| 09-Q17 | Dead code `listingsApi` | S9 | Cleanup, does not change behaviour |
| 09-Q18 | Container tracking without `catch` | T | 2.10 (already), 6.2 (already) |

**10 Front end: C2C and correspondence**

| ID | Essence | Decision | Where |
|---|---|---|---|
| 10-S4 | Owner by name match | T | 1.9 (already) |
| 10-S5 | The edit page does not check the owner | T | 4.2 (already) |
| 10-S6 | No check of photo size and number on the client | T | 4.2 (already) |
| 10-S7 | Redirects to `/login` without `next` | T | 1.4 (addition), 0.5 (already) |
| 10-Q9 | Mobile layout of the form and the header `/ua` | T | 6.1 (already) |
| 10-Q10 | Modals without `role="dialog"`, `label` without `htmlFor` | T | 6.5 (already) |
| 10-Q11 | No canonical and JSON-LD for C2C | T | 6.3 (already); JSON-LD — Н-12 |
| 10-Q12 | `createObjectURL` leak | T | 4.2 (already), 6.5 (already) |
| 10-Q13 | Filters are not synchronised with the URL | T | 4.4 (already) |
| 10-Q14 | Pagination outputs all pages, `page=abc` | T | 4.4 (already) |
| 10-Q15 | Dead code, drag-and-drop without a handler | T | 4.2 (addition); cleaning of dead methods — S9 |
| 10-Q16 | `0` with rating 0, extra `useEffect` | T | 4.2 (addition) |
| 10-Q17 | DELETE with a JSON body | T | 4.4 (already) |
| 10-Q18 | `revalidate: 60` after an ad is withdrawn | T | 4.3 (already) |

**11 Legal pages, SEO**

| ID | Essence | Decision | Where |
|---|---|---|---|
| 11-S7 | Cookie consent without version and date | T | 1.12 (already), client part — Н-32 |
| 11-S8 | No clause on age and personal data of minors | T | 1.12 (already): the wording is given by the lawyer, a clause in the checklist |
| 11-Q5 | `/calculator` in the sitemap and with `noindex` | T | 6.3 (already) |
| 11-Q6 | No canonical for catalogues | T | 6.3 (already) |
| 11-Q7 | No JSON-LD | S9 | Н-12 (F5.1), decision 6.3 (section 1) |
| 11-Q8 | No `description` on legal pages, no OG image | T | 6.3 (already): `description`; OG image — Н-12 (F5.3) |
| 11-Q9 | Terms do not describe C2C, paid services, disputes | S9 | Н-35; the content is given by the lawyer, a clause in LAUNCH_CHECKLIST |
| 11-Q10 | Duplicate markup of legal pages | S9 | Common `LegalPage`, together with Н-35 |
| 11-Q11 | `hasAnalyticsConsent()` without a test | S9 | Test together with Н-32 and analytics |
| 11-Q12 | A backend error gives an empty sitemap | T | 6.3 (already) |

**12 Infrastructure**

| ID | Essence | Decision | Where |
|---|---|---|---|
| 12-S7 | `/media/` without `nosniff`, private tracking photos | T | 1.10b, 7.1 (already) |
| 12-S10 | No `limit_req` on auth, `server_tokens` | T | 7.1, 1.5 (already) |
| 12-S11 | CI: rights, SHA, `pip-audit`, Dependabot | T | 7.5 (already), section 1 |
| 12-S12 | Redis without a password | T | 7.3 (already) |
| 12-Q3 | The root `Dockerfile` is dead | T | 7.3 (already) |
| 12-Q5 | Celery does not wait for migrations, race of the entrypoint | T | 7.3 (already) |
| 12-Q6 | gunicorn parameters | T | 7.3 (already) |
| 12-Q7 | `node_modules` with dev dependencies, `npm start` as PID 1 | T | 7.3 (already) |
| 12-Q9 | Postgres versions, floating tags, no lock file | T | 7.5 (already), 7.3 (already) |
| 12-Q10 | Redis without volume and `maxmemory` | T | 7.3 (already) |
| 12-Q12 | nginx: `Connection upgrade`, no `gzip` | T | 7.1 (already) |
| 12-Q13 | `.claude/settings.local.json` remains in the index | T | 1.1 (already) |

**13 Tests**

| ID | Essence | Decision | Where |
|---|---|---|---|
| 13-S10 | E2E creates real users, runs on production | T | 0.4 (already) |
| 13-S11 | Admin actions `hide_listing`, `ban_reported_user` without tests | T | 4.5 (addition): tests via `Client` with the admin's login |
| 13-S12 | No test of the right to `POST /listings/create/` | T | 2.8 (addition) |
| 13-Q3 | "There is no result" is checked instantly, no check of the request | T | 0.3 (already) |
| 13-Q4 | The error is checked by a CSS class | T | 0.3 (already) |
| 13-Q7 | `assertRaises(msg=…)` does not check the text | T | 0.3 (already) |
| 13-Q8 | "Repeated run does not duplicate" is green at zero | T | 0.3 (already) |
| 13-Q9 | The key `warning` is checked, not the date | T | 0.3 (already) |
| 13-Q10 | Too wide asserts | T | 0.3, 0.2 (already) |
| 13-Q11 | The throttle is mocked, the real limit is not checked | T | 0.6 (already) |
| 13-Q12 | Duplicate tests of B2B, wholesale, consent | T | 0.6 (already) |
| 13-Q14 | Tests call private `_lookup_tier` and others | T | 2.5 (addition): when moving the logic into a service, switch the tests to the public call |
| 13-Q15 | `setUpClass` + `call_command` | T | 0.2 (already) |
| 13-Q16 | The sitemap is checked by a substring | T | 6.3 (already) |
| 13-Q17 | Empty `tests.py` | T | 0.6 (already) |
| 13-Q19 | The test documentation diverges from the code | T | 0.6 (already) |

### 6.4 C-findings without a level

Grouped by purpose; each ID is listed.

| ID | Essence | Decision | Where |
|---|---|---|---|
| 13-C1, 13-C2 | Tests inherit `.env`, a live Redis and a non-eager Celery | T | 0.2 (already) |
| 13-C3 | Test numbers are tied to the seed | T | 0.6 (already) |
| 13-C4, 13-C5 | E2E depend on the seed, no `webServer` | T | 0.4 (already) |
| 02-C1, 02-C2, 02-C3, 02-C4, 02-C5, 02-C13 | Warning with a date, `is_estimate` as a constant, demo banner, ports and fuel types in the UI, the label "Duty 10%" | T | 2.6 (already) |
| 02-C6 | Age coefficient in the code | T | 2.5 (already) |
| 02-C7 | Subsistence minimum and the 165×/290× thresholds in the seed | T | 2.5 (addition): a parameter by dates in the admin (CustomsCalcRule); the values are confirmed by the owner, not from the code |
| 02-C8, 02-C12 | Demo rate without a mark, NBU URL in the code | T | 3.4 (already) |
| 02-C9, 02-C10 | Logistics, freight and Copart/IAAI grids — seed placeholders | N | No code: the owner enters the values in the admin, the tariff items in LAUNCH_CHECKLIST |
| 02-C11 | Defaults of `payment_type`/`title_type`/`member_type` in the serializer | T | 2.6 (addition): a single source of defaults |
| 02-C14 | HEV/PHEV excise marked "clarify with the broker" | T | 2.5 (addition): values in the admin, question to the owner, do not put into the code |
| 10-C1 | SANDBOX banner always | T | 4.1 (already) |
| 10-C2, 10-C3 | Photo limit and "8 MB", maximum year | T | 4.2 (already) |
| 10-C4, 10-C5, 10-C6 | `PAGE_SIZE`, dictionaries in 4 places, "Once a day" | T | 4.4 (already) |
| 10-C7 | Base URL of the API in the ad page | T | 4.3 (already) |
| 09-C4 | Fallback URLs `autoforyou.ua`, `localhost:8000` | T | 6.4 (already) |
| 09-C5 | Default form values, hidden parameters | T | 2.6 (addition): label the hidden parameters |
| 09-C6 | Banner texts and `warning` in the code | T | 2.6 (already) |
| 07-C1 | No broker `chat_id` | T | 2.2 (already), 5.4 (already) |
| 07-C2 | Bot texts in the code | T | 5.4 (already), 2.2 (already) |
| 07-C3 | No Telegram adapter | T | 3.4 (already), 2.2 (already) |
| 07-C4 | `set_webhook` without a secret | T | 5.1 (already), 5.4 (already) |
| 07-C5 | No Telegram integration status | T | 3.1 (already), 5.4 (already) |
| 07-C6, 07-C7, 07-C8 | `SITE_URL` duplicate, 3 s pause, publication rules | T | 5.2 (already) |
| 08-C1 | No details in the footer | T | 6.4 (already), 1.12 (already) |
| 08-C2, 08-C3, 08-C5, 08-C7 | Static "test tariffs", rates on the home page, localhost fallbacks, "manager" without a contact | T | 6.4 (already) |
| 08-C4 | Bot name and «30 хвилин» (30 minutes) | T | 5.4 (already) |
| 08-C6 | Default text of the demo banner | N | Acceptable, as written in the report |
| 08-C8 | Hosts in `remotePatterns` | T | 2.11 (already) |
| 11-C1, 11-C2, 11-C3, 11-C4, 11-C5 | Details, email, retention period, date, "Template" labels | T | 1.12 (already) |
| 11-C6, 11-C7, 11-C8, 11-C9, 11-C10, 11-C11 | `{LOCAL_LISTING_MAX_ACTIVE}`, «30 днів» (30 days), tariff table, domain fallback, front-end rebuild, static line in the footer | T | 6.4 (already) |
| 04-C1 | Rates of the legacy calculator | T | 2.8 (already): flag `LEGACY_CARS_API_ENABLED`, rates are not touched per the owner's decision |
| 04-C2 | EU ports in the `TextChoices` of shipments | T | 2.6 (addition): directory of ports together with 02-C4 |
| 04-C3 | Import fallbacks (`Unknown`, `year=2000`) | T | 3.3 (already) |
| 04-C4 | Sender address `noreply@…` | T | 3.4 (already), duplicate of 01-C3 |
| 04-C5 | TODO "prompt 7/11", hot link `source_url` | T | 2.11 (addition): hot link to Copart/IAAI (issue #11) per the decision of Q8 |
| 04-C6 | `PAGE_SIZE` 20 globally | N | Acceptable, as written in the report |
| 12-C3, 12-C10 | `server_name`, certificate paths, `client_max_body_size` and `--timeout` | T | 7.1 (already), 7.3 (already) |
| 12-C4, 12-C7 | Deployment via an external `redeploy.sh`, container name | T | 7.5 (already) |
| 12-C5, 12-C6 | Default domain and `DEFAULT_FROM_EMAIL`, `MEDIA_URL` for S3 | T | 7.2 (already) |
| 12-C8 | Dev passwords in the Docker template | N | Acceptable, `deploy.sh` removes them |
| 12-C9 | No `frontend/.env.example` | T | 7.7 (already) |
| 03-C2, 03-C8 | `YOUR_ACTOR_ID`, invented import defaults | T | 3.3 (already) |
| 03-C3, 03-C6, 03-C7 | Provider URLs, cache TTL, demo strings | T | 3.2 (already) |
| 03-C4, 03-C5, 03-C9 | No mode switch, status, timeouts in the code | T | 3.1 (already) |
| 03-C10 | `noreply@…` in the code | T | 3.4 (already) |
| 01-C2, 01-C8, 01-C13 | `MEDIA_URL` under amazonaws, insecure `SECRET_KEY`, eager mode under `DEBUG` | T | 7.2 (already); 01-C13 — addition: flag `CELERY_EAGER` |
| 01-C3, 01-C7 | `noreply@…`, SMTP console by default | T | 3.4 (already), 3.1 (already) |
| 01-C4, 01-C14 | Email texts in Russian, `LANGUAGE_CODE='ru-ru'` | T | 6.4 (already) |
| 01-C5 | TODO "Telegram notification (prompt 11)" | S9 | Dealer notification in Telegram, after the adapter from 3.4 |
| 01-C6 | `SITE_URL` default | T | 1.7 (already), 1.6 (already) |
| 01-C9 | Token lifetime in the code | T | 1.3 (already) |
| 01-C10 | HSTS in the code | T | 7.1 (already) |
| 01-C11 | The beat schedule is overwritten by `DatabaseScheduler` | S9 | Needed when the owner starts editing the schedule in the admin |
| 01-C12 | API description and `UserRoleEnum` without broker | T | 1.2 (already) |
| 06-C1, 06-C2, 06-C3 | Price of `listing_unlock`/VIP, LiqPay without an adapter, no `server_url` | T | 4.1 (already), 3.4 (already) |
| 06-C4 | LiqPay URL in the code | N | API constants, as written in the report |
| 06-C5, 06-C7 | Notification texts, limit 50 | T | 4.7 (already) |
| 06-C6 | Text of the anti-spam warning | N | Acceptable, as written in the report |
| 06-C8 | "First `is_staff`" as the recipient | T | 4.7 (addition) |
| 06-C9 | Default currency `USD` | N | Acceptable, the currency is taken from the tariff (4.1) |
| 06-C10 | Variables not described in `.env.example` | T | 7.7 (addition) |
| 05-C1, 05-C2, 05-C7 | Placeholder prices, no `valid_from`/`valid_to`, honest status when LiqPay is not configured | T | 4.1 (addition) |
| 05-C3 | `noreply@…` | T | 4.5 (already) |
| 05-C4 | Threshold "in 3 days" | T | 4.3 (already) |
| 05-C5 | Limit 10 in the search notification | T | 4.4 (already) |
| 05-C6 | Variables `ANTISPAM_MODE`, `THROTTLE_*` not in `.env.example` | T | 7.7 (addition): `.env.example`; the checklist already contains them (section 4) |

### 6.5 Additions to the task files

Short lines of the section "From the audit leftovers (desirable, step 11)" before "Steps" were added to: 1.2 (05-Q22), 1.3 (01-Q7), 1.4 (08-S12, 10-S7), 1.7 (01-Q4), 1.9 (06-S12), 2.5 (02-Q14, 02-Q15, 02-C7, 02-C14, 13-Q14), 2.6 (02-C11, 09-C5, 04-C2), 2.8 (02-S5, 13-S12), 2.9 (01-Q11), 2.11 (04-C5), 3.2 (05-S8), 4.1 (05-C1, 05-C2, 05-C7), 4.2 (10-Q15, 10-Q16), 4.4 (09-Q13, 09-Q16), 4.5 (05-S10, 05-Q17, 05-Q20, 13-S11), 4.7 (06-Q11, 06-C8), 6.3 (05-Q19), 6.4 (06-Q15), 7.2 (01-S15, 01-Q9, 01-C13), 7.7 (06-C10, 05-C6).

New dependency from this step: 4.7 ← 1.2 (the recipient of import dialogues — role `broker`, 06-C8). ROADMAP is updated by step 14.
