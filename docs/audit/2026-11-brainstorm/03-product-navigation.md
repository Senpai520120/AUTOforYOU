# 03 — Navigation and visibility of features (product audit, 2026-11-28)

The owner's question: «на главной 4 ссылки на калькулятор, остального не видно» («the home page has 4 links to the calculator, the rest is not visible»). Comparison of «what the site can do» and «what the user sees». The code was not changed.

## 0. Short conclusion

- The complaint is confirmed, and in fact it is worse: in the state «as in production» (`.env.example`: all flags `false`, landings and «Як працює пригон» not published) **the visitor sees exactly one function — the calculator**. On the home page and in the header there are 5 entry points to `/calculator`, and the second card «Каталог Україна — незабаром» («coming soon») leads nowhere.
- There are three reasons:
  1. **Freeze flags** (deliberate): `LOTS/B2B/DEALERS/SHIPMENTS/C2C_*` = false. The backend answers 404 (`core/middleware.py:10-19`, `:65-77`).
  2. **Visibility depends on the content in the admin**: `/prigon` and `/how-it-works` are shown only if there are published records (`MobileNav.tsx:31`, `Footer.tsx:54-60`).
  3. **Real navigation holes**: pages that nobody links to even with the flag on (`/dealers/apply`, `/me/shipments`, partly `/listings`, `/b2b`), and the home page, which leads neither to the cabinet, nor to the request for the broker, nor to the Telegram bot.

## 1. Navigation components

| Component | File | What it contains |
|---|---|---|
| Header | `frontend/components/layout/Header.tsx` | logo, nav from `getNavLinks`, button «Порахувати» (`:60`), bell `/me/notifications` (`:65`), chat `/me/messages` only with `c2c.social` (`:74`), `/me` (`:82`), «Увійти/Реєстрація» (`:96-97`) |
| Nav links list | `frontend/components/layout/MobileNav.tsx:27-36` | `/ua` (if `c2c.enabled`), `/prigon` (if there are landings), `/calculator` (always), `/broker/leads` (broker/admin) |
| Burger | `MobileNav.tsx:45-102` | the same links + «Кабінет» (`:89`) / login-registration |
| Footer | `frontend/components/layout/Footer.tsx` | Telegram channel and bot (`:24-25`), «Як працює пригон», `/prigon`, «Про нас», FAQ (`:56-59`, all conditional), 5 legal pages (`:63-67`) |
| Cabinet | `frontend/app/me/MeDashboard.tsx:71-89` | 13 tiles. 4 C2C tiles are hidden without `c2c.social` (`:70`, `:86`). `/broker/leads` for the broker (`:87`) |

**No** items in the header for «Продати авто» (sell a car), «Як це працює» (how it works), «Відстежити авто» (track a car), «Для дилерів» (for dealers) and «Каталог лотів» (lot catalogue).

## 2. Route map (42 `page.tsx`)

Columns: H — header/burger, F — footer, M — main `app/page.tsx`, C — cabinet `/me`. «+» — the link exists, «c» — exists under a condition.

| Route | Access / flag | Purpose | H | F | M | C |
|---|---|---|---|---|---|---|
| `/` | public | home page | logo | – | – | – |
| `/calculator` | public | «turnkey» calculator + request form after the calculation (`CalcBreakdown.tsx:101,117`) | + ×2 | – | + ×3 | – |
| `/prigon` | public, only when there are published landings | index of SEO pages of models | c | c | c (`PopularModels`) | – |
| `/prigon/[slug]` | same | landing of a model: calculation, FAQ, request (`prigon/[slug]/page.tsx:91,108`) | – | – | c | – |
| `/how-it-works` | public, content `content` (`published`) | steps of the import + FAQ | – | c | **–** | – |
| `/about` | public, 404 without `about_text` (`about/page.tsx:26`) | about the company | – | c | – | – |
| `/terms` `/rules` `/refund` `/privacy` `/cookies` | public | legal documents | – | + | – | – |
| `/ua` | `C2C_ENABLED` (without it «Скоро» — «soon», `components/c2c/gates.tsx:30-41`) | catalogue of ads across Ukraine, «Зберегти пошук» (save search) (`ua/page.tsx:79`) | c | – | c (`page.tsx:154`) | – |
| `/local/[id]` | C2C | C2C card, favourites (`LocalListingDetail.tsx:102`), seller | – | – | – | – |
| `/local/new` | login + `C2C_PUBLIC_POSTING_ENABLED` | submit an ad | – | – | **–** | c (via «Мої оголошення») |
| `/local/[id]/edit` | login, owner | editing | – | – | – | c |
| `/sellers/[id]` | C2C (`sellers/[id]/page.tsx:55`) | seller profile | – | – | – | – |
| `/listings` | `LOTS_ENABLED` (`listings/layout.tsx:8`) | catalogue of US lots | **–** | **–** | **–** | – |
| `/listings/[id]` | `LOTS_ENABLED` | lot card, favourites (`ListingDetail.tsx:132`) | – | – | – | c (`me/leads/page.tsx:72`) |
| `/b2b` | login + verified dealer/admin + `B2B_ENABLED` (`b2b/layout.tsx:14`) | wholesale board | – | – | – | **–** |
| `/dealers/apply` | login + `DEALERS_ENABLED` (`dealers/layout.tsx:14`) | request to become a dealer | **–** | **–** | **–** | **–** |
| `/broker/leads`, `/broker/leads/[id]` | login, role broker/admin (API 403) | CRM of requests | c | – | – | c |
| `/login` `/register` | public | login/registration | + | – | – | – |
| `/password-reset`, `/confirm` | public | password reset | – | – | – | from `/login:99` |
| `/verify-email` | by the link from the email | email confirmation | – | – | – | banner |
| `/me` | login | cabinet | + | – | – | – |
| `/me/profile` `/security` `/data` | login | profile, password, personal data/deletion | – | – | – | + |
| `/me/notifications` | login | notifications | 🔔 | – | – | + |
| `/me/messages` | login + C2C social | correspondence | c | – | – | c |
| `/me/favorites` | login | favourites | – | – | – | + |
| `/me/saved-searches` `/me/deals` `/me/local-listings` | login + C2C social | searches, deals, my ads | – | – | – | c |
| `/me/leads` | login | my requests to the broker | – | – | – | + |
| `/me/calculations` | login | history of calculations | – | – | – | + |
| `/me/trusted-shops` | login | «Мої партнери» (My partners) (service stations etc.) | – | – | – | + |
| `/me/telegram` | login | linking the Telegram bot | – | – | – | + (and from `LocalListingForm.tsx:594`) |
| `/me/shipments` | login + `SHIPMENTS_ENABLED` (only API, the page is not closed) | container tracking | **–** | **–** | **–** | **–** |

## 3. Hidden functionality

### 3.1 Flags (backend `core/settings.py:283-300`, the front end learns them via site-settings `frontend/lib/types.ts:569-572`, `frontend/lib/c2c.ts:10-20`)

| Flag | What it closes | Why (ROADMAP) |
|---|---|---|
| `LOTS_ENABLED` | `/listings`, lots in the bot (`telegram_bot/handlers.py:74`, `tasks.py:33`) | 3.3 frozen, a source of lots is needed. Blocker of audit B13 (public `seller` pk). Plus 11.1: legal question of Copart/IAAI ToS |
| `B2B_ENABLED`, `DEALERS_ENABLED` | `/b2b`, `/dealers/apply` | 2.9 frozen |
| `SHIPMENTS_ENABLED` | `/api/v1/shipments/`, `/api/v1/auth/me/shipments/` | 2.10 frozen. Blocker E8: other people's VINs/photos visible to an observer |
| `C2C_ENABLED` / `C2C_PUBLIC_POSTING_ENABLED` / `PAYMENTS_ENABLED` | `/ua`, `/local/*`, `/sellers/*`, messages, deals, saved searches, promos | 6.7: wave 2, «seeding» mode |
| `VIN_REPORTS_ENABLED` | paid VIN reports | 3.2a |

There are no `NEXT_PUBLIC_*` flags for features (only `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SITE_URL`). Everything is switched through the backend without rebuilding the front end. This is good.

### 3.2 Done and not behind a flag, but not visible (priority to show)

| P | Function | Where it is | Problem |
|---|---|---|---|
| **P1** | Request to the broker («підбір під ключ» — selection turnkey) — the main business conversion | only after the calculation (`CalcBreakdown.tsx:101,117`) and on the landing | there is no CTA «Залишити заявку / Підібрати авто» (leave a request / select a car) on the home page. A client who does not want to calculate by himself cannot become a lead |
| **P1** | «Як працює пригон» + FAQ (`content`) | footer, conditionally (`Footer.tsx:56,59`), link from the calculator (`CalculatorHowWeCount.tsx:34`) | the block «Як це працює» on the home page (`page.tsx:181-203`) hardcodes 4 steps and does not link to `/how-it-works`. There is no item for it in the header |
| **P1** | Model landings `/prigon/[slug]` (`landings`) | header/footer/home page only with `hasLandings` | if there are no published pages in the admin, the section does not exist. Content is needed, not code |
| **P2** | Telegram bot (`telegram_bot`: `/start` deep-link, `/latest`, contact) and channel | only a small text in the footer details (`Footer.tsx:24-25`), `/me/telegram` | there is no block «Підпишіться» (subscribe) on the home page or in the calculator. This is a free retention channel |
| **P2** | Cabinet: history of calculations, my requests, statuses (`/me/calculations`, `/me/leads`) | only tiles on `/me` | an anonymous user does not know why to register. There is no promise «збережемо розрахунок і статус заявки» (we will save the calculation and the request status) next to the calculator |
| **P2** | Favourites (`favorites`) | the heart only on lot cards and C2C cards (both behind flags) | with closed flags the tile `/me/favorites` in the cabinet is always empty. A dead end |
| **P3** | Notifications (`notifications`) | bell in the header | works, OK. Without C2C and lots there is almost nothing to notify about |
| **P3** | `/me/trusted-shops` «Мої партнери» | only in the cabinet | a non-obvious function without an explanation of its value |

### 3.3 Behind a flag and without an entry point even after switching on (fix before unfreezing)

| Function | Fact | What is needed |
|---|---|---|
| Container tracking `/me/shipments` (`shipments`) | not a single incoming link (grep over `app/`, `components/`). The tile in `MeDashboard.tsx:71-84` is absent. At the same time the home page promises «Контейнер відстежується в особистому кабінеті» (`app/page.tsx:67`). The page is not closed by `requireModule`: with the flag off it shows an ErrorState instead of 404 | a tile in `/me` by `shipments_enabled` + `requireModule('shipments')` in the layout. Until it is switched on, remove the promise from the home page |
| Dealer request `/dealers/apply` | not a single link from anywhere | a link «Для дилерів» (for dealers) in the footer/cabinet by `dealers_enabled` |
| B2B board `/b2b` | the only link is in `WholesaleHint.tsx:25`, which is visible only on `/listings` (also behind a flag) | a tile in `/me` for `is_verified_dealer` |
| Lot catalogue `/listings` | not in the header, nor on the home page, nor in the footer, even with `LOTS_ENABLED=true`. Links only from `/me/leads:72`, `sitemap.ts` | a header item «Авто з США» by `lots_enabled`. Step 1 of the home page «Обираєте лот» (`page.tsx:47-50`) must lead there |
| C2C submission `/local/new` | entry only from `/ua` (`ua/page.tsx:82`, `LocalCatalogGrid.tsx:57`) and the cabinet. On the home page only the text «Подати своє — безкоштовно» inside the `/ua` card (`page.tsx:163`) | a button «Продати авто» in the header with `postingEnabled` |

## 4. Duplicates and dead ends

### 4.1 CTAs to the calculator: not 4 but 5 (on desktop all are visible at once)

1. `frontend/components/layout/Header.tsx:60`: button «Порахувати» (`PRIMARY_CTA_LABEL`, `lib/labels.ts:39`).
2. `frontend/components/layout/MobileNav.tsx:32`: nav item «Калькулятор», rendered in the header via `Header.tsx:49`. With C2C off and without landings this is the **only** menu item, and it stands next to the button from item 1.
3. `frontend/app/page.tsx:120`: hero «Порахувати вартість».
4. `frontend/app/page.tsx:140`: card «Імпорт з аукціонів США» in «Два напрямки» leads to the calculator, not to a description of the service, the catalogue or `/prigon`.
5. `frontend/app/page.tsx:229`: «Відкрити калькулятор» in «Що входить у розрахунок».

Plus `how-it-works/page.tsx:76` and `LeadCta` on the landings. The duplicates of items 1+2 in the header and item 4 are pointless. The hero and the bottom CTA are a normal pair.

### 4.2 Orphans (no incoming links from the UI)
- `/dealers/apply` (a complete orphan), `/me/shipments` (a complete orphan).
- `/listings` (only from the cabinet and sitemap), `/b2b` (only from the orphan `/listings`).
- `/verify-email`, `/password-reset/confirm`: orphans by design (reached from the email), this is normal.

### 4.3 Stubs and dead ends
- The card «Каталог Україна — незабаром» (`app/page.tsx:169-175`): not clickable, takes half of the block «Два напрямки». In production this is 50% of the «directions» of the home page.
- `/ua`, `/local/*` with C2C off: `ComingSoon` (`components/c2c/gates.tsx:41`). There are no links to them when it is off, OK.
- `/me/favorites` with lots and C2C closed: always empty. `/me/leads` → «Переглянути лот» (view the lot) is hidden by the flag (`me/leads/page.tsx:71`), OK.
- `/dealers/apply`, `/b2b`, `/listings` with the flag off: 404 through `requireModule`, correct. `/me/shipments` with it off: an API error instead of 404, incorrect.

## 5. User paths (production state: flags off)

**A. Buyer of a car from the USA** (the main audience)
Home page → «Порахувати» → calculator → after the calculation the request form. The path exists, but:
- the user gets lost if he has not yet chosen a lot: step 1 «Знаходите авто на Copart або IAAI» (you find a car on Copart or IAAI) gives neither a link nor a selection. «Хочу Camry до $15k» (I want a Camry up to $15k) → only `/prigon`, and it may be hidden;
- trust (how it works, FAQ, about us, reviews) — only in the footer and only when content is published;
- after the request he does not know where to look at the status: nothing about `/me/leads` and tracking on the home page, although step 4 promises a cabinet.

**B. Buyer of a car in Ukraine (C2C)**
With `C2C_ENABLED=false` there is no path: the card «незабаром» (soon) without a subscription «повідомити про запуск» (notify about the launch) (bot/email). When on: header «Каталог Україна» → `/ua` → filters, «Зберегти пошук» → `/local/[id]` → phone/chat. The path is normal. In the «seeding» mode the buttons «Зберегти пошук» and «Подати» are hidden correctly (`ua/page.tsx:75-76`), but the buyer is not told that searches and chat will appear later.

**C. Private seller**
There is no «Продати авто» in the header or on the home page. The only hint is a phrase in the `/ua` card. Then `/ua` → «Подати» → login → `/local/new`. In seeding there is no submission at all, and the seller is not told how to submit through a manager. **Lost on the home page right away.**

**D. Dealer / broker**
- Dealer: «Для дилерів» is nowhere, `/dealers/apply` cannot be found. After verification `/b2b` is visible only as a hint on the closed `/listings`. **There is no path.**
- Broker (internal role): «Заявки» (requests) in the header and a tile in the cabinet (`MobileNav.tsx:34`, `MeDashboard.tsx:88`). The path exists.

## 6. Recommendations on the navigation structure

1. **Header, one source `getNavLinks`.** Items by intention, not by tool:
   «Пригон з США» (→ `/prigon` or the service page; with `lots_enabled` a submenu «Лоти») · «Каталог Україна» (with C2C) · «Як це працює» (with published) · «Калькулятор».
   Remove the duplicate: keep the button «Залишити заявку» (lead) or «Порахувати», but not both with the same href. With C2C+posting add the button «Продати авто».
2. **Home page.** Hero: 2 CTAs — «Порахувати вартість» and «Підібрати авто з менеджером» (anchor to `LeadForm`). Lead the card «Імпорт» in «Два напрямки» to `/prigon`/`/how-it-works`. Replace the card «незабаром» with a subscription (bot/channel) or remove it. Link the block of steps to `/how-it-works`. Remove the phrase about container tracking while `SHIPMENTS_ENABLED=false`. Add a block «Telegram-бот» and «Особистий кабінет: розрахунки й статус заявки» (personal cabinet: calculations and request status).
3. **Footer.** Columns «Покупцям / Продавцям / Дилерам / Компанія / Документи». «Для дилерів» → `/dealers/apply` by `dealers_enabled`.
4. **Cabinet.** Tiles by flags: `/me/shipments` (shipments), `/b2b` (verified dealer + b2b), «Стати дилером» (become a dealer) (dealers, not a dealer yet). Hide `/me/favorites` while there are neither lots nor C2C.
5. **Technical debt.** `requireModule('shipments')` for `/me/shipments`. A single function «visible sections» (flags + role + published content) for the header, footer, home page and cabinet, so that a new feature does not become an orphan. Test audit: each `page.tsx` either has an incoming link or is in an explicit allowlist (emails, legal).
6. **Content (no code, decided by the owner):** publish in the admin «Як працює пригон», FAQ, «Про нас» and 5–10 landings `/prigon`. Only this will add 3–4 sections to the header and footer.
