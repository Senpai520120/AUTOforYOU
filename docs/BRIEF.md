# AUTOforYOU — Project brief for Claude Code

> The main project document. It is read before the audit, before drafting the ROADMAP and before every task.
> If the code, the ROADMAP or a task contradicts the brief, the brief is right. The contradiction must be recorded in the report.

---

## 1. What we are building

AUTOforYOU — a car platform for Ukraine. Three directions, **all stay and are carried through to the end**:

1. **Import of cars from the USA.** A catalog of lots, a turnkey price calculator (auction + delivery + customs clearance),
   a lead after the calculation, container tracking, a B2B board for verified resellers.
2. **Car-for-sale ads in Ukraine (C2C).** Posting, moderation, photos, filters, favorites,
   saved searches, reports, deals, messaging, paid promotion.
3. **Telegram bot and channel.** Notifications to users, leads to the broker, publishing ads to the channel.

### Main business scenario (import)

The client calculates the price in the calculator → sees the approximate cost → leaves a lead (name, phone,
a convenient way to contact, the calculation parameters) → the lead **instantly** reaches the broker (in Telegram and in the admin)
→ after that the broker communicates with the client personally. The broker works through the admin/cabinet with lead statuses.

---

## 2. Key principle: "the site is ready, only the data remains to be inserted"

Right now the goal is a **fully working site**, not real prices and keys. The broker's tariffs, promotion prices,
API keys, SMTP, LiqPay, the domain — the owner will add **at the very end**.

Therefore every external dependency must be built like this:

- **Everything is configured without editing code.** Keys and addresses are stored in `.env`. Prices, tariffs, rates,
  texts for the broker are edited in Django Admin (settings/tariff models), not hard-coded.
- **External APIs — through adapters.** For each provider (NBU exchange rate, VIN/NHTSA, carVertical,
  Opendatabot, the lot source, LiqPay, SMTP, Telegram) there is an interface, a real implementation,
  and a demo/sandbox implementation. Switching — one variable in `.env`.
- **Honest "not configured" status.** If there is no key, the site does not crash and does not show fake data
  as real. The user sees a clear message, and the admin sees the integration status.
- **Test data is marked as test data** until the owner inserts real data (for example `is_estimate`
  and a "demo" banner in the calculator). After the data is filled in, the marks disappear automatically.
- **A single list of what the owner fills in** — `docs/LAUNCH_CHECKLIST.md`: every `.env` variable,
  every table in the admin, where to get the value, how to check that it works.

Result: the owner connects the domain, fills in `.env` and the admin according to the checklist, runs `docker compose up`,
and everything works.

---

## 3. Security and personal data requirements (mandatory)

- **Tokens:** JWT is not stored in `localStorage`. httpOnly + Secure + SameSite cookies are used,
  CSRF protection is enabled, Next.js SSR keeps working.
- **Registration:** email confirmation, consent to data processing (already exists), CAPTCHA or
  equivalent bot protection (a free solution).
- **Passwords:** standard Django hashing, complexity validators, password reset by email
  (one-time link, with a limited lifetime), password change in the cabinet, revocation of all sessions on change.
- **Brute-force protection:** limiting login attempts by IP and by account, temporary blocking.
- **Data access:** phone, email and leads are visible only to the owner, the broker/admin by role.
  Every endpoint with personal data has a 401/403 test for a foreign user.
  No leaks through lists, serializers, error messages, sitemap, SSR HTML.
- **User rights (Ukrainian personal data protection law):** account deletion,
  export of one's own data, privacy and cookie policy (the pages already exist — check the link).
- **File uploads:** type and size checks, removal of EXIF geodata from photos, safe names.
- **Infrastructure:** secrets only in `.env`, HTTPS, HSTS, secure headers (CSP and others),
  the DB port not exposed, Postgres backups, logging without personal data.
- **Roles:** buyer / dealer / broker / admin. If there is no separate broker role — provide for it.

---

## 4. Stages (the basis for ROADMAP.md)

| Stage | Name | Content |
|---|---|---|
| 0 | Foundation | Basic Playwright tests for what already works; a stable test environment; rules in CLAUDE.md |
| 1 | Security and accounts | Everything from section 3 |
| 2 | Import and broker leads | Calculator (numbers from the admin), lead, broker notification, broker cabinet with statuses, lot catalog, containers, B2B |
| 3 | External integrations | Adapters + demo mode + status in the admin for all providers from section 2 |
| 4 | Ads in Ukraine | Full C2C cycle: posting → moderation → publication → search → contact → deal → promotion |
| 5 | Telegram bot | Notifications, leads to the broker, publishing to the channel, commands, webhook mode for production |
| 6 | Design and UX | Unified style, mobile version, empty states, errors, speed, SEO, accessibility |
| 7 | Launch readiness | Deployment scenario for any VPS, domain + HTTPS, backups, error monitoring, LAUNCH_CHECKLIST.md, final run of all tests |

**Real prices and keys — after stage 7, the owner fills them in. These are not tasks for Claude.**

---

## 5. Definition of "done" for any task

1. The backend changed — the full run `bash scripts/test-backend.sh` is green.
2. The frontend changed — `cd frontend && npm run build` and `npx tsc --noEmit` without errors.
   The order and scope of checks — `CLAUDE.md`, "Check after code".
3. Playwright tests are written for the new/changed feature: a successful scenario and a scenario of an error or a bypass attempt. For features without UI (the bot, background tasks) — Django tests with mocks of external APIs.
4. No new hard-coded values of prices, keys, contacts — only `.env` or the admin.
5. Updated `ROADMAP.md` (checkmark), `PROGRESS.md` (what is done and what remains)
   and `docs/LAUNCH_CHECKLIST.md` (if something appeared that the owner fills in).

---

## 6. Working rules

- One session — one task. Do not touch modules outside the task, except small edits without which the goal cannot be reached: list them in the report.
- Before changes — a short plan, then straight to code: approval of the plan is not required (owner's decision
  2026-12-22). When to stop and ask — `CLAUDE.md`, "Autonomy and result".
- No silent stubs and invented data. If an owner's decision is needed — a question in the report.
- Change the DB schema only through migrations, with an explanation of the reason.
- Do not delete files without agreement. Unused code is hidden with feature flags.
- The language of documentation and reports — Russian.

---

## 7. Task file template (`docs/tasks/<stage>.<number>-<name>.md`)

```
# Task <stage>.<number>: <name>

## Context
What is in the code now (with links to files and lines from the audit).

## Goal
How it must work after execution — concrete, verifiable points.

## Files
Change: ...
Create: ...
Do not touch: ...

## Steps
1. ...

## Tests
Django: ...
Playwright: success — ...; error/bypass — ...

## For the owner (LAUNCH_CHECKLIST)
What the owner will later fill in .env / the admin (or "nothing").

## Done when
The points from section 5 of the brief + those specific to the task.

## Depends on
Numbers of the tasks that must be completed earlier.
```
