# 32. Index of new tasks (step 13, phase 1: planning)

Sources: `31_PARITY_A_B.md` … `39_PARITY_Q_R.md` (section «Новые задачи», "New tasks"), `30_PARITY_SUMMARY.md`, `31_LEFTOVERS.md`, `docs/ANSWERS.md` (decisions of steps 1–10 and «Порядок открытия», "Opening order"), `ROADMAP.md` (57 tasks, stages 0–7), current files of `docs/tasks/` (step 12 has already added the references «Н-NN»).
The project code and the task files were not changed here. This file is only a plan: the task files are written by the task-writers in batches A/B/C (section 7). ROADMAP.md was not changed (step 14 rewrites it).

Notation: «Н-NN» — working number from reports 31–39; in the column «Номер» — the final number in ROADMAP. «Д-N» — items from the reports that had no Н-number. Column «Риск»: да (yes) = security-reviewer is mandatory (payments, rights, personal data, phone to guests, log, export).
Priority in the table — after ANSWERS. If an Н-item has two parts, they are split into separate rows a (Launch) and b (Growth).

## 1. Numbering rules

1. Supplement to an existing task — if it fits into its estimate (≤2 sessions) and does not break it (see section 3 about 4.3 and 4.5).
2. A new task that thematically continues stages 0–6 gets the next free number of that stage: 1.13, 1.14, 2.12–2.14, 3.5, 4.9, 6.6.
3. Stage 7 remains final: there are no new numbers in it (7.7 depends on all tasks 0–8).
4. Large blocks of parity with the marketplace (reference data, fields and filters, photos, submission, trust, counters, reliability of background tasks) — stage 8 «Паритет с маркетплейсом» ("Parity with the marketplace"), before stage 7: 8.1–8.9. Existing numbers are not reused.
5. Growth — stage 9 «После запуска» ("After launch"), without files (section 6).
6. Wave label by ANSWERS «Порядок открытия»: [WAVE-1] import from the USA; [WAVE-2] ads across Ukraine; [GROWTH]. A task that WAVE-1 depends on is also WAVE-1.

## 2. Table Н-1 … Н-48

| Н | Title | Standard items | Priority | Decision | Number | Sess. | Dependencies | Risk | Wave |
|---|---|---|---|---|---|---:|---|---|---|
| Н-1 | Reference of vehicle makes and models | A1.1, A1.3 | Launch | new task | 8.1 | 2 | 4.2, 4.4 | no | [WAVE-2] |
| Н-2 | Settlements by KATOTTG, city search | A3.1, A3.2 | Launch | new task (check the license of the open dataset, question to the owner) | 8.2 | 2 | 4.2 | no | [WAVE-2] |
| Н-3a | Ad fields: drive, colour, «растаможен» (customs cleared), «після ДТП» (after an accident), upper mileage limit | A2.2, A2.3, A5.5, B2.2, B3.2, B3.3 | Launch | merge with Н-11a and Н-13a | 8.3 | 2 | 4.2, 4.4 | no | [WAVE-2] |
| Н-3b | Fields: engine power, taxi, owners, exchange, «пригнан из» (imported from), VIN and plate number, VIN uniqueness | B3.4–B3.6, B7.3 | Growth | stage 9 | 9.1 | — | 8.3 | no | [GROWTH] |
| Н-4a | Photos: resize, thumbnails, minimum number of photos | B4.1, B4.3 | Launch | new task | 8.4 | 1 | 1.10 (1.10a), 4.2 | no | [WAVE-2] |
| Н-4b | Photos: WebP, order and rotation, watermark | B4.2, B4.5 | Growth | stage 9 | 9.2 | — | 8.4 | no | [GROWTH] |
| Н-5a | Text and submission limits: description length, word boundaries and email format in anti-spam, throttle on creation | B5.1, B5.2, B7.2 | Launch | merge with Н-36a | 8.5 | 2 | 4.2, 4.5 | no | [WAVE-2] |
| Н-5b | List of stop words in the admin | B5.3 | Growth | merge with Н-7 | 9.3 | — | Н-7 | no | [GROWTH] |
| Н-6 | Extension of the moderation queue: filters, counter, reason templates, auto-hide threshold, re-moderation threshold for price | C1.2, C1.3 (counter), C3.2, C4.5, C5.3 | Growth (the notification about new pending stays in 4.5) | stage 9 | 9.4 | — | 1.2, 4.5, Н-8 | yes | [GROWTH] |
| Н-7 | Hint flags and automatic checks (duplicate VIN and photos, price below market, new account) | C2.2–C2.7 | Growth | stage 9; includes Н-5b | 9.3 | — | 8.1, 9.1, Н-6 | no | [GROWTH] |
| Н-8a | Audit log; user blocks with reason, author and term | C6.4, C7.1, C7.2, P3.4, Q3.6 (retention term) | Launch | new task; its owner is this task, 4.3 and 4.5 only call the service | 1.13 | 2 | 1.2, 1.7 | yes | [WAVE-2] |
| Н-8b | Temporary and shadow ban, single state machine of ad transitions (G1.6, with Н-16b) | C6.2, C6.3, G1.6 | Growth | stage 9 | 9.5 | — | 1.13, 4.3 | yes | [GROWTH] |
| Н-9a | Banner «не вносите предоплату» (do not pay a prepayment) on the card and in the dialog | C8.1 | Launch | merge with Н-10a | 8.6 | 2 | 1.12, 4.7 | no | [WAVE-2] |
| Н-9b | Highlighting of suspicious phrases, warning when the phone is shown | C8.2, C8.3 | Growth | stage 9 | 9.6 | — | 4.7, 4.5 | no | [GROWTH] |
| Н-10a | Trust in the seller: `dealer` only with `is_verified_dealer`, badge, seller page, `owner_name` without email, price history entry | D1.1, D2.1, D2.4, D3.1, D5.1 (entry), J1.4, J2.1 | Launch | merge with Н-9a | 8.6 | (see Н-9a) | 1.2, 1.9, 4.2 | yes | [WAVE-2] |
| Н-10b | Price history showcase («ціну знижено», price reduced), badge by rating | D1.2, D5.1 (output) | Growth | stage 9 | 9.7 | — | 8.6 | no | [GROWTH] |
| Н-11a | Sorting by year and mileage, filters «растаможен», drive, colour, accident, «Скинути фільтри» (reset filters) | E1.8, E2.1 (remainder) | Launch | merge with Н-3a | 8.3 | (see Н-3a) | 4.4 | no | [WAVE-2] |
| Н-11b | Other filters: engine volume range, «только с фото» (only with photos), seller type, multi-select of makes, radius, live update | E1.2–E1.7, E2.2 | Growth | stage 9 | 9.8 | — | 8.1, 8.2, 8.3 | no | [GROWTH] |
| Н-12a | OG/Twitter/`og:url`, default picture for a lot, ads, calculator | F5.2, O1.6, 11-Q8 | Launch | extend 6.3 (already added by step 12) | 6.3 | — | 2.11 | no | [WAVE-1] |
| Н-12b | SEO pages make/model/city, JSON-LD, generated OG pictures, indexable «Продано» (sold) | E4.1, F5.1, F5.3, F6.1 (remainder) | Growth | stage 9 (ANSWERS calls it «этап 8» (stage 8); as Growth by prompt rule 01 it goes to 9, step 14 confirms) | 9.9 | — | 8.1, 8.2, 1.12, 6.3 | no | [GROWTH] |
| Н-13a | Publication and update date in the API and on the card | F2.2 | Launch | merge with Н-3a | 8.3 | (see Н-3a) | 4.2 | no | [WAVE-2] |
| Н-13b | View counter (uniqueness per day, no bots) — collection from the launch | F2.3 | Launch (collection) | merge with Н-17a | 8.8 | 2 | 8.7, 4.4 | no | [WAVE-2] |
| Н-13c | «Поделиться» (share), «недавно просмотренные» (recently viewed), common «похожие» (similar) block, gallery swipe, Telegram/Viber deeplink, block «Пригнати схоже» | F1.1, F1.2, F3.4, F4.3, F7 | Growth | stage 9 (minimal «похожі» and the link to the calculator for «Продано» — in 4.3 by ANSWERS) | 9.10 | — | 4.3, 8.1 | no | [GROWTH] |
| Н-14a | DB indexes for all filters and sorts | E9.1, 05-Q12, 04-Q7 | Launch | extend 4.4 (indexes for the filters of 4.4); indexes for new fields — a step in 8.3 | 4.4 | — | — | no | [WAVE-2] |
| Н-14b | Full-text search, trigram, typos, cache of counters | E5.1, E5.2, E9.3 | Growth | stage 9 | 9.11 | — | 8.1, 0.1 | no | [GROWTH] |
| Н-15 | Frequency and channels of saved searches | E7.2, E7.3, L5 | Growth | merge with Н-31 | 9.20 | — | see Н-31 | no | [GROWTH] |
| Н-16a | Lifecycle: `blocked` versus `hidden`, «Приховати» (hide), «Продано поза сайтом» (sold outside the site) with a poll, reminder on the day of expiry, email channel, template `listing_expiring` | G1.3, G2.3–G2.5, G4.2, G4.3 | Launch | extend 4.3 (added by step 12). Unsubscribe and `/me/payments` are moved from 4.3 to 4.9 (section 3) | 4.3 | — | 4.2, 4.7, 1.13 | yes (rights: who removes `blocked`) | [WAVE-2] |
| Н-16b | Draft, auto-archive and the «Архів» (archive) section, aggregate «где продали» (where it was sold) in the admin | G1.2, G2.8, G3.1, G3.2 | Growth | stage 9 (single transition machine — in 9.5) | 9.12 | — | 4.3 | no | [GROWTH] |
| Н-17a | Collection of events by day: views, phone reveals, favourites, dialogs (`ListingDailyStat`, Celery aggregation) | G5.x (collection) | Launch | merge with Н-13b | 8.8 | (see Н-13b) | 8.7, 4.5 | no | [WAVE-2] |
| Н-17b | Charts and reports for the seller, block in the cabinet | G5.1–G5.5 | Growth | stage 9 | 9.13 | — | 8.8 | no | [GROWTH] |
| Н-18a | Unsubscribe with one link and `List-Unsubscribe`; `GET /payments/mine/` and page `/me/payments` | H4.3, H6.1 | Launch | new task; the only owner (4.3 and 4.7 only refer to it) | 4.9 | 1 | 4.1, 4.3, 4.7, 3.4, 6.2 | yes (payments, signed token) | [WAVE-2] |
| Н-18b | Tabs by status, price drop in favourites, attachments in the chat, blocking the interlocutor, notification settings, receipts | H1.1, H2.2, H3.3, H3.4, H4.2, H6.3 | Growth | stage 9 (settings — with Н-31) | 9.14 | — | 8.6, 1.10, Н-31 | yes (attachments, blocks) | [GROWTH] |
| Н-19 | Account security: email change, list of sessions, phone verification | H5.2, H5.3, H5.4 | Growth | stage 9 | 9.15 | — | 1.3, 1.7 | yes | [GROWTH] |
| Н-20a | Flag «цены подтверждены» (prices confirmed); tariff RENEW deactivated | I1.7, 05-C1 | Launch | extend 4.1 (added by step 12) | 4.1 | — | 4.3 | yes | [WAVE-2] |
| Н-20b | `valid_from`/`valid_to` on `PromotionTariff`, ban on overlaps | I1.5, I1.6, 05-C2 | Growth | stage 9 | 9.16 | — | 4.1 | yes | [GROWTH] |
| Н-21 | Refund through LiqPay, retry and closing of `pending`, receipt, PRRO adapter (if I4 requires it — it becomes Launch) | I3.7, I4, H6.3 | Growth | stage 9 | 9.17 | — | 4.1, 3.4, 1.13 | yes | [GROWTH] |
| Н-22 | Services HIGHLIGHT and VIP, promo codes | I1.3, I1.4, I2 | Growth | stage 9 | 9.18 | — | 4.1, 1.13, 9.16 | yes | [GROWTH] |
| Н-23 | Dealer packages and limits | I2, J | Growth | stage 9 | 9.19 | — | 4.1, 8.6, 9.16 | yes | [GROWTH] |
| Н-24 | Showroom of a car dealership | D3.2, J2.2, J3.1 | Growth | stage 9 | 9.21 | — | 8.6, 1.10, 1.2 | yes (personal data, public data) | [GROWTH] |
| Н-25 | Mass upload by CSV and dealer feeds (a: CSV, b: feed) | J3.2, J3.3 | Growth | stage 9 | 9.22 | — | 1.2, 4.3, 9.1, 8.4, 9.19 | yes (SSRF, upload) | [GROWTH] |
| Н-26 | Source of the lead: UTM, referrer, pages, `first_response_at` | K3.3, O2.1, K4.6 | Launch | merge with Н-37; already added to 2.1–2.4 by steps 6 and 12 | 2.1–2.4 | — | — | no | [WAVE-1] |
| Н-27 | Broker's CRM: notes, reminders, assignment, tracking, repeated leads | K4.2, K4.3, K4.5–K4.7, K6.3 | Growth | stage 9 | 9.23 | — | 2.1, 2.4, 2.10, 9.20 | yes (client contacts, public token) | [GROWTH] |
| Н-28 | Backup email for the broker, resending of `failed`/`pending`, asynchronous emails with `EMAIL_TIMEOUT` | K5.2, K5.3, L2.1 | Launch | new task | 2.12 | 1 | 2.2, 3.4 | no | [WAVE-1] |
| Н-29 | Link to a calculation, sending, PDF | K2.2–K2.4 | Growth | stage 9 | 9.24 | — | 2.6, 2.7, 3.4 | yes (public link) | [GROWTH] |
| Н-30a | Pages «Як працює пригон» (how import works) and FAQ (`FaqItem`), texts in the admin | K7.1, K7.2, P2.5 | Launch | new task (draft texts marked [CHECK WITH THE BROKER]) | 2.13 | 1 | 1.12, 6.3, 6.4 | no | [WAVE-1] |
| Н-30b | Cases (`ImportCase`) | K7.3 | Growth | stage 9 | 9.25 | — | 2.13 | no | [GROWTH] |
| Н-31 | Single notification layer (templates, log, preferences, quiet hours), includes Н-15; 31a and 31b | L1.2, L2.2, L2.3, L3.5, L3.7–L3.9, L5 | Growth | stage 9 | 9.20 | — | 4.7, 3.4, 5.4, 8.6 | yes (consents, unsubscribe) | [GROWTH] |
| Н-32 | Consent log, document version, 18+ checkbox, «Налаштування cookie» (cookie settings) link in the footer, `cookie_consent` with version | N5.1, N3.2, N4.1–N4.4, O3.1 | Launch | new task | 1.14 | 1 | 1.6, 1.12, 2.1 | yes | [WAVE-1] |
| Н-33 | Captcha and limits by Q2 at all points (login, reset, lead, phone display to a guest, reports) | M1.1–M1.6, M2.x, F3.2 | Launch | merged: distributed among 1.5, 1.6, 1.7, 2.1, 4.5 (they already contain references); the remainder — in 4.5 (section 3) | 4.5 (+1.5, 1.6, 1.7, 2.1) | — | 1.5, 1.6 | yes (phone to guests) | [WAVE-1] for 1.5–2.1, [WAVE-2] for 4.5 |
| Н-34 | Anti-spam profile of new accounts, complaints about a user/dialog | M3.1, M3.3, M4.3 | Growth | stage 9 | 9.26 | — | 1.2, 1.6, 4.7 | yes | [GROWTH] |
| Н-35 | Legal documents in the admin (`LegalDocument`, versions, repeated consent), offer for paid services | N2.3, N3.1, N3.3, N4.5, 11-Q9, 11-Q10 | Growth (the offer is a condition for enabling `PAYMENTS_ENABLED`) | stage 9 | 9.27 | — | 1.14, 1.12, 6.4 | yes | [GROWTH] |
| Н-36a | Rules on prohibited content and the mandatory checkbox «Авто не в розшуку, не в заставі, документи в наявності» (the car is not wanted, not pledged, documents are available) | N6.1 | Launch | merge with Н-5a | 8.5 | (see Н-5a) | 4.2, 1.12 | no | [WAVE-2] |
| Н-36b | Check of VIN and plate number through Opendatabot as a hint for the moderator, complaint type «підозра на розшук/заставу» (suspicion of being wanted/pledged) | N6.2, N6.3 | Growth | stage 9 | 9.28 | — | 3.2, 4.5 | no | [GROWTH] |
| Н-37 | Source of registration and ad (first touch): helper, fields on `CustomUser` and `LocalListing` | O2.2, O2.3 | Launch | new task (helper `lib/attribution.ts` is created by 2.3; Н-26 is closed in 2.1–2.4) | 2.14 | 1 | 1.6, 2.3, 4.2 | yes (personal data, fields visible only to admin) | [WAVE-1] |
| Н-38a | Analytics adapters: GA4 and Meta and TikTok pixels (disabled by default), loading only after consent, a line in the integrations registry; Plausible is not needed | O3.1–O3.4, P5.3 | Launch | new task | 3.5 | 1 | 1.14, 1.12, 3.1, 7.1 | yes (third parties, consent) | [WAVE-1] |
| Н-38b | Server-side pixel conversions, extended analytics events | O3.3 | Growth | stage 9 | 9.29 | — | 3.5 | yes | [GROWTH] |
| Н-39 | Advertising landing pages `/l/<slug>` | O4.1, O4.2 | Growth | stage 9 | 9.30 | — | 2.3, 2.6, 2.13 | no | [GROWTH] |
| Н-40 | Blog and site banners | O5.1, O5.2 | Growth | stage 9 | 9.31 | — | 1.12, 6.3 | no | [GROWTH] |
| Н-41a | Own daily counters without personal data: calculator visits, calculations (before cleanup by TTL 2.6), leads, registrations, ads, phone reveals | P1.2, P1.4, O2.x | Launch | new task | 8.7 | 1 | 2.1, 2.6; hooks in 4.2 and 4.5 | no | [WAVE-1] |
| Н-41b | Owner's dashboard `/admin/dashboard/`, conversions, revenue | P1.1, P1.3 | Growth | stage 9 | 9.32 | — | 8.7, 4.1, 1.2 | yes (rights) | [GROWTH] |
| Н-42 | CSV export of leads and payments (becomes Launch together with payments; to be done together with P4.1/P4.2) | P4.1–P4.3 | Growth | stage 9 | 9.33 | — | 1.2, 2.1, 4.1, 1.13 | yes (export) | [GROWTH] |
| Н-43 | Internal watchdog (backup, beat, queue) | Q2.4 | Growth | stage 9 | 9.34 | — | 7.4, 7.6, 2.12, 8.9 | no | [GROWTH] |
| Н-44a | Accounting of failed Celery tasks (`FailedTask`), common base class for retries, alert to monitoring | Q3.1, Q3.2 | Launch | new task | 8.9 | 1 | 7.2, 7.6 | no (arguments only after `scrub` from 7.2) | [WAVE-1] |
| Н-44b | Admin with a list and a «повторить» (retry) action | Q3.2 | Growth | stage 9 | 9.35 | — | 8.9 | yes (log) | [GROWTH] |
| Н-45 | Registry of feature flags in the admin | Q4.2 | Growth | stage 9 | 9.36 | — | 4.1, 1.13, 3.1 | yes (log) | [GROWTH] |
| Н-46 | Bottom panel «Подзвонити / Написати» (Call / Write) on the mobile card (lot: «Розрахувати» (calculate), «Залишити заявку» (leave a lead)) | R2.2 | Launch | new task (the C2C branch is enabled after 4.5) | 6.6 | 1 | 6.1, 2.3, 4.5 | yes (phone to guests) | [WAVE-1] (C2C branch — [WAVE-2]) |
| Н-47 | Feedback form and `/contact` | R6.2 | Growth | stage 9 | 9.37 | — | 1.6, 1.12, 3.4, 6.4 | yes (personal data) | [GROWTH] |
| Н-48 | Front-end design system | R5.1, R5.2 | Growth | stage 9 | 9.38 | — | 6.2, 6.5 | no | [GROWTH] |

Notes to the table:
- Н-8a is assigned to [WAVE-2]: WAVE-1 does not depend on the log (1.2 gives the extension point). If the owner requires the log from the first day of registration — raise it to WAVE-1; the estimate does not change.
- Н-7 and Н-5b live under one number 9.3; Н-15 and Н-31 — under 9.20 (31a/31b).
- Column «Standard items»: the list is taken from the tables of reports 31–39; where a report gave a range («I2», «G5.x»), it is kept as is; the author of the task will specify the items from the report.

## 3. Duplicates and final owners

| Topic | Where it is described | Final owner | What the others do |
|---|---|---|---|
| G1.3 `blocked` versus `hidden` | 34_PARITY_G_H, Н-16, 4.3 | 4.3 (already added by step 12) | Н-16a is absorbed by 4.3; Н-8a gives the log and the reason; 4.5 uses `blocked` to hide by complaint |
| «Приховати» (hide), «Продано поза сайтом» (sold outside the site), reminder on the day of expiry, email channel | Н-16, 4.3 | 4.3 | Н-16 exists as no separate task; template `listing_expiring` — in 4.7 |
| Unsubscribe with one link from the email | Н-18, 4.3 (line about the seller's cabinet), 4.7 | 4.9 (Н-18a) | Remove the item «отписка одной ссылкой» (unsubscribe with one link) from 4.3; 4.7 only accepts the notification type and does not send emails to someone who unsubscribed |
| `/me/payments`, `GET /payments/mine/` | Н-18, 4.3 (placeholder page), 4.1, 6.2 | 4.9 (Н-18a) | Remove the item about `/me/payments` from 4.3; 4.1 does not change (model and service); 6.2 gives the states of `/me/*` |
| Phone to guests, captcha (F3.2) | Н-33, 4.5, 1.6 | 4.5 (server logic and the limit of displays), 1.6 (adapter and component) | Н-33 as a task does not exist; add to 4.5: `scope reports`, daily limit by hash of IP, log without IP in open form. Recalculate the estimate of 4.5 from 1 to 2 |
| Prices confirmed, RENEW | Н-20, 4.1, 4.3 | 4.1 (flag and blocking of the live payment) | 4.3 deactivates RENEW; Н-20b (`valid_from`/`valid_to`) — stage 9 |
| UTM of the lead and registration | Н-26, Н-37, 2.1–2.4, 1.6 | Н-26 — 2.1/2.2/2.3/2.4; Н-37 — new 2.14 (fields `CustomUser`, `LocalListing`) | The helper `lib/attribution.ts` is created by 2.3; 1.6 and 4.2 only pass the values |
| Counters and statistics | Н-13, Н-17, Н-41, 4.5 | 8.7 (`DailyMetric`, one write point) | 8.8 writes the events of an ad through the same pipeline; 4.5 keeps the log of displays for 90 days; dashboard and charts — stage 9 |
| OG preview | Н-12a, 6.3 | 6.3 (by ANSWERS of step 8) | Н-12b (SEO pages, JSON-LD) — stage 9 |
| «Продано» (sold) page, «похожие» (similar), «Пригнати схоже» | Н-13c, 4.3 | 4.3 (minimum by ANSWERS of steps 1–3) | Н-13c generalises the «похожие» block to the card and the empty results (stage 9) |
| Consents, version, footer | Н-32, 1.12, 1.4 (cookie withdrawal already exists) | 1.14 (Н-32) | 1.12 stores `legal_docs_version`; test 23-P7 in 0.5 |
| Backup email to the broker | Н-28, 2.2, 3.4 | 2.12 (Н-28) | 3.4 returns «не настроено/в очереди» (not configured / queued); 2.2 calls the backup |
| DB indexes | Н-14a, 4.4, 8.3 | 4.4 (for the existing filters), 8.3 (for the new fields) | Н-14b (FTS) — stage 9 |
| Seller page, `owner_name` | Н-10a, 1.9 | 1.9 (masking of email), 8.6 (page and badge) | 8.6 depends on 1.9 |
| Audit and admin rights (P3.1–P3.3) | 1.2, 2.4, 1.11, Н-8 | 1.2/2.4/1.11 (role matrix and tests) | 1.13 is only the log |

Edits of existing tasks that have no Н-number (they are made by step 12/14, listed here for accounting):
- 4.3: remove unsubscribe and `/me/payments` (see above); C4.4 «ремодерация по пробегу» (re-moderation by mileage) — to be agreed with 4.2 (threshold of essential fields); estimate of 4.3 — plan as 4.3a/4.3b (3 sessions), step 14 decides.
- 4.5: estimate 1 → 2 (captcha for a guest, limit, `scope reports`, `blocked`, role `moderator`).
- 6.5, 6.2, 7.1, 7.5, 7.7, 0.4, 3.1: edits from reports 38–39 (LCP measurement, loading for public routes, `error_page 502/503/504`, migration rule, mobile projects, extensible registry) — according to ANSWERS of step 9 they should already be added; step 14 will check.
- 2.6: daily counter of calculations before the cleanup of anonymous calculations (hook `record_metric` from 8.7).
- 7.7: depends on all tasks 0–8; `launch_check` knows the flags from Н-20 (added), the counters and analytics from 3.5/8.7.

## 4. Wave labels

**[WAVE-1] Import from the USA** (new and extended): 1.14 (Н-32), 2.12 (Н-28), 2.13 (Н-30a), 2.14 (Н-37), 3.5 (Н-38a), 6.6 (Н-46, lot branch), 8.7 (Н-41a), 8.9 (Н-44a); extensions 2.1–2.4 (Н-26), 6.3 (Н-12a), 1.5/1.6/1.7 (Н-33).
**[WAVE-2] Ads across Ukraine:** 1.13 (Н-8a), 4.9 (Н-18a), 8.1–8.6, 8.8; extensions 4.3 (Н-16a), 4.1 (Н-20a), 4.4 (Н-14a), 4.5 (Н-33).
**[GROWTH]:** the whole of stage 9.

Dependencies that step 14 should pay attention to: 1.14 is needed before 3.5; 2.14 after 2.3; 8.7 before 8.8; 8.9 after 7.2 and 7.6, but before the opening of registration (decision of step 9: backups, monitoring, healthchecks before registration).

## 5. Summary

| Group | Count |
|---|---:|
| New tasks (files) | 17 |
| of them stages 0–6: 1.13, 1.14, 2.12, 2.13, 2.14, 3.5, 4.9, 6.6 | 8 |
| of them stage 8: 8.1–8.9 | 9 |
| Sessions for the new tasks | 24 |
| Н-items closed by extending existing tasks (Н-12a, Н-14a, Н-16a, Н-20a, Н-26, Н-33) | 6 |
| Stage 9 rows for «Growth» Н-items (9.1–9.38, with merges) | 38 |
| Д-items (other) in stage 9 (9.39, 9.40) | 2 |
| New WAVE-1 tasks / WAVE-2 tasks | 8 / 9 |
| High risk among the new tasks | 1.13, 1.14, 2.14, 3.5, 4.9, 6.6, 8.6 (7 of 17) |

## 6. Stage 9 — After launch

There are no task files. Each row will get a file by the BRIEF §7 template when it is opened. All values (prices, terms, limits, thresholds) are admin settings or `.env`. Keys and details — LAUNCH_CHECKLIST.

| № | From | Description (1–2 lines) |
|---|---|---|
| 9.1 | Н-3b | Ad fields «Growth»: engine power, taxi, number of owners, exchange, «imported from», VIN and plate number with a setting to hide them, uniqueness «one VIN — one active». Migration, serializers, form, filters, `labels.ts`. |
| 9.2 | Н-4b | Photos: WebP, order and rotation, watermark (on the basis of `core/uploads.py` and 8.4). |
| 9.3 | Н-7, Н-5b | Hint flags for the moderator and automatic checks: stop words, duplicate VIN, duplicate photo (perceptual hash), price below market, new account and expensive car. Thresholds and lists — in the admin. |
| 9.4 | Н-6 | Moderation queue: filters, «oldest» counter, priority for paid ads, rejection reason templates, `REPORTS_AUTOHIDE_THRESHOLD`, `LISTING_REMODERATE_PRICE_PCT` (with protection against abuse of complaints by new accounts). |
| 9.5 | Н-8b, Н-16b (G1.6) | Temporary and shadow ban; single state machine of ad statuses with a log. |
| 9.6 | Н-9b | Highlighting of suspicious phrases in the dialog (list in the admin), warning when the phone is shown. |
| 9.7 | Н-10b | Price history showcase and «ціну знижено» (price reduced) (the data is written by 8.6 from the launch). |
| 9.8 | Н-11b | «Growth» filters: engine volume range, «only with photos», seller type, «verified VIN», multi-select of makes and models, radius, live update of results. |
| 9.9 | Н-12b | SEO pages `/used/<make>/<model>/<city>/`, JSON-LD (Vehicle, Offer, Organization, BreadcrumbList, FAQ), generated OG pictures, indexable «Продано». Only after 8.1 and 8.2. |
| 9.10 | Н-13c | Share, recently viewed, common «похожие» block, swipe and fullscreen gallery, Telegram and Viber deeplink. |
| 9.11 | Н-14b | PostgreSQL full-text search with morphology, trigram, fallback path for sqlite, cache of counters. |
| 9.12 | Н-16b | Ad draft, auto-archive and the «Архів» section (`LOCAL_LISTING_ARCHIVE_AFTER_DAYS`), aggregate «где продали» in the admin. |
| 9.13 | Н-17b | Charts and reports for the seller based on the data of 8.8, endpoint «owner only», block in the cabinet. |
| 9.14 | Н-18b | Cabinet: tabs by status, price drop in favourites, photos in the chat, blocking the interlocutor, notification settings, receipts. |
| 9.15 | Н-19 | Change of email with double confirmation, list of sessions and sign-out of one of them, phone verification (paid channel — keys later). |
| 9.16 | Н-20b | `valid_from`/`valid_to` on `PromotionTariff`, selection of the valid row, ban on overlaps. |
| 9.17 | Н-21 | Refund through LiqPay, payment retry, closing of hanging `pending`, receipt email, PRRO adapter (disabled; Launch if the accountant says «чек нужен» (a receipt is needed)). |
| 9.18 | Н-22 | HIGHLIGHT and VIP services, promo codes and free promotion for the first users. |
| 9.19 | Н-23 | Dealer packages and limits, `LOCAL_LISTING_MAX_ACTIVE_DEALER`, discount on the server. |
| 9.20 | Н-31, Н-15 | Single notification layer: templates, log, preferences by channel and type, quiet hours, frequency of saved searches; 31a (templates and log) and 31b (preferences). |
| 9.21 | Н-24 | Car dealership showroom `/dealers/<slug>`, editing with re-moderation. |
| 9.22 | Н-25 | Mass upload: 25a CSV, 25b feeds by URL (SSRF protection, limits). Check by security-reviewer is mandatory. |
| 9.23 | Н-27 | Extended broker CRM: notes, reminders, assignment, response speed, link to the container, public token and tracking. |
| 9.24 | Н-29 | Link to a calculation without personal data, sending to oneself, PDF marked «орієнтовно» (approximate). |
| 9.25 | Н-30b | Import cases (`ImportCase`), the content is provided by the owner. |
| 9.26 | Н-34 | Anti-spam profile of new accounts, complaint about a user and a dialog. |
| 9.27 | Н-35 | `LegalDocument` in the admin, versions, repeated consent by flag, public offer for paid services (condition for enabling `PAYMENTS_ENABLED`). |
| 9.28 | Н-36b | Hint for the moderator from Opendatabot, complaint type «підозра на розшук/заставу» (suspicion of being wanted/pledged). |
| 9.29 | Н-38b | Server-side pixel conversions and extended events. |
| 9.30 | Н-39 | Advertising landing pages `/l/<slug>`, quick mode of the calculator. |
| 9.31 | Н-40 | Blog and site banners. |
| 9.32 | Н-41b | Owner's dashboard and charts. |
| 9.33 | Н-42 | CSV export of leads and payments; becomes Launch together with enabling payments. Check by security-reviewer is mandatory. |
| 9.34 | Н-43 | Internal watchdog: backup freshness, beat, lead queue. |
| 9.35 | Н-44b | Admin of failed tasks with a «повторить» (retry) action. |
| 9.36 | Н-45 | Registry of feature flags in the admin with a log. |
| 9.37 | Н-47 | Page `/contact` and feedback form. |
| 9.38 | Н-48 | Front-end design system: tokens, `Button`, `Field`, `Card`. |
| 9.39 | Д-1 (Q13, 4.1) | Conditional task «price listing_unlock / listing_vip» (1 session): only if the owner answers «да» (yes) to Q13; until then the endpoints are disabled by a flag. |
| 9.40 | Д-2 (31_LEFTOVERS, «Э9») | Technical debt without impact on behaviour: refactoring of `get_subject_title`/`get_subject_url`, `list_select_related` in the admin, archive of `ExchangeRate`, cache reset on `update`/`bulk_create`, pagination of the cabinet, «мои жалобы» (my complaints), dead front-end methods, dealer notification in Telegram, `DatabaseScheduler` for beat. |

Spare tasks not included in the numbering (per the notes of the task authors): «CI-гигиена» (CI hygiene) (7.5), «Шаблоны уведомлений» (notification templates) (4.7), 7.2b, 7.6b, splits a/b — introduced only if there are not enough sessions; the executor decides.

## 7. Batches for parallel writers (17 files, ~24 sessions)

The template — BRIEF §7; interface texts in Ukrainian. Numbers and dependencies — from the table of section 2.

| Batch | Files (`docs/tasks/`) | Sessions |
|---|---|---:|
| A (wave 1, trust and measurability) | `1.14-consent-log-18plus.md` (Н-32), `2.12-lead-delivery-reliability.md` (Н-28), `2.13-trust-pages.md` (Н-30a), `2.14-visit-source.md` (Н-37), `3.5-analytics-adapters.md` (Н-38a), `6.6-mobile-action-bar.md` (Н-46), `8.7-daily-counters.md` (Н-41a), `8.9-failed-tasks-ledger.md` (Н-44a) | 8 |
| B (reference data, audit, cabinet) | `1.13-audit-log-blocks.md` (Н-8a), `4.9-unsubscribe-payments-history.md` (Н-18a), `8.1-vehicle-makes-models.md` (Н-1), `8.2-katottg-cities.md` (Н-2), `8.4-photo-processing.md` (Н-4a) | 8 |
| C (submission, fields, trust, events) | `8.3-listing-fields-filters.md` (Н-3a+Н-11a+Н-13a), `8.5-submission-limits-forbidden.md` (Н-5a+Н-36a), `8.6-seller-trust-scam-banner.md` (Н-9a+Н-10a), `8.8-listing-events.md` (Н-13b+Н-17a) | 8 |

Outside the batches: edits of existing tasks (section 3, «Правки существующих задач» (edits of existing tasks)) — in a separate pass after the batches (4.3: remove unsubscribe and `/me/payments`; 4.5: add captcha for a guest and estimate 2; 4.4: indexes; 8.3 — the indexes step).

## 8. Questions to the owner and LAUNCH_CHECKLIST items (without invented values)

- Н-2: license of the open KATOTTG dataset; Н-38a: GA4 and pixel IDs (`.env`, later); Н-30a: texts and terms — to be checked with the broker; Н-36a and Н-32: wording from the lawyer (18+, prohibited content); Н-8a: retention term of the log (lawyer); Н-21/Н-42: fiscalization and report format — «Questions for the accountant» (questions for the accountant).
- Н-12b: ANSWERS calls it «этап 8» (stage 8); here it is assigned to stage 9 as Growth. If the owner wants the SEO pages before growth — return them to stage 8 after 8.1 and 8.2.
