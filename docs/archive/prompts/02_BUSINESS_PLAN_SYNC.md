# Prompt 02 — Reconciling the ROADMAP with the business plan

> Before launch: the repository contains `docs/BUSINESS_PLAN.md` and the section
> «Сверка с бизнес-планом» (Reconciliation with the business plan) at the end of `docs/ANSWERS.md`.
>
> | Step | What | Model |
> |---|---|---|
> | 1 | Table of discrepancies between the business plan and the ROADMAP and tasks | Sonnet |
> | 2 | New/changed tasks, transfer between waves, new ROADMAP | **Opus** |
>
> Each step — a new session: "Execute step <N> from docs/archive/prompts/02_BUSINESS_PLAN_SYNC.md".

---

Read `CLAUDE.md` and this file. Do not change the project code. You may change only `docs/` and `ROADMAP.md`.
Agents: code search — `code-scout`, task files — `task-writer`. To the main context — short summaries.
Execute only the step indicated, at the end update `docs/audit/STATUS.md` and stop.

## Important about the business plan

`BUSINESS_PLAN.md` was written on the `main` branch and does not take the audit of `finish-site` into account. Its estimate
«код готов на ~80%, 2–3 недели» (the code is ~80% ready, 2–3 weeks) does not cancel the critical findings of the audit (tokens, uploads, LiqPay, access
rights). The business plan sets **what and in what order the business needs**, the audit — **what is mandatory
for security**. In case of conflict: the security from the audit stays, the scope and the order — per the business plan
and the decisions in `ANSWERS.md` («Сверка с бизнес-планом»).

## Step 1 — discrepancies (Sonnet)

Create `docs/audit/40_BUSINESS_PLAN_SYNC.md`. Go through the business plan by sections 1, 5, 6, 8, 9, 10 and for
each requirement or recommendation indicate:
`requirement of the BP | where in the ROADMAP/tasks (X.Y) or «нет» (none) | matches / diverges / not in the plan |
which decision from ANSWERS applies | what to change`.

Be sure to analyse:
- the composition of the MVP (section 1 «Минимальные доработки» (Minimum improvements), section 10) against the current WAVE-1;
- the modules «заморозить / удалить» (freeze / delete) (section 1) against the current labels of tasks 2.8–2.11, 3.2, 6.7;
- the lead form and attribution (section 6): the request ID, fields, consent to transfer to the partner, log,
  promo code, qualification, reconciliation statuses;
- sign-in and phone confirmation via the Telegram bot (sections 1, 2);
- the niche «американцы» (Americans) and the block «купить готовое vs пригнать» (buy ready vs import) (section 3);
- 30–50 SEO pages of the calculator by models (sections 4, 9, 10);
- tariffs and the new types of promotion (section 5);
- the CX23 infrastructure and the settings for 4 GB RAM (section 2), R2 for photos and backups;
- the risks of section 8 that require code.

At the end — a summary: what to add, what to transfer between waves, what to freeze, how many sessions leave
WAVE-1 and how many are added.

## Step 2 — new plan (Opus)

1. Apply the decisions of the section «Сверка с бизнес-планом» from `ANSWERS.md` to the tasks (through `task-writer`):
   new tasks — by the template of brief §7; changed ones — the section «Изменения после бизнес-плана» (Changes after the business plan).
2. Re-label the tasks: [WAVE-1], [WAVE-2], [GROWTH], [FROZEN]. What is frozen — the code stays, the routes are closed by a flag (404), removed from navigation and the sitemap.
3. Rewrite `ROADMAP.md`: waves, the critical path of WAVE-1, the estimate in sessions by waves, the goal of WAVE-1 — the launch of the MVP per section 9 of the business plan (stage 0).
4. Update `LAUNCH_CHECKLIST.md`: the owner's actions from section 10 of the business plan (contract with the partner,
   FOP (sole proprietor), domain, Hetzner, Cloudflare, R2, UptimeRobot, Sentry, Search Console, seeding of listings).
5. Update the traceability: the critical and important findings of the audit remain linked to the tasks of WAVE-1
   or are explicitly marked with why they are not needed when the module is frozen.

Report (up to 20 lines): WAVE-1 — the number of tasks and sessions, the critical path, what is frozen, new tasks,
open questions. Stop.
