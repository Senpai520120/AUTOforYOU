# Audit status (Prompt 00)

Recovery point after `/clear`: continue from the first item whose status is not "done".
The project code is not changed. Only `docs/audit/`, `docs/tasks/`, `ROADMAP.md`, `docs/LAUNCH_CHECKLIST.md` are written
(and the final `docs/archive/AUDIT_SUMMARY.md`, `docs/QUESTIONS.md`).

Branch: `finish-site` @ `d4cbfab`. Start: 2026-09-25.

## Phase A — map

| Item | Status | File | Date |
|---|---|---|---|
| Repository map | done | [00_MAP.md](00_MAP.md) | 2026-09-25 |

## Phase B — packages

| № | Package | Status | Report file | Date |
|---|---|---|---|---|
| 01 | Accounts and core | done (critical 2 / important 12 / desirable 16) | [01_accounts_core.md](01_accounts_core.md) | 2026-09-25 |
| 02 | Calculator | done (critical 1 / important 9 / desirable 11) | [02_pricing.md](02_pricing.md) | 2026-09-25 |
| 03 | Integrations | done (critical 1 / important 9 / desirable 12) | [03_integrations.md](03_integrations.md) | 2026-09-25 |
| 04 | Import | done (critical 1 / important 6 / desirable 11) | [04_import.md](04_import.md) | 2026-09-25 |
| 05 | Ads UA | done (critical 2 / important 16 / desirable 14) | [05_local_listings.md](05_local_listings.md) | 2026-09-25 |
| 06 | Deals and messaging | done (critical 2 / important 13 / desirable 14) | [06_deals_messaging.md](06_deals_messaging.md) | 2026-09-25 |
| 07 | Telegram bot | done (critical 2 / important 7 / desirable 14) | [07_telegram_bot.md](07_telegram_bot.md) | 2026-09-25 |
| 08 | Frontend: account and shell | done (critical 2 / important 15 / desirable 23) | [08_fe_account_shell.md](08_fe_account_shell.md) | 2026-09-25 |
| 09 | Frontend: import | done (critical 2 / important 13 / desirable 14) | [09_fe_import.md](09_fe_import.md) | 2026-09-25 |
| 10 | Frontend: ads and messaging | done (critical 1 / important 10 / desirable 14) | [10_fe_local_messaging.md](10_fe_local_messaging.md) | 2026-09-25 |
| 11 | Frontend: legal and SEO | done (critical 2 / important 8 / desirable 10) | [11_fe_legal_seo.md](11_fe_legal_seo.md) | 2026-09-25 |
| 12 | Infrastructure | done (critical 2 / important 13 / desirable 12) | [12_infra.md](12_infra.md) | 2026-09-25 |
| 13 | Tests | done (critical 1 / important 14 / desirable 16) | [13_tests.md](13_tests.md) | 2026-09-25 |

## Actual runs

| Check | Status | Result |
|---|---|---|
| `python manage.py test` | done | `DATABASE_URL= REDIS_URL= .venv/Scripts/python.exe manage.py test` → **Ran 433 tests in 325.8s, OK**. Via `venv/` (second environment in the root) it fails on import: `No module named 'celery'`. |
| `npm run build` | done | exit 0, Next 16.2.9, 27 pages; `/sitemap.xml` is pre-rendered at build (revalidate 1h). |
| `npx tsc --noEmit` | done | exit 0, no errors. |
| Playwright e2e | not run | `docker compose up -d --build` → backend in a restart loop: `exec /app/docker/entrypoint.sh: no such file or directory`. Cause: `core.autocrlf=true`, no `.gitattributes`, the working copies of `docker/entrypoint.sh` and `deploy.sh` have CRLF (`git ls-files --eol` → `i/lf w/crlf`). On Windows a stack from a fresh build does not come up; in CI (Linux) it is not reproduced. Code not changed, per the audit condition. |

## Phase C — cross-cutting checks

| File | Status | Date |
|---|---|---|
| [20_SCENARIOS.md](20_SCENARIOS.md) | done | 2026-09-26 |
| [21_SECURITY.md](21_SECURITY.md) | done | 2026-09-26 |
| [22_CONFIG.md](22_CONFIG.md) | done | 2026-09-26 |
| [23_TESTS.md](23_TESTS.md) | done | 2026-09-25 |

## Phase D — plan and tasks

| File | Status | Date |
|---|---|---|
| [../AUDIT_SUMMARY.md](../archive/AUDIT_SUMMARY.md) | done | 2026-09-26 |
| [../../ROADMAP.md](../../ROADMAP.md) | done (57 tasks) | 2026-09-26 |
| `docs/tasks/*.md` | done: 57 files, brief template §7 followed in all of them | 2026-09-27 |
| Table "finding → task" ([24_TRACEABILITY.md](24_TRACEABILITY.md)) | done: 169 findings, all assigned and mentioned in their task files | 2026-09-26 |
| [../LAUNCH_CHECKLIST.md](../LAUNCH_CHECKLIST.md) | done (161 items) | 2026-09-26 |
| [../QUESTIONS.md](../QUESTIONS.md) | done (Q1–Q13) | 2026-09-26 |

## Prompt 01 — check against the reference

| Step | What | Status | File | Date |
|---|---|---|---|---|
| 1 | E1 (sections A+B) | done: 44 items (present 4, partial 12, absent 24, in a task 4); Launch 19, Growth 21 | [31_PARITY_A_B.md](31_PARITY_A_B.md) | 2026-09-29 |
| 2 | E2 (sections C+D) | done: 44 items (present 4, partial 9, absent 25, in a task 6); Launch 20, Growth 23 | [32_PARITY_C_D.md](32_PARITY_C_D.md) | 2026-09-29 |
| 3 | E3 (sections E+F) | done: 48 items (present 8, partial 15, absent 23, in a task 2); Launch 15, Growth 25 | [33_PARITY_E_F.md](33_PARITY_E_F.md) | 2026-09-29 |
| 4 | E4 (sections G+H) | done: 53 items (present 10, partial 11, absent 19, in a task 13); Launch 23, Growth 20 | [34_PARITY_G_H.md](34_PARITY_G_H.md) | 2026-09-29 |
| 5 | E5 (sections I+J) | done: 37 items (present 5, partial 8, absent 12, in a task 12); Launch 18, Growth 14 | [35_PARITY_I_J.md](35_PARITY_I_J.md) | 2026-09-29 |
| 6 | E6 (sections K+L) | done: 53 items (present 1, partial 17, absent 16, in a task 19); Launch 28, Growth 24 | [36_PARITY_K_L.md](36_PARITY_K_L.md) | 2026-10-04 |
| 7 | E7 (sections M+N) | done: 38 items (present 2, partial 22, absent 5, in a task 9); Launch 26, Growth 8, not needed 2 | [37_PARITY_M_N.md](37_PARITY_M_N.md) | 2026-10-04 |
| 8 | E8 (sections O+P) | done: 40 items (present 2, partial 15, absent 17, in a task 5, not needed 1); Launch 27, Growth 10, not needed 1 | [38_PARITY_O_P.md](38_PARITY_O_P.md) | 2026-10-04 |
| 9 | E9 (sections Q+R) | done: 39 items (present 3, partial 13, absent 7, in a task 16); Launch 31, Growth 5; new tasks Н-43…Н-48 | [39_PARITY_Q_R.md](39_PARITY_Q_R.md) | 2026-10-04 |
| 10 | Phase E: summary | done | [30_PARITY_SUMMARY.md](30_PARITY_SUMMARY.md) | 2026-10-04 |
| 11 | Phase F: audit leftovers | done: 282 desirable/C findings reviewed (255 to tasks, 14 to stage 9, 13 not done), 22 groups of duplicates, cross-check CONFIG↔CHECKLIST | [31_LEFTOVERS.md](31_LEFTOVERS.md) | 2026-10-04 |
| 12 | Phase G: applying ANSWERS | done: fixes in the tasks of stages 0–7, section "Changes after ANSWERS", QUESTIONS Q1–Q14 closed; open minor items are in the step report | docs/tasks/, [../QUESTIONS.md](../QUESTIONS.md) | 2026-10-04 |
| 13 | Phase H: new tasks | done: 17 new tasks (1.13, 1.14, 2.12–2.14, 3.5, 4.9, 6.6, 8.1–8.9), 14 existing ones supplemented, stage 9 — 40 rows in the index | [32_NEW_TASKS_INDEX.md](32_NEW_TASKS_INDEX.md) | 2026-10-04 |
| 14 | Phase H: final ROADMAP, traceability, checklist | done: ROADMAP — 75 tasks (79 positions with a/b), 127 sessions, wave labels and [LAUNCH] markers, critical path; new task 6.7 (C2C flag); 7.7 → 7.7a/7.7b; traceability checked by script (0 errors); LAUNCH_CHECKLIST rebuilt by 7 groups (274 items); QUESTIONS Q15–Q17 | [../../ROADMAP.md](../../ROADMAP.md), [24_TRACEABILITY.md](24_TRACEABILITY.md), [check_traceability.py](check_traceability.py), [../LAUNCH_CHECKLIST.md](../LAUNCH_CHECKLIST.md), [../QUESTIONS.md](../QUESTIONS.md) | 2026-10-04 |

## Prompt 02 — check against the business plan

| Step | What | Status | File | Date |
|---|---|---|---|---|
| 1 | Discrepancy table BP ↔ ROADMAP | done: WAVE-1 57 items / ≈93 sessions (−12 leave, +12 added); frozen 8 sessions; new 2.15, 2.16 (W1), 4.10–4.12 (W2), 9.41–9.46 (Growth); 6 open questions | [40_BUSINESS_PLAN_SYNC.md](40_BUSINESS_PLAN_SYNC.md) | 2026-10-12 |
| 2 | New tasks, ROADMAP, LAUNCH_CHECKLIST, traceability (Opus) | done: WAVE-1 54 items / 89 sessions, critical path 19; WAVE-2 26 / 43 (owner's decisions after prompt 02: light seeding, 4.2/4.5a/8.4 in WAVE-2); frozen 5 / 8; total 80 files, 85 items, 140 sessions; new 2.15, 2.16, 4.10–4.12, Growth 9.41–9.46; `check_traceability.py` — 0 errors. Re-check (Opus): seeding in 6.7 no longer opens correspondence/deals/favorites/saved searches, 05-Q3/05-Q4 in 6.7; order 2.1→1.14 by the partner's agreement; 2.13↔2.16; 3.5 without pixels; WAVE-2 chain 24; LAUNCH_CHECKLIST — description of the waves and `C2C_ENABLED` | [../../ROADMAP.md](../../ROADMAP.md), [24_TRACEABILITY.md](24_TRACEABILITY.md), [../LAUNCH_CHECKLIST.md](../LAUNCH_CHECKLIST.md) | 2026-10-12 |
