# Prompt 01 — Reconciliation with the marketplace standard and the final ROADMAP

> Before launch, put into the repository: `docs/ANSWERS.md`, `docs/MARKETPLACE_STANDARD.md`,
> the folder `.claude/agents/` (6 agents). Restart Claude Code, check `/agents` — the agents are visible.
>
> **Run step by step (to save the limit).** Each step is a separate session:
> `/clear` → "Execute step <N> from docs/archive/prompts/01_PARITY_ROADMAP.md" → wait for the report → `/usage` → the next step.
>
> | Step | What | Model of the main session (`/model`) |
> |---|---|---|
> | 1–9 | Packages E1…E9 (one per step) | Sonnet |
> | 10 | Phase E: summary 30_PARITY_SUMMARY | Sonnet |
> | 11 | Phase F: audit leftovers | Sonnet |
> | 12 | Phase G: applying ANSWERS | Sonnet |
> | 13 | Phase H: new tasks | Sonnet |
> | 14 | Phase H: final ROADMAP, traceability, checklist | **Opus** |
>
> If the limit ran out in the middle of a step: `/clear` → "Continue step <N>, see docs/audit/STATUS.md".

---

Read `CLAUDE.md` and this file. Read the other documents only those needed by the current step.

## Working mode

- **Execute only the indicated step.** At the end update `docs/audit/STATUS.md` (step, status, files, date)
  and stop. Do not start the next step.
- **Distribution across agents** (files in `.claude/agents/`):

| Work | Agent | Model |
|---|---|---|
| Find where something is in the code, get path:lines | `code-scout` | Haiku |
| Compare a package of standard sections (phase E) | `parity-auditor` | Sonnet |
| Create/change task files, traceability (phases F, G, H) | `task-writer` | Sonnet |
| Run tests/build, if needed | `test-runner` | Haiku |
| Decisions about order, dependencies, stages (step 14) | main session | Opus |

- The main session **coordinates**, and does not read the code itself: questions about code — through `code-scout`,
  texts of tasks — through `task-writer`. Accept only short summaries of agents into the main context.
- The audit has already read all the code. The default source is `docs/audit/*.md`, the code — only spot checks.
- If an agent did not manage — do not repeat its work in the main session, run it again with a clarification
  of what is left.

## Context

The audit under prompt 00 is complete: 57 tasks in `docs/tasks/`. It checked the code against the brief. Now it is necessary to:
1. check the project against the standard of a mature marketplace (`MARKETPLACE_STANDARD.md`) and add what is missing;
2. apply the owner's answers (`ANSWERS.md`);
3. collect the leftovers that the task authors left in the «Примечания для ROADMAP» (Notes for the ROADMAP) — (Notes for the ROADMAP);
4. release the final ROADMAP.

**Do not change the project code.** It is allowed to change only `docs/` and `ROADMAP.md`.

## Phase E — check against the standard (steps 1–10)

Step N = package EN, performed by the agent `parity-auditor`. Packages: E1 = A+B, E2 = C+D, E3 = E+F, E4 = G+H, E5 = I+J, E6 = K+L,
E7 = M+N, E8 = O+P, E9 = Q+R.

The agent, for **each item** of the standard (A1, A2…):
- checks the real code (not only the audit reports) and the existing files of `docs/tasks/`;
- sets the status: `есть` (present) / `частично` (partial) / `нет` (missing) / `уже в задаче X.Y` (already in task X.Y);
- for `частично` and `нет` indicates exactly what is missing, with files and lines;
- sets the priority:
  - **Launch** («Запуск») — without this the marketplace looks unfinished, loses trust, breaks the law
    or creates a risk to security and money;
  - **Growth** («Рост») — needed, but after the first users;
  - **Not needed** («Не нужно») — with one phrase of the reason;
- checks that the decisions do not contradict `ANSWERS.md` and `BRIEF.md` (the principle «всё настраивается» (everything is configurable)).

The result of the package — `docs/audit/3N_PARITY_<sections>.md` (N = the number of the package), a table:
`item | status | what is missing (file:line) | priority | where (task X.Y or new)`.

Already known from the audit (check and take into account, do not reopen):
- make and model in C2C — free text with `icontains` search, there is no reference (05, 05-Q12) → A1, E5, E9;
- re-moderation triggers only on make/model/year/price/description, without photos, mileage and expired
  listings (05-S4) → C4;
- `seed_regions` — about 300 cities, incomplete KATOTTG → A3;
- an import Listing is published without moderation on the site and in the channel (group G11) → C1;
- saved searches send only a daily digest → E7, L5.

Step 10 — the summary `docs/audit/30_PARITY_SUMMARY.md` (the main session, from the files 3N_PARITY_*): how many items by status and priority, the top 20 gaps
of the «Запуск» (Launch) level.

## Phase F — audit leftovers (step 11)

The distribution and editing of task files is done by `task-writer`, the search in the code — by `code-scout`.

Collect into `docs/audit/31_LEFTOVERS.md` and distribute to the tasks:
- all «Примечания для ROADMAP» (Notes for the ROADMAP) from the files `docs/tasks/*.md`: new dependencies, splits into a/b,
  changes of estimates;
- **all «желательные» (desirable) findings** from the reports 01–13 and all C-findings without a level. The register `24_TRACEABILITY.md`
  contains only critical and important ones (173), the desirable ones (about 170) and part of the C-findings are assigned nowhere.
  For each: `в задачу X.Y` (into task X.Y) (if it fits without bloating), `этап 9` (stage 9) or `не делаем` (not doing) with a reason.
  Add them to `24_TRACEABILITY.md` in a separate section «Желательные» (Desirable).
  Be sure to analyse the known leftovers: 06-S11, 06-S12, 06-Q10, 06-Q11, 06-Q15, 06-Q16, 06-C1, 06-C8,
  06-C10, 05-S8, 05-S10, 05-Q12 (indexes/search — link with E5 and E9 of the standard), 05-Q17, 05-Q19, 05-Q20,
  05-Q22, 05-C1, 05-C2 (to 4.1), 10-Q15, 10-Q16, 10-S4, 11-S7 (the version of consent — link with N3/N4),
  08-S11, 13-S12, 02-S5, 04-S6, 12-Q3, 12-S7 (private tracking_photos via X-Accel-Redirect)
  and the scenario 23-P53;
- 22 groups of duplicates from `24_TRACEABILITY.md`: each group must have one owner task, the other tasks only refer to it, and do not do the same work again;
- withdrawal of the cookie consent in the interface (23-P7) — a task in stage 6 or a merge with N4 of the standard;
- compare `docs/audit/22_CONFIG.md` with `LAUNCH_CHECKLIST.md`: every configuration item is in the checklist and vice versa;
- shifted line numbers found by the task authors (rules/page.tsx, terms/page.tsx, pricing/views.py,
  Dockerfile.frontend) — fix them in the audit files.

## Phase G — applying the owner's answers (step 12)

The editing of task files is done by `task-writer` (it can be done in batches: stages 0–2, 3–5, 6–7).

For each answer from `ANSWERS.md` find the affected tasks and update their files: «Цель» (Goal), «Шаги» (Steps), «Тесты» (Tests),
«Для владельца» (For the owner). Where the answer differs from the default option in the task, record the change in the section
«Изменения после ANSWERS» (Changes after ANSWERS) inside the task file. Mark in `QUESTIONS.md` which questions are closed.

## Phase H — new tasks (step 13) and the final ROADMAP (step 14)

Step 13: points 1–2 below, the files are written by `task-writer`. Step 14 (Opus): points 3–6.

1. For the gaps of the **Launch** level from phase E:
   - if the item logically fits an existing task and it stays within 2 sessions — extend it;
   - otherwise create a new task in a suitable stage (0–7) with the next free number;
   - if a large block accumulates without a place in stages 0–7 (for example, the reference data A1–A3, SEO E4/F5/O1,
     moderation C2–C7, analytics O2/P1) — create **stage 8 «Паритет с маркетплейсом» (Parity with the marketplace)** and place it
     before stage 7, so that 7 remains the final one.
   Each new task — strictly by the template of §7 of the brief, with references to files and lines, Django
   and Playwright tests, and the section «Для владельца» (For the owner).
2. For the gaps of the **Growth** level — create stage 9 «После запуска» (After launch) with a short description of each task
   (one or two lines, without a full task file).
3. Rewrite `ROADMAP.md`:
   - stages, tasks, checkboxes, estimates in sessions, dependencies (taking into account phases F and G);
   - the order of execution of the tasks («critical path») in one numbered line;
   - the mark **[LAUNCH]** («ЗАПУСК») on the tasks without which the site cannot be opened to people;
   - the total: the number of tasks and sessions by stage.
4. Update `docs/audit/24_TRACEABILITY.md`: every critical and important finding of the audit and every item of the standard of the «Launch» level are linked to a task. Check this with a script and attach the result of the check.
5. Update `docs/LAUNCH_CHECKLIST.md`: everything the owner fills in at the end is grouped
   (domain and server, `.env`, external accounts and keys, tariffs and prices in the admin, texts and details, legal and accounting questions — including fiscalization I4), with an explanation «где взять» (where to get it) and
   «как проверить» (how to check it).
6. New questions without which the tasks cannot be started — in `docs/QUESTIONS.md` with a default option.

## Quality rules

- Do not bloat the tasks. More than 2 sessions — split into parts a/b.
- Do not invent laws and figures. Where a legal norm or a real price is needed — a question to the owner or an item of
  LAUNCH_CHECKLIST, and in the code — a setting in the admin.
- Do not duplicate tasks: before creating a new one, look for a similar one in `docs/tasks/`.
- Everything in Russian, interface texts in tasks — in Ukrainian.

## At the end of each step

Output a short report (up to 15 lines) about the current step. After step 14 — a full one: how many items of the standard by status, how many tasks are added and changed by stage,
the new overall estimate in sessions, the [LAUNCH] tasks in order, new questions. Stop and wait for my command.
