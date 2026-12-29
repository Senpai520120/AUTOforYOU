# Work plan for the site audit — stage 13 «Home page and navigation: show all features» (2026-11-28)

Source: the consolidated audit [2026-11-site-brainstorm.md](2026-11-site-brainstorm.md) and the role reports `2026-11-brainstorm/01–04`. The target structure of the header/home page/footer — [05-design-structure.md](2026-11-brainstorm/05-design-structure.md) (taken into account: `/sell`, `/contacts`, avatar menu, bottom bar; the difference on the header's home button — question 1). The code was not changed.
There are no task files: a row gets its file by the template `docs/BRIEF.md` §7 when it is opened (through `task-writer`). Size: S ≤ 2 h, M ≤ 1 session, L — 2+ sessions. 🔒 — after the task `security-reviewer`.

## Goal

A visitor on the home page and in the header sees within 5 seconds **all** working directions (import, calculation, request to a manager, Ukraine catalog when the flag is on, Telegram, cabinet), not only the calculator. Measurable: `lead / home_visit` and clicks on the home page blocks grow relative to the "before" window (13.1), and `calculation / calculator_visit` does not fall.

## Principles

1. **One entry point to the calculator** per screen: one link in the header + one in the page body (hero or the mini-form of the hero). The other links to `/calculator` are text links or removed.
2. **One goal per screen.** One lime element per screen (rule of `docs/design/DESIGN_SYSTEM.md`); secondary things as a text link.
3. **No invented data.** Only numbers from the API (rate, number of ads, landing calculation). Reviews, cases, «1000 клієнтів» — only real ones and with consent. Rates — with `is_estimate`, until 2.19 is closed.
4. **Empty states instead of emptiness.** A block without data is not rendered or shows an `EmptyState` with an action; no "coming soon" without a next step.
5. **Flags decide visibility.** A menu item, tile, block appears strictly by `site-settings` (`lots/b2b/dealers/shipments/c2c_*_enabled`) + roles + published content — from one function (13.11). Texts "already works" do not promise what the flag keeps closed.
6. **Metrics first.** No visible change is released before 13.1.

## Correction to the audit

`/me/shipments` is already closed by `requireModule('shipments')` (`frontend/app/me/shipments/layout.tsx`, task 2.8) — item A6 "error instead of 404" was not confirmed, there is no task for it. Only the absence of an incoming link remains (13.14).

Checked in the code: the project has **no** frontend unit tests (vitest) — checks are done by Django tests, Playwright (`frontend/e2e/*.spec.ts`) and Storybook (`*.stories.tsx`, `e2e/visual.spec.ts` is still `test.fixme`).

## Tasks

### Quick wins (S, without owner's decisions)

| № | Name | What to do | Size | Depends on | Done when / how to check |
|---|---|---|---|---|---|
| 13.1 | **Metrics "before"** | In `metrics/models.py` add to `MetricKey` `home_visit`, `home_cta_hero`, `home_cta_directions`, `home_cta_models`, `home_cta_cost`, `home_cta_steps`, `telegram_click` (migration of choices); add them to `PUBLIC_KEYS` (`metrics/serializers.py`) and the type in `frontend/lib/metrics.ts`. `HomeVisitTracker` by the pattern of `components/landing/LandingVisitTracker.tsx` in `frontend/app/page.tsx`; `sendMetric` on the CTAs of the home page and on the links of the bot/channel in `components/layout/Footer.tsx`. Rows in the weekly report `metrics/reports.py` (CR `lead/home_visit`, clicks on blocks). No personal data: only a key counter in `DailyMetric`. | S | 8.7, 9.50, 10.15 (ready) | Django `metrics/tests.py`: new keys → 204, unknown → 400, extra field → 400; `tests_report.py` — the CR row. Playwright `metrics.spec.ts`: a visit to the home page and a click on the hero send exactly one POST with the right `key` (`helpers/network.ts`) |
| 13.2 | **One calculator in the header** | Duplicate: the item «Калькулятор» in `getNavLinks` (`frontend/components/layout/MobileNav.tsx:32`) and the lime «Порахувати» (`Header.tsx:60`) lead to the same place. Now keep the lime one (decision 10.18) and remove the item; if the owner chooses «Залишити заявку» as the main header button (05 §1, question 1), in 13.12 the calculator becomes a text item. | S | — | Playwright `home.spec.ts`: in `header` exactly 1 visible link `href="/calculator"` at 1280 px; `@mobile` — the calculator is available from the burger |
| 13.3 | **«Імпорт» card and the third CTA** | Lead the card «Імпорт з аукціонів США» (`frontend/app/page.tsx:140`) to `/prigon` (when landings are published), otherwise `/how-it-works` (when published), otherwise an anchor to the steps. The button «Відкрити калькулятор» (`page.tsx:229`) — into a text link. | S | 13.1 | Playwright `home.spec.ts`: in `main` ≤ 2 links to `/calculator`; the target of the card changes by the presence of landings (seed `e2e_seed`) |
| 13.4 | **Remove the false tracking promise** | Show the phrase «Контейнер відстежується в особистому кабінеті» (`page.tsx:67`) only when `shipments_enabled`. | S | — | Playwright `module-flags.spec.ts`: with the flag off the text is absent, with the flag on it is present |
| 13.5 | **Demo banner out of the hero** | «⚠ Тестові тарифи» (`page.tsx:126–129` and `Footer.tsx:73–75`) move out of the hero and the footer to the numbers (calculator total, «Приклад розрахунку», landing) when `is_demo`, the text — `demo_banner` from the admin, and reword it: «Розрахунок орієнтовний; точну суму підтвердить менеджер» (The calculation is approximate; the manager will confirm the exact sum). Do not remove before 2.19 (decision 10.18). | S | — (removal — 2.19) | Playwright `texts.spec.ts`: no «Тестові» in the hero; the calculation block has the new wording when `is_demo` |
| 13.6 | **Mobile header in one line** | At < 640 px «Увійти / Реєстрація» (`Header.tsx:95–98`) — into the burger; remove the line wrap `flex-wrap`. Keep tap zones ≥ 44 px (10.18). | S | 13.2 | Playwright `@mobile` `mobile.spec.ts` at 360 and 375 px: the height of `header` is one line, no horizontal scroll |
| 13.7 | **Steps and SEO headings** | The block «Як це працює» (`page.tsx:181–203`): the link «Детальніше» to `/how-it-works` when published. H2 with queries: «Пригон авто з аукціонів Copart та IAAI», «Скільки коштує розмитнення авто з США». Default description in `frontend/app/layout.tsx:33` — without the word «маркетплейс». | S | — | Playwright `seo.spec.ts`: H2 and description of the home page; the link of the steps is present only when `ImportStep` are published |
| 13.8 | **Dead end «Каталог Україна — незабаром»** | The card `page.tsx:169–175`: when `c2c.enabled` — a link to `/ua`; when off — «Повідомимо про запуск у Telegram» (deep link of the bot by `telegram_bot_username`) or the card is removed if there is no bot. | S | 13.1 (`telegram_click`) | Playwright `c2c-flag.spec.ts`: when on — link `/ua`; when off — a link to the bot or no card; a non-clickable card is absent in both modes |

| 13.9 | **Page `/sell` «Продати авто»** | New `frontend/app/sell/page.tsx`: benefits, 3 steps, moderation term (`listing_moderation_hours` from `site-settings`), CTA «Подати» → `/local/new` when `c2c_public_posting_enabled`; when posting is off — «Продати через менеджера» (request, 13.15) or the bot. The seller's path is lost on the home page now (03 §5 `В`). | S | — (request — 13.15) | Playwright `c2c-submit-ux.spec.ts`: when posting is on — link to `/local/new`; when off — no link to `/local/new`, there is an alternative; `seo.spec.ts` — in the sitemap |
| 13.10 | **Page `/contacts`** | `frontend/app/contacts/page.tsx` from `site_settings` (phone, email, messengers, details). Empty fields are not rendered; if everything is empty — 404, like `/about` (`about/page.tsx:26`). | S | details (owner) | Playwright `trust-pages.spec.ts`: filled fields are visible, with empty ones — 404; the HTML has no fields that are absent in the public API |

### Medium (M)

| № | Name | What to do | Size | Depends on | Done when / how to check |
|---|---|---|---|---|---|
| 13.11 | **Unified «visible sections» + orphan test** | `frontend/lib/sections.ts`: one function «what is visible» (flags from `site-settings`, role, published content: landings, `ImportStep`/`FaqItem`, `about_text`). It is used by `Header.tsx`, `MobileNav.tsx`, `Footer.tsx`, `app/page.tsx`, `app/me/MeDashboard.tsx`. When `lots_enabled` — the item «Лоти» (`/listings`). Test audit: every `app/**/page.tsx` has an incoming link from the UI or is in an explicit allowlist (emails, legal, `/verify-email`). | M | 10.29 (ready) | Playwright `module-flags.spec.ts` + new `orphans.spec.ts`: for each flag the item appears/disappears in all 4 places; a new `page.tsx` without a link and outside the allowlist fails the test (mutation: remove the link — red) |
| 13.12 | **Header by intentions** | Items: «Пригон з США» (`/prigon`, otherwise `/how-it-works`), «Каталог Україна» (C2C), «Як це працює» (published), «Продати авто» (`/local/new` when `c2c_public_posting_enabled`), one link to the calculator; the main button — «Порахувати» or «Залишити заявку» (question 1, after 13.15). For a logged-in user — the avatar menu `DropdownMenu` («Кабінет», «Мої заявки», «Мої розрахунки», «Обране» / «Мої оголошення» / «Повідомлення» — per 13.11, «Telegram», «Заявки клієнтів» for broker/admin, «Оптова дошка» for verified dealer, «Вийти») instead of a piece of email (`Header.tsx:82–84`). Mobile — `components/shadcn/sheet.tsx`. Names — from `frontend/lib/labels.ts`. | M | 13.2, 13.6, 13.11; question «item names» | Playwright `home.spec.ts`, `mobile.spec.ts`, `a11y.spec.ts` (axe, focus in `Sheet`), `roles.spec.ts` (broker sees «Заявки»); story `Header.stories.tsx` in 3 states (anonymous / logged in / broker) |
| 13.13 | **Footer in columns** | `Footer.tsx`: «Покупцям» («Пригон», «Калькулятор», «Каталог», «FAQ») / «Продавцям» («Подати оголошення», «Правила») / «Дилерам» (`/dealers/apply` by `dealers_enabled`) / «Компанія» («Про нас», «реквізити») / Telegram (bot, channel — buttons with `telegram_click`); legal links — in the bottom line. Empty details — the line is not rendered. | M | 13.1, 13.11 | Playwright `trust.spec.ts`, `legal.spec.ts`: the column «Дилерам» only with the flag; a click on the bot sends `telegram_click`; story `Footer.stories.tsx` (empty / filled details) |
| 13.14 | **Cabinet by flags and roles** 🔒 | `app/me/MeDashboard.tsx:71–89`: the tile `/me/shipments` (when `shipments_enabled`), `/b2b` (verified dealer + `b2b_enabled`), «Стати дилером» (`dealers_enabled`, not a dealer); hide `/me/favorites` while both lots and C2C are off. Empty tiles — `EmptyState` with an explanation of the value. The UI only hides — access is still decided by the server. | M | 13.11 | Playwright `cabinet.spec.ts`, `roles.spec.ts`: buyer does not see `/b2b`, verified dealer sees it; a direct visit by a buyer to `/b2b` → 404 (bypass); with `shipments_enabled=false` there is no tile |
| 13.15 | **Request to a manager from the home page** 🔒 | `leads/models.py` `LeadSource.HOME` (migration of choices), in `leads/serializers.py:121–133` allow `source=home` without a calculation; the type in `frontend/lib/types.ts:619`. On the home page — a short `LeadForm source="home"` (step 1 of 10.12) at the block «Що входить у розрахунок»; in the hero a secondary link «Підібрати авто з менеджером» (anchor). On mobile — a sticky panel `components/ui/MobileActionBar.tsx` «Залишити заявку / Telegram» (home page, calculator; Telegram — when the bot/channel is filled in). Throttling, captcha, `Idempotency-Key` (10.13), consents — as for the other forms. The `source` breakdown in the report 9.50. | M | 13.1, 10.12, 10.13 | Django `leads/tests`: `home` without a calculation → 201; `calculator` without a calculation → 400 (as before); 429 on exceeding; repeat with the same key → 200 without a new record. Playwright `lead.spec.ts`: success from the home page; error — an empty phone does not send a request (`validity.*`) |
| 13.16 | **Hero with two scenarios** | `Tabs` (`components/shadcn/tabs.tsx`): «Пригнати з США» — a mini-form (lot price, fuel, engine volume) → `/calculator?…` with prefilled values (`app/calculator/page.tsx` already reads `searchParams` — extend the fields); «Купити в Україні» (when `c2c.enabled`) — brand/price up to → `/ua?…`. The default tab — by the owner's decision. The photo on the right — only with rights. | M | 13.3, 13.5; questions «tab», «photo» | Playwright `home.spec.ts`: sending the mini-form opens the calculator with the fields filled; with C2C off there is no «Україна» tab; story `HomeHero.stories.tsx`; the LCP element does not shift (`a11y`/`smoke`) |
| 13.17 | **Strip of numbers and «Приклад розрахунку»** | Under the hero a dark strip only from the API: NBU rate (already `page.tsx:40–43`), number of ads (with C2C), number of calculation items. «Приклад розрахунку» — the calculation of a landing chosen by the owner that is published, via `landings/services.py` (not hardcoded), breakdown as in `CalcBreakdown`, badge «Орієнтовно». No landing — the block is not rendered. | M | 13.1; a published landing; question «model for the example» | Playwright `home.spec.ts`: the sums match `/prigon/[slug]` of the same model; without published landings there is no block (empty state); story with two states |
| 13.18 | **«Свіжі оголошення по Україні»** | A feed of 4–8 `LocalListingCard` (`components/local/LocalListingCard.tsx`) from `/api/v1/local/listings/` + «Дивитися всі N». Only when `c2c.enabled` and not less than the threshold of real ads; `[DEMO]` — by the owner's decision. | M | 7.7b (enabling C2C), 10.26; question «[DEMO]» | Playwright `catalog.spec.ts`: when off there is no block; below the threshold — none; cards lead to `/local/[id]`; no seller's phone in the HTML (`pii-leaks.spec.ts`) |
| 13.19 | **Telegram block and cabinet teaser** | The block «Нові авто і зміни ціни — у Telegram»: the bot (deep link `/start`), the channel when `telegram_channel_url`; `telegram_click`. For anonymous — «Збережемо розрахунок і статус заявки» → registration; for logged-in — «Продовжити»: the last calculation (`/me/calculations`). | M | 13.1; bot/channel details (owner) | Playwright `telegram.spec.ts`, `home.spec.ts`: without the bot username there is no block; a click sends the metric; anonymous/logged in — different texts |
| 13.20 | **Hub `/prigon` with prices** | `app/prigon/page.tsx:43–49`: instead of a list of names — cards «від $X під ключ» from the landing calculation, the intro text from the admin, links to «Як це працює»; prices — with the date of the rates and «орієнтовно». | M | 2.16, 10.10; published landings | Playwright `landing.spec.ts`, `seo.spec.ts`: the price on the hub = the price on the landing; a landing without a calculation does not get into the hub |
| 13.21 | **Landing «Розмитнення авто: з чого складається сума»** | An indexable page from `content` (decide: a new article model or a section next to `FaqItem`), without rate figures, with a link to the calculator; until 12.2 is ready. The text — the owner's. | M | — (link 12.2, 12.5) | Django: unpublished → 404 in the API; Playwright `seo.spec.ts`: the page is in the sitemap, without `noindex`, there is a link to the calculator |
| 13.22 | **Viber as a second channel** | The link `viber://` from `site_settings` (a new field) in the footer, the Telegram block, `LeadSuccess.tsx`; metric `viber_click`. The contact method `viber` in the request already exists (`types.ts:620`). | S–M | owner's decision «Viber»; 13.13 | Django: an empty field → not returned; Playwright: with an empty field there is no link |

### Large (L, after the owner's decisions)

| № | Name | What to do | Size | Depends on | Done when / how to check |
|---|---|---|---|---|---|
| 13.23 | **Cases «plan against actual»** 🔒 | A case model: car model, calculation before the rate (`Calculation`), actual total, terms, photos — with a mark of client consent, without personal data. Admin, a block on the home page, a cases page. Do not invent: an empty list — the block is not rendered. | L | decision «reviews/cases»; first deals (10.11) | Django: unpublished/without consent is not in the API; the API response without the client's name/phone; Playwright: the block appears only with a published case |
| 13.24 | **Landings by budget and electric** | «Авто з США до $10/15/20 тис. під ключ», «Пригон електромобіля» — from the already calculated landings, publication only with a calculation (as 10.10). Hubs brand/city are 9.9, Europe — stage 11 (11.6), do not duplicate. | L | 9.9, 13.20; ≥ 30 landings | Django: a page without calculations is not published; Playwright `seo.spec.ts`: in the sitemap, without thin content |
| 13.25 | **«Справедлива ціна» (three prices)** | On the landing/card: the auction rate, the turnkey total, the median of the same model in `local_listings` — with a date and «орієнтовно». Below the minimum sample the median is not shown. | L | 7.7b (C2C data), 11.3; owner's decision | Django: the median with a sample < N is not returned; Playwright: three figures with a date |
| 13.26 | **Home page after the lot catalog** | The block «Нові лоти дня» and step 1 «Обираєте лот» (`page.tsx:47–50`) → `/listings`; the calculator by a lot link/number. Only when `lots_enabled`. | L | 11.1, 11.3, 11.5, 2.11 | Playwright `module-flags.spec.ts`: when off there is no block and no links; lot photos by the mode of 2.11 |

Not duplicated (links): the catalog and parsers — 11.1–11.7; subscriptions and an alert with a calculation — 11.10; the channel — 11.9, 11.12; VIN check — 3.2b; `Vehicle`/`Offer` markup — 12.1; the calculator for agents — 12.2; `llms.txt` — 12.5; agent traffic — 12.6; a link to a calculation without personal data — 10.14/9.24; tracking — 2.10; the `/dealers` landing (05 §5) — when 2.9 is unfrozen.

## Critical path

1. **13.1** (metrics) → release and close the "before" window. The site is not in production yet (EC2 removed 2026-11-17, 10.4 ◐): if the launch comes before the redesign — the "before" window = 2 weeks on production; if not — the base will be the first 2 weeks after the launch with the old home page + quick wins, and the medium tasks go after.
2. In parallel, in one PR: **13.2 → 13.6**, **13.3, 13.4, 13.5, 13.7, 13.8, 13.9** (13.10 — when the owner fills in the details) (all S, they edit `page.tsx`/the header — do them sequentially in one branch so as not to conflict).
3. **13.11** (visible sections) — the foundation for **13.12, 13.13, 13.14** (can be done in parallel after 13.11).
4. **13.15** (request from the home page, 🔒) — the main conversion lever; right after 13.1, does not wait for 13.11.
5. The owner publishes the content → **13.17, 13.20, 13.19**; then **13.16** (after the decision on the tab).
6. **13.18** — when C2C is enabled (7.7b). The large **13.23–13.26** — by the owner's decisions.
Before closing each task — `docs/BRIEF.md` §5 (tests, build, tsc, Playwright success + error, ROADMAP/PROGRESS/LAUNCH_CHECKLIST).

## Owner's actions without code

- Publish in the admin 5–10 landings `/prigon/[slug]` right away, then up to 30 (2.16, 10.10). Only this will switch on the header item, the footer and `PopularModels`.
- Publish «Як працює пригон» (`ImportStep`) and the FAQ (`FaqItem`), fill in `about_text` («Про нас»).
- Fill in `site_settings`: phone, email, «ЄДРПОУ», address, `telegram_channel_url`; check `telegram_bot_username`. This switches on the details in the footer and `Organization` in JSON-LD.
- Connect Google Search Console (organic traffic for the queries «пригон … з США», «розмитнення калькулятор»).
- Close 2.19 with the broker (real rates) — after that the demo banners are removed.
- Collect 3+ real cases with written consent of the clients and photos with rights.

## Questions for the owner

1. **Main header button:** «Порахувати» (10.18, report 01) or «Залишити заявку» (report 05)? The director's recommendation: «Залишити заявку» after 13.15, the calculator — as a text item.
2. **Brand and item names:** «Каталог Україна» (decision 10.18) or «Купити в Україні»? «Пригон з США» or «Пригон авто з США»?
3. **Budget:** is there money for photos/designer/icons (3dicons are free) or do we make it only from what we have?
4. **Photos and rights:** our own photos of the imported cars, stock, or Wikimedia (as in the demo)? For the hero and cases.
5. **Reviews/cases:** are there real clients and consent to publication (13.23)?
6. **Viber:** is it needed as a second channel, which number/link (13.22)?
7. **Open price list of services** (timeline of payments, what is returned if the lot is lost): do we publish the figures or not?
8. **11.1 Copart/IAAI:** the way of getting lots and the photo rights — it blocks 13.26 and the wording «аукціони Copart/IAAI» on the home page.
9. **Default hero tab:** «Пригнати з США» or «Купити в Україні» (13.16)?
10. **Showing `[DEMO]` ads** on the home page before the launch or a threshold of N real ones (13.18)?
11. Is a mobile bottom tab bar needed or are the burger + `MobileActionBar` enough?
12. Should Europe be mentioned on the home page before 11.6 (now 0 mentions) and the wording «послугу надає партнер» — with the lawyer.

## Top-5 director's decisions

1. Metrics first (13.1), then any visible changes — otherwise the effect of the redesign cannot be proven.
2. The cheapest growth is content in the admin by the owner (landings, FAQ, «Як працює», details), not code.
3. Two goals on the home page: «Порахувати» and «Заявка менеджеру» (13.15); all other calculator CTAs — as text or removed.
4. Visibility of sections — one function (13.11) and an orphan test, so that a new feature is never lost again.
5. No invented figures and reviews: a block without real data is not shown; lots, cases and «three prices» — only after the decisions of 11.1 and the consents.
