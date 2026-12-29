# Plan based on the results of the brainstorms (2026-12-21)

What the brainstorms decided, what is done, what to do next and what not to do. The findings of `2026-12-review-brainstorm.md` were re-checked against the code, part of the recommendations was rejected (section 3). The statuses of the past reviews — `42_REVIEW_STATUS_2026-12-15.md`, the task numbers — `ROADMAP.md`.

Size: **S** — up to 2 hours, **M** — up to a day, **L** — several days. 🔒 — needs `security-reviewer`.

## 1. What the brainstorms came to

| Brainstorm | Main conclusion | State |
|---|---|---|
| Project overview, 2026-11-11 (stage 10) | The core is strong; before the launch trust, requests and resilience are needed | as of 2026-12-15, 25 of 30 done |
| Code review, 2026-11-16 | Races, money, Celery | as of 2026-12-15, 27 of 41 done, tails in 10.31 |
| Frontend audit, 2026-11 | Date and number format, autofill, accessibility | 1 of 18 done, the rest in 10.33 |
| Site and home page, 2026-11-28 (stage 13) | The site does not show its own features | code in PR #109, it conflicts with `main` |
| Code and e2e, 2026-12-21 | Service layer, a single calculation, e2e structure, search as data grows | batch 1 in PR #157 |

What all brainstorms have in common: **the launch is held not by refactorings but by external conditions** (server, domain, keys, the broker's rates). The second bottleneck is ready code that is not merged.

## 2. What is done in batch 1 (PR #157)

- **Backend:** a fast hasher in tests; indexes for notifications, messages and deals; the admin of ads without an extra `COUNT(*)`; a strict check in the phone test; a test that PBKDF2 remains in production.
- **Frontend:** skip-link; the photo buttons are visible from the keyboard; focus on the calculator result; `aria-pressed` and a 44 px zone on the «heart»; return of focus in the mobile menu; the chat announces new messages.
- **Effect:** the backend checks in CI took 4–5 minutes instead of 13–17 in the previous runs.

## 3. What is superfluous or wrong

| Recommendation | Why we do not do it |
|---|---|
| `loading.tsx` for `/ua` | **Harmful.** The file was removed on purpose (10.2): with it the catalog arrives in a hidden block. Make the loading indication through `useTransition` in the filters |
| Filter by the ready `price_usd` | **Wrong in this form.** The field stores the rate of the day of saving, and the catalog counts by the fresh one. First a recalculation is needed (10.27), then the replacement |
| Remove the SSR request of the profile in `/me` | Three e2e checks of server-side authorization rely on it. Change together with moving the cabinet to SSR |
| `Promise.all` in `listings/[id]` and `local/[id]` | The order is deliberate: first the module flag; without a cookie there is no extra request |
| Registry `PaymentEffect` | The working purpose of a payment is one. An abstraction is needed when a second one appears |
| Common `start_checkout` for two views | The old checkout always answers with a refusal: it has no prices. It is better to delete it (owner's decision, 9.39) |
| Anonymization registry | The same risk is closed by one test (B4) |
| Interface of notification channels | Already included in 9.20 |
| Simplify the sitemap check to a sample | The stand is small, and the full comparison catches gaps. At 100K records the check does not run |
| Page Object for all 90 files | 3–5 pages and components are enough (F5) |
| Mass `setUp` → `setUpTestData` | After the hasher speed-up the gain is small. Change when the file is being edited anyway |
| TanStack Query, zod, `memo` on lists | Lists of 20 rows, no problem |
| `CursorPagination`, counters in the profile, Redis for metrics, a separate task for each search | Premature: first traffic and measurement |

## 4. Order of work

### Step 0. Close what is started

| PR | State | What to do |
|---|---|---|
| #157 batch 1 | e2e in progress | merge on green CI |
| #150 post C2C to the channel (5.3b) | green | restore `PROGRESS.md`: the whole file was rewritten (1513 lines), meaningful edits about 10; then merge |
| #151 quick checks pre-push | green | merge |
| #149 description 9.63 | green | merge |
| #152 recall campaigns NHTSA (9.61) | backend fails | find the cause, fix, merge |
| #109 stage 13 | conflict, 50 files | do not merge as a whole: carry over one task at a time with fresh PRs |

Two more red spots:
- **Unstable e2e** `city-search.spec.ts:97` (mobile-chrome): the button «Більше фільтрів» does not appear. It broke a PR with documentation only.
- **Weekly mutation tests** are red for payments, callback and deals: survivors 15.5% and 28.2% (payments and callback) with the threshold of 15%.

### Backend

| № | Task | Size | Why | Link |
|---|---|---|---|---|
| **B1** | The notification «і ще N» leads to `/local?…`, this is 404. It must be `/ua?…`; the test now fixes the error | S | a visible error | `saved_searches/tasks.py` |
| **B2** | A single `run_calculation` for the calculator and landings; `calculate_landed_cost` does not change the input snapshot | M | money: one chain in two places, the set of snapshot fields already differs | 10.31 |
| **B3** 🔒 | Finish the tests of payments, callback and deals up to the threshold | M | insurance before B5 | `mutation/` |
| **B4** 🔒 | Test: each model with a link to the user is counted in `anonymize_user` or in an explicit exclusion list | S | a new app with personal data will not be forgotten | `users/services.py` |
| **B5** 🔒 | Security tails: someone else's calculation in a request by id, 403 instead of 404, duplicate `pending` payments. Move the creation of a payment from the view into a service | M | rights and money | 10.31 |
| **B6** | One `antispam` helper instead of copies, constants, roles through `Role`, `create_user` → factories | S | fewer duplicates | — |
| **B7** | Catalog search: price recalculation, `pg_trgm`, an index for sorting. Start with `EXPLAIN ANALYZE` on 100K rows | M–L | speed as data grows | 9.11, 10.27, after 8.1 |
| **B8** | Status transitions of an ad — from the serializer into a service | L | one place for the rules | together with 9.5 |

### Frontend

| № | Task | Size | Why | Link |
|---|---|---|---|---|
| **F1** | The links «До оголошень» on the seller's page lead to `/local`, this is 404 | S | a visible error, one PR with B1 | `app/sellers/[id]/page.tsx` |
| **F2** | «Мої оголошення»: only the first 20 are visible. The hook `usePaginatedList` for this page, favorites, searches and dialogs | M | the seller does not see part of the archive | `api/local.ts` |
| **F3** | Fix the unstable `city-search` | S | CI can be trusted again | step 0 |
| **F4** | Forms: explain why «Надіслати» is inactive; cancel photo deletion; timers; `autocomplete`; a common `formatDate` | M | convenience and accessibility | 10.33, 10.36 |
| **F5** | Structure of e2e: a cookie-consent fixture, `RegisterPage`, `LoginPage`, `CalculatorPage`, the header component, common formats and timeouts | M | interview criteria 1, 2, 4, 6, 7 | `e2e/` |
| **F6** | Stage 13 from PR #109 in parts: 13.1 → 13.2 → 13.4 → 13.5 → … | S each | the home page shows the service | 13.x |
| **F7** | Calculator reference data from the server | M | faster first screen | 12.2 |
| **F8** | Split large pages (`local-listings`, `messages`) | M | as edits come, not as a separate task | — |

### State as of 2026-12-22

- **Done:** F1–F3, F5 (except `RegisterPage` — the owner's exercise), F7, B1–B6, B8.
- **F6:** everything from PR #109 was carried over except 13.10 (it is not in it, waits for the owner's details).
- **F4:** done — the reason for the inactive submit button, cancelling photo deletion, `formatDate` and autofill (10.33). The rest of the form finishing — 10.36.
- **B7** waits for 8.1. **F8** — on the side, there is no separate task.

### Queue

1. Step 0 and F3.
2. B1 + F1.
3. F2.
4. B2.
5. B3 → B5, in parallel with B4.
6. F5.
7. F4 and F6.
8. B7 after 8.1; B6, B8, F7, F8 — on the side.

## 5. How to do each task

1. **Understand.** In one phrase: what is broken, for whom, how to check. Check that it was not done on purpose: a comment next to it, `git log`, `ROADMAP.md`. Four recommendations of this brainstorm fell away exactly at this step.
2. **One task — one branch from a fresh `main` — one PR.** Refactoring and new behavior in different PRs. No more than two open PRs.
3. **Test first.** For an error — a test that fails now. For a refactoring — tests that fix the current behavior (for B2 — the sums to the cent).
4. **The simplest solution.**
   - The view accepts the request and answers, the serializer checks the format, the service decides, the model stores.
   - Move a duplicate out on the third repetition. The exception is money and rights: there — right away.
   - An abstraction is needed when there is a second real case.
   - Numbers with meaning — named constants or settings, tariffs — in the DB, money — `Decimal`.
5. **Speed — only by measurement.** `EXPLAIN ANALYZE` before and after on 100K rows. For lists — a check of the number of queries.
6. **Migrations are reversible.** First add, then switch to the new, delete in a separate PR.
7. **Check.** Tests of the app → mutation (break the code, see a red test, revert) → linters → the page in the browser, if the interface changed.
8. **Review.** Read your own diff in full. Payments, rights and personal data — `security-reviewer` before the merge.
9. **Merge on green CI.** Fix a red unstable test, do not restart it until it passes.
10. **Close.** A mark in `ROADMAP.md`, decisions and reasons in `PROGRESS.md`.

**Done** when the behavior is verified, the test fails on the broken code, CI is green, the PR is merged, the status in `ROADMAP.md` is updated.
