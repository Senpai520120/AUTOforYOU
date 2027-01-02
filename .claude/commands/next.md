---
description: Carry out the next ROADMAP task in full — plan, code, tests, security review, commit
argument-hint: "[task number, e.g. 0.3 — optional]"
---

Carry out one task from D:/pyCharm/AUTOforYOU-docs/ROADMAP.md from start to finish. The owner does not take part until one of the stop conditions below is triggered.

## 1. Which task

- If a number is given — `$ARGUMENTS`, take that task.
- Otherwise: the first unfinished task of WAVE-1 in the critical path order from D:/pyCharm/AUTOforYOU-docs/ROADMAP.md whose dependencies are all done. If WAVE-1 is finished — WAVE-2. Do not take frozen tasks.
- The task file is `D:/pyCharm/AUTOforYOU-docs/docs/tasks/<number>-*.md`.

## 2. Plan

Read the task file and `D:/pyCharm/AUTOforYOU-docs/docs/BRIEF.md` §5–§6. Show the plan in 5–10 lines (files, steps, checks) and move on
to work immediately, without waiting for a reply.

## 3. Stop conditions (ask the owner and wait)

- you need to delete files or change what the task explicitly forbids ("Do not touch"). Small changes outside the "Files" section,
  without which the goal cannot be reached, you make yourself and list in the report;
- a migration deletes or irreversibly changes data;
- a key, a price, legal text or a decision is needed that is not in `D:/pyCharm/AUTOforYOU-docs/docs/ANSWERS.md`;
- the task clearly does not fit into 2 sessions — propose splitting it into a/b;
- tests are red after two attempts to fix them.

## 4. Work

- Code for the task — the `implementer` agent (Sonnet); the main session checks the result. Broad search — `code-scout`; full run, build and Playwright — `test-runner` (Haiku). Another model — as the situation requires (CLAUDE.md, "Agents and models").
- During work — tests only of the affected app: `bash scripts/test-backend.sh <app> 2>&1 | tail -40`.

## 5. Check — in this order, each step once

1. Check the diff against each point of the task's "Goal" and against the clean-code rules (CLAUDE.md, "Autonomy and
   results"). Fix what affects the result or clarity, not matters of taste.
2. Security review — for stage-1 tasks, task 4.1 and any changes to authentication, access rights, payments,
   uploads and personal data: the `security-reviewer` agent; fix all "critical" and "important" findings.
3. Final run via `test-runner` — per the CLAUDE.md table, "Post-code check": only what concerns the changed parts. After fixes, rerun what failed, not everything.
4. E2E is allowed without asking (the owner's standing permission): `bash scripts/e2e-run.sh <specs>`. The script itself
   stops the dev stack without `-v`, brings up the e2e stack, cleans it up after the run (even if it failed) and brings back
   the dev stack. Docker is unavailable or the stack does not start — write it in the report, do not spend attempts.

## 6. Completion

1. Tick the task in `D:/pyCharm/AUTOforYOU-docs/ПЛАН.md` and `ROADMAP.md` next to it, update `D:/pyCharm/AUTOforYOU-docs/PROGRESS.md`, and if needed `docs/LAUNCH_CHECKLIST.md`.
2. In the "Actual" column of the task's row in `D:/pyCharm/AUTOforYOU-docs/ROADMAP.md`, record the actual number of sessions: how many sessions
   the task took, including this one (if the task did not go on the first attempt, check `git log` and `D:/pyCharm/AUTOforYOU-docs/PROGRESS.md`).
   If the actual exceeds the "Sess." estimate, add one line to `D:/pyCharm/AUTOforYOU-docs/PROGRESS.md` explaining why.
3. Check that the changes contain no `.env`, `settings.local.json`, keys or tokens.
4. Commit: `git add -A` and `git commit -m "task X.Y: <short>"`.
   If tests are red — do not commit, stop with a report.
5. Push after the commit (the owner's standing permission, 2026-10-19): `git push origin HEAD`
   (if the branch has no upstream — `git push -u origin HEAD`). Only the current working branch: do not push to `main`
   directly, do not use `--force`. If the push fails — do not fix it, write it in the report.
6. Report to the owner — no more than 10 lines: what was done, test results and push, what is needed from the owner,
   the next task. The last line is always: "Next: /clear, then /next".
