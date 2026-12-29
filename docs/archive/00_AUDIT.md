# Prompt 00 — Full repository audit and generation of tasks

> How to run: a new Claude Code session in the repository root, planning mode off
> (Claude must create files in docs/, but **not change the code**). Paste the text below in full.
> If the session was interrupted or the limit ran out: `/clear` → "Continue docs/archive/prompts/00_AUDIT.md
> from the first unfinished item in docs/audit/STATUS.md".

---

Read `docs/BRIEF.md` and `CLAUDE.md`. These are the main documents of the project.

## Task

Carry out a full detailed audit of the AUTOforYOU repository and, based on its results, compose ROADMAP.md
and the task files. **Do not change the project code.** It is allowed to create and edit files only in
`docs/audit/`, `docs/tasks/`, and also `ROADMAP.md` and `docs/LAUNCH_CHECKLIST.md`.
You may run tests and the build to find out the current state, but do not fix them.

## How to save context (mandatory)

- Work in **packages**. Each package is handled by a **separate subagent**: it fully reads all files
  of its package (except migrations — for them only the list and the purpose) and writes a report to a file.
- To the main context the subagent returns **only the section "Summary" (no more than 15 lines)**.
  The details stay in the file.
- After each package, update `docs/audit/STATUS.md`: the package, status (done/in progress), the report file,
  the date. This is the recovery point after `/clear`.
- Do not read in the main context what a subagent has already analysed. For the summary use the report files.

## Phase A — repository map

Create `docs/audit/00_MAP.md`: the directory tree, the purpose of each module, the number of lines,
links between modules (who imports whom, which models refer to each other),
all backend URLs and all frontend routes. Create `docs/audit/STATUS.md` with the list of packages below.

## Phase B — audit by packages

| № | Package | What is included |
|---|---|---|
| 01 | Accounts and core | `users/`, `core/` (settings, urls, celery) |
| 02 | Calculator | `pricing/` |
| 03 | Integrations | `integrations/` |
| 04 | Import from the USA («пригон») | `listings/`, `vehicles/`, `cars/`, `shipments/` |
| 05 | Listings UA | `local_listings/`, `favorites/`, `saved_searches/`, `reports/` |
| 06 | Deals and communication | `deals/`, `messaging/`, `notifications/`, `payments/` |
| 07 | Telegram bot | `telegram_bot/` |
| 08 | Frontend: account and frame | `frontend/app/{login,register,me,layout.tsx,page.tsx,error*,not-found.tsx}`, `components/{layout,ui}`, `lib/`, `api/client.ts`, `api/me.ts` |
| 09 | Frontend: import | `app/{calculator,listings,b2b,dealers}`, `components/{calculator,listings}`, the corresponding `api/*.ts` |
| 10 | Frontend: listings and communication | `app/{ua,local}`, `components/{local,favorites,messaging,reports}`, the corresponding `api/*.ts` |
| 11 | Frontend: legal and SEO | `app/{privacy,terms,rules,refund,cookies}`, `robots.ts`, `sitemap.ts`, `lib/consent.ts`, metadata |
| 12 | Infrastructure | `docker/`, `nginx/`, `Dockerfile*`, `docker-compose.yml`, `deploy.sh`, `.github/workflows/`, `.env*.example`, `requirements.txt`, `package.json` |
| 13 | Tests | all `tests.py`, `tests/`, `frontend/e2e/`, `playwright.config.ts` — what is covered and what is not |

The report of each package — `docs/audit/<№>_<name>.md` by the template:

```
# Audit: <package>
## Composition
Files, models, endpoints/pages (with paths).
## Functions
Table: function | state (done / partial / stub / broken / missing) | file:lines | comment.
## Check against BRIEF.md
Matches / contradicts / missing — by the points of the brief.
## Security and personal data
Concrete problems with file and line, level: «критично» (critical) / «важно» (important) / «желательно» (desirable).
## Readiness for configuration
Everything hard-coded (prices, rates, keys, contacts, URLs, texts) that must go to .env or the admin.
All stubs, TODO, placeholder, demo data.
## Code quality
Duplication, errors, dead code, N+1 queries, missing indexes, error handling.
## Tests
What is covered, what is not, which Playwright scenarios are needed.
## Summary (≤15 lines)
The main points for the summary.
```

## Phase C — cross-cutting checks (by the reports + spot checks in the code)

- `docs/audit/20_SCENARIOS.md` — go through the code of the scenarios from start to finish and mark where each one breaks:
  registration → email confirmation → sign-in → password reset → account deletion;
  calculator → request → notification to the broker → the broker's work with the status;
  posting a listing → moderation → publication → search → showing the phone → correspondence → deal → promotion with payment;
  dealer: request → verification → B2B board;
  container: creation → status changes → notifications to the client;
  bot: commands, notifications, publication to the channel.
- `docs/audit/21_SECURITY.md` — summary by section 3 of the brief: what is done, what is not, with files.
- `docs/audit/22_CONFIG.md` — the full list of what the owner will have to fill in
  (`.env` variables, models in the admin, external accounts). This is a draft of `LAUNCH_CHECKLIST.md`.
- `docs/audit/23_TESTS.md` — the coverage map and the list of missing Playwright and Django tests.

Run `python manage.py test` and `npm run build` (and e2e, if the environment allows it) and record the actual
result. Fix nothing.

## Phase D — plan and tasks

1. `docs/AUDIT_SUMMARY.md` — the general picture (1–2 pages): the percentage of readiness by areas, the top 15 critical problems, contradictions with the brief.
2. `ROADMAP.md` — stages 0–7 from the brief, in each of them tasks of 1–3 sessions in size, with checkboxes,
   numbers and dependencies. The order inside a stage: first what the rest depends on.
3. For **each** task — a file `docs/tasks/<stage>.<number>-<name>.md` strictly by the template
   from section 7 of the brief. Each task refers to concrete files and lines from the audit.
   Each finding «критично» (critical) and «важно» (important) from the reports must get into some task — at the end check
   this and output a table «находка → задача» (finding → task).
4. `docs/LAUNCH_CHECKLIST.md` — from `22_CONFIG.md`: what the owner fills in, where to get it, how to check it.
5. `docs/QUESTIONS.md` — only questions without answers to which the tasks of stages 0–7 cannot be started.
   Do not include questions about real prices and keys here — they are in LAUNCH_CHECKLIST.

## At the end

Output a short report: how many packages were analysed, how many tasks were created by stage, the 5 most
critical problems, the questions from QUESTIONS.md. Stop and wait for my command. Do not start any task.
