# Parity summary against the benchmark (phase E, step 10)

Sources: `docs/audit/31_PARITY_A_B.md` … `39_PARITY_Q_R.md` (packages E1–E9). The code was not changed, the package files were not edited.
Counting is done by the tables of benchmark items (394 items, sections A–R). Items where the cell had «—» (status "present") did not get a priority.
For four rows (O3.2, O5.1, P1.1, Q3.2) the priority was taken from the end of the row: the cell text contained the «|» symbol, so the columns in the file are shifted.
The summary item O1.4 («not needed by the benchmark: one language») is counted as "missing" with the priority "Not needed".
For items with a double rating («Запуск …; Рост …») the first one is counted — «Launch» (launch).

## 1. Statuses × priorities

| Status | Launch | Growth | Not needed | no priority | Total |
|---|---:|---:|---:|---:|---:|
| present | 3 | 0 | 0 | 36 | 39 |
| partial | 78 | 43 | 1 | 0 | 122 |
| missing | 39 | 106 | 2 | 0 | 147 |
| in an existing task | 86 | 0 | 0 | 0 | 86 |
| **Total** | **206** | **149** | **3** | **36** | **394** |

What this means:
- The site fully matches the benchmark only on 39 items (10 %).
- Of the 206 "Launch" items: 86 are already covered by existing `docs/tasks/` tasks, 117 are gaps (78 "partial" + 39 "missing"), 3 are "present".
- 149 "Growth" items are postponed until after the first users. 106 of them are missing completely — this is normal and is not part of the launch.
- Only 3 items were recognised as not needed (one language, two special cases).

## 2. By package

Status columns: present / partial / missing / in task. Priority columns: Launch / Growth / Not needed / no priority.

| Package | Sections | Items | present | partial | missing | in task | Launch | Growth | Not needed | — | "Launch" gaps (missing+partial) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| E1 | A, B | 44 | 4 | 12 | 24 | 4 | 19 | 21 | 0 | 4 | 15 |
| E2 | C, D | 44 | 4 | 9 | 25 | 6 | 20 | 23 | 0 | 1 | 11 |
| E3 | E, F | 47 | 8 | 14 | 22 | 3 | 15 | 24 | 0 | 8 | 12 |
| E4 | G, H | 53 | 10 | 11 | 19 | 13 | 23 | 20 | 0 | 10 | 10 |
| E5 | I, J | 36 | 5 | 8 | 11 | 12 | 17 | 14 | 0 | 5 | 5 |
| E6 | K, L | 53 | 1 | 17 | 16 | 19 | 28 | 24 | 0 | 1 | 9 |
| E7 | M, N | 38 | 2 | 23 | 5 | 8 | 26 | 8 | 2 | 2 | 18 |
| E8 | O, P | 40 | 2 | 15 | 18 | 5 | 27 | 10 | 1 | 2 | 22 |
| E9 | Q, R | 39 | 3 | 13 | 7 | 16 | 31 | 5 | 0 | 3 | 15 |
| **Total** | | **394** | **39** | **122** | **147** | **86** | **206** | **149** | **3** | **36** | **117** |

The most "leaky" packages for launch: E8 (analytics, UTM, admin reports — 22), E7 (legal and consents — 18), E1 (reference data and submission — 15), E9 (reliability and UX — 15).
Package E6 (broker/calculator) — 28 "Launch" items, but 19 of them are already in tasks: there are the fewest gaps relative to its volume.

## 3. By section

| Section | Items | present | partial | missing | in task | Launch | Growth |
|---|---:|---:|---:|---:|---:|---:|---:|
| A Reference data | 20 | 2 | 6 | 9 | 3 | 9 | 9 |
| B Submitting an ad | 24 | 2 | 6 | 15 | 1 | 10 | 12 |
| C Moderation and anti-fraud | 33 | 4 | 5 | 20 | 4 | 16 | 16 |
| D Profiles and trust | 11 | 0 | 4 | 5 | 2 | 4 | 7 |
| E Catalogue and search | 28 | 2 | 10 | 14 | 2 | 9 | 17 |
| F Ad card | 19 | 6 | 4 | 8 | 1 | 6 | 7 |
| G Ad lifecycle | 26 | 3 | 8 | 9 | 6 | 13 | 10 |
| H Personal account | 27 | 7 | 3 | 10 | 7 | 10 | 10 |
| I Promotion and monetisation | 21 | 2 | 7 | 6 | 6 | 9 | 10 |
| J Dealers and B2B | 15 | 3 | 1 | 5 | 6 | 8 | 4 |
| K Customs clearance and broker | 32 | 1 | 8 | 11 | 12 | 18 | 13 |
| L Mailings and channels | 21 | 0 | 9 | 5 | 7 | 10 | 11 |
| M Privacy | 20 | 1 | 12 | 1 | 6 | 15 | 3 |
| N Legal and language | 18 | 1 | 11 | 4 | 2 | 11 | 5 |
| O SEO, analytics, speed | 21 | 1 | 9 | 11 | 0 | 14 | 5 |
| P Admin reports and export | 19 | 1 | 6 | 7 | 5 | 13 | 5 |
| Q Reliability | 22 | 2 | 6 | 3 | 11 | 18 | 2 |
| R UX and mobile version | 17 | 1 | 7 | 4 | 5 | 13 | 3 |

Note: the "Launch" column does not show the priority "Not needed" (3 items: M, N, O); "no priority" means "present".

## 4. Top 20 gaps of the "Launch" level

Selection: items with status "missing" (39 of them) and key "partial" ones. Ranking by severity of consequences: law and personal data → money and security → trust in the site → measurability of the launch.
"Н-N" — working names of new tasks from the package files; the main session will assign the numbers when updating ROADMAP.

| № | Item | Status | Why it blocks the launch | Where |
|---:|---|---|---|---|
| 1 | Q4.1 Payments switch `PAYMENTS_ENABLED` | missing | The owner's decision has been made, but it is not in the code: payments cannot be safely kept off at the start | fix 4.1, Н-20 |
| 2 | N5.1 Age 18+ at registration | missing | A legal requirement for registration; a small fix | Н-32 (with 1.6) |
| 3 | H4.3 Unsubscribe with one link from the email | missing | Without it mailings and reminders go to spam and break mailing rules | Н-18 |
| 4 | C7.1, C7.2 Audit log of moderators/admins and rights to it | missing | A direct requirement of the owner (ANSWERS Q10); without the log a disputed ban cannot be reviewed | Н-8, 1.12 |
| 5 | C6.4 Reason, term and log of blocks | missing | Legally and organisationally it is necessary to know why a user is blocked | Н-8 |
| 6 | G1.3 Status "blocked by moderator" separate from "hidden by owner" | missing | Otherwise moderation is bypassed by one owner button | Н-16 |
| 7 | C4.4 Re-moderation by mileage (and by photos, expired — 05-S4) | missing | The author can change the content after approval without a new check | fix 4.2/4.3 |
| 8 | F3.2 Showing the phone to guests through an anti-bot check | missing | Defines the scheme of showing and the throttle; without it phones get scraped (personal data) | fix 1.6, 4.5 |
| 9 | K5.2 Backup email for the broker | missing | One Telegram failure — the request is lost; BRIEF §1 "the broker receives instantly" | Н-28 |
| 10 | Q3.2 Accounting of failed tasks / dead queue | missing | A lost request or letter stays unnoticed | Н-44 |
| 11 | A1.1 Catalogue of makes and models | missing | Without it search, filters and saved searches fall apart (05-Q12) | Н-1 |
| 12 | A2.2/B3.2 Drive and colour; B3.3/E1.8 "cleared customs" and "after an accident" | missing | Basic fields and filters of any UA site; without "cleared customs" the site looks unfinished | Н-3, Н-11 |
| 13 | G2.4, G2.5 Reminder on the day of expiry and email channel | missing | A requirement of ANSWERS Q9; the main channel for those without Telegram | Н-16 |
| 14 | H6.1 Payment history | missing | Paid TOP and renewal: the user must see what was charged (disputes) | Н-18 |
| 15 | B5.1, B7.2 Description limit and daily submission limit | missing | Protection of the moderation queue, the catalogue and the Telegram channel (limit 4096) | Н-5 |
| 16 | B4.3 Photo compression, WebP, previews | missing | Photos of 8 MB in the catalogue on a mobile network; most traffic is mobile | Н-4 |
| 17 | K3.3, O2.1, O2.2, O2.3 Source and UTM in the request, registration, ad | missing | The data cannot be collected retroactively; needed from the first advertising day | Н-26, Н-37 |
| 18 | O3.2, O3.4 Web analytics adapter and cookie consent/policy | missing | Analytics cannot be switched on retroactively; IDs and cookie consent are required by law | Н-38, 1.12 |
| 19 | C8.1 Banner "do not pay a prepayment" | missing | A mass practice of fraud "prepayment for a booking"; a cheap measure | Н-9 |
| 20 | K7.1, K7.2 "How the import works" and FAQ | missing | The calculator and the request without an explanation of the process do not inspire trust; SEO entry | Н-30 |

Not in the top 20, but also "Launch" and "missing": A3.2 (city autocomplete, Н-2), F2.2 (publication date, Н-13), J2.1 (dealer page, Н-10), P1.2 (conversion counters, Н-41),
P4.3 (export security, Н-42 — do together with P4.1/P4.2, not earlier), O6.1/R1.3 (LCP measurement on mobile, 6.5/7.7), R2.2 (bottom panel "call/write", Н-46).

## 5. Conclusions for the next steps

1. **The launch is not closed only by new tasks.** 86 "Launch" items are already in existing tasks; 117 are gaps. More than half of the gaps (78) are "partial": editing existing code, not a new feature.
2. **The new tasks Н-1…Н-48 must be merged into ROADMAP** (phases F–H steps): many items of different packages refer to one task (Н-3, Н-8, Н-16, Н-18, Н-26, Н-37) — these are natural candidates for merging.
3. **Dependencies:** Н-1 (makes catalogue) blocks E5 and E9; Н-3 (fields) — E1.8 and filters; Н-8 (log) — 1.12 (retention policy); Н-26/Н-37 are better fitted into 2.1, 2.3 before they are done.
4. **High-risk tasks** (security-reviewer is mandatory per CLAUDE.md): Q4.1/4.1 (payments), F3.2 (phone for guests), C6.4/C7 (rights and log), N5.1/M-items (personal data), P4.3 (export).
5. **Owner's decisions** remain where the packages mark them (analytics GA4 vs Plausible — O3.2; guests and phone — F3.2; FAQ content — K7.2).
