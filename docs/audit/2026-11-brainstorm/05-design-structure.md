# 05 — Target site structure (product design, 2026-11-28)

Basis — the summary audit `../2026-11-site-brainstorm.md` and reports 01, 03, 04. Palette and components — «Графіт і лайм» (`docs/design/DESIGN_SYSTEM.md`), shadcn `NavigationMenu` / `Sheet` / `Tabs`. The code was not changed.
Priority: **S** — fast (hours, 1–2 files), **M** — medium (1–3 days), **L** — large (after the owner's decisions). «Owner» — depends on a decision or content of the owner.

## 0. Principles
1. Items by **intentions** («import», «buy here», «sell», «understand»), not by tools.
2. **One entry point to the calculator in the header.** The main action of the header is a **request** (lead), not the calculator.
3. **Nothing empty.** A section without data (flag off, content not published) is not drawn; if the scenario breaks without it, we show a useful replacement (subscription, request, link to a neighbouring section), not «незабаром» (coming soon).
4. A single source of visibility `getVisibleSections(flags, role, content)` for the header, burger, footer, home page and `/me` (recommendation 03 §6.5) — otherwise new sections will become orphans again.
5. Nothing invented: numbers only from the API, reviews only real ones.

## 1. Header — M

### Desktop (≥ 1024 px)
```
┌──────────────────────────────────────────────────────────────────────────────────┐
│ [AUTOforYOU]  Пригон з США ▾   Купити в Україні   Як це працює   Калькулятор      │
│                                         [Продати авто]  🔔  💬  (A▾)  [Залишити заявку] │
└──────────────────────────────────────────────────────────────────────────────────┘
 Пригон з США ▾ (NavigationMenu):  Популярні моделі → /prigon · Лоти аукціонів → /listings*
                                   Як працює пригон → /how-it-works · Відстежити авто → /me/shipments*
```
| Element | Where to | Shown when | If absent |
|---|---|---|---|
| «Пригон з США» | `/prigon` (hub, §5) | always | hub without landings = service page + request; submenu — only live items |
| «Купити в Україні» | `/ua` | `c2c.enabled` | item hidden (not «Скоро») |
| «Як це працює» | `/how-it-works` | `content` published | leads to the anchor `/#how` of the home page (the 4 steps are always there) |
| «Калькулятор» | `/calculator` | always | — the **only** link to the calculator in the header, a text item |
| «Продати авто» | `/sell` (§5) | always | with posting off — the page «через менеджера / повідомити про запуск» (through a manager / notify about the launch) |
| 🔔 / 💬 | `/me/notifications`, `/me/messages` | logged in; 💬 with `c2c.social` | hidden; the badge counter only when > 0 |
| (A▾) avatar | cabinet menu | logged in | anonymous: «Увійти» (login) (ghost) |
| **«Залишити заявку»** | `LeadDialog` / `/#lead` | always, lime primary | — |

The button «Порахувати» is to be **removed** from the header (duplicate of `Header.tsx:60` + `MobileNav.tsx:32`). For the broker/admin the item «Заявки» (requests) moves into the avatar menu.

**Avatar menu (DropdownMenu):** «Мій кабінет» (my cabinet) · «Мої заявки» · «Мої розрахунки» · «Обране»* · «Мої оголошення»* · «Повідомлення»* · «Telegram-сповіщення» · — · «Заявки клієнтів» (client requests) (broker/admin) · «Оптова дошка» (wholesale board) (verified dealer + b2b) · «Адмінка» (admin panel) (is_staff) · — · «Профіль і безпека» · «Вийти». (* — by flags as in §3.)

### Mobile (360 px)
```
┌────────────────────────────────────┐   Sheet (from the right, full height):
│ [AUTOforYOU]          🔔  (A)  ☰  │   ┌───────────────────────────┐
└────────────────────────────────────┘   │ Пригон з США            › │
 one row, 56 px, no wrapping              │ Купити в Україні*         │
                                          │ Продати авто              │
 sticky bottom bar (only on the           │ Як це працює              │
 home page / landing / calculator):       │ Калькулятор               │
┌────────────────────────────────────┐   │ ───────────────           │
│ [ Залишити заявку ]   [✈ Telegram] │   │ Кабінет / Увійти          │
└────────────────────────────────────┘   │ [ Залишити заявку ]       │
                                          └───────────────────────────┘
```
The logo — a sign + a short word (≤ 120 px). 🔔 and the avatar — only for a logged-in user; an anonymous user sees «Увійти» as an icon. The bottom bar — reuse `MobileActionBar` / `LandingMobileBar` (the metric `mobile_bar_click` already exists). The Telegram button — only when `telegram_channel_url` / `TELEGRAM_BOT_USERNAME` is filled in. Priority: **S** (one row + Sheet), the bar **S**.

## 2. Home page — from top to bottom

**Decision on the calculator:** on the home page there are **exactly 2 links** to `/calculator`, including the header: the header item «Калькулятор» + the CTA of the tab «Пригнати» in the hero. The block «Приклад розрахунку» leads to a request («Хочу таке авто» — I want such a car), the popular models — to landings (they have their own calculation), the bottom CTA — the request. Reason: the calculator is a tool, not the goal of the business; the goal is the request. Five identical CTAs blur the choice (A2), and there is no second goal (a lead without an independent calculation) at all now.

```
┌ Demo banner (only is_demo, §4) ─────────────────────────────────┐
│ HERO  [ Пригнати з США | Купити в Україні* ]                     │
│  H1 «Пригон авто з США та Європи під ключ» + subtitle            │
│  tab 1: [Порахувати вартість] (ghost: Підібрати з менеджером)   │
│  tab 2: search make/model/budget → [Знайти] (/ua?…)              │
├ Strip of figures: NBU rate · ads in Ukraine* · models with calc. │
├ Fresh ads in Ukraine* (6 cards, photo first) → /ua               │
├ Example of a calculation (breakdown «like a receipt») → [Хочу таке авто] │
├ Popular models (landings) → /prigon/[slug]                        │
├ How it works (4 steps) → /how-it-works                            │
├ Sell a car (C2C) → /sell                                          │
├ Telegram: channel + bot                                           │
├ Request «Підберемо авто під ваш бюджет» (#lead)                   │
├ Reviews (real ones only)                                          │
└ FAQ (5 questions) → /how-it-works#faq                             ┘
```

| # | Section | Purpose | Data source (checked) | CTA (one goal) | Empty / flag off | P | Owner |
|---|---|---|---|---|---|---|---|
| 1 | Hero with `Tabs` | choice of path in 1 click, our differentiator | `site-settings` (C2C flags, `frontend/lib/c2c.ts`) | «Пригнати»: «Порахувати вартість»; «Купити»: «Знайти» | C2C off → no tabs, one hero «Пригон»; ghost button «Підібрати з менеджером» → `#lead` | M | — |
| 2 | Strip of real figures | «liveliness» and trust (Refero: Wise) | NBU rate — `pricing/nbu.py`, already `fetchUsdRate()` in `page.tsx:97`; number of ads — `count` from `GET /api/v1/local/listings/?page_size=1`; number of landings — `GET /api/v1/landings/`; broker's response time — `lead_response_hours` (`site_settings`) | no CTA | show only non-empty figures; < 2 figures → strip hidden. No invented «1000+ clients» | S | — |
| 3 | Fresh ads | real cars and photos on the first scroll | `GET /api/v1/local/listings/?ordering=-created_at&page_size=6` (TOP/bump counted in `filters.py:158`) | «Усі оголошення» (all ads) → `/ua` | C2C off or < 3 ads → no section; instead a card «Каталог по Україні скоро: повідомимо в Telegram» (catalogue of Ukraine soon: we will notify in Telegram) only if there is a link to the bot | M | C2C flag, seeding |
| 4 | Example of a calculation | show price transparency «like a receipt» (Mobbin checkout) | snapshot of `calculation` of the first published landing (`LandingDetailSerializer`, `CALCULATION_FIELDS`) — not computed on the fly | «Хочу таке авто» → `#lead` with the model pre-filled | no landings → no section (do not draw a fake example) | M | 1 landing |
| 5 | Popular models | SEO internal linking and entry «хочу Camry» (I want a Camry) | `GET /api/v1/landings/` (already `PopularModels`, `page.tsx:206`) | card → `/prigon/[slug]`; «Усі моделі» → `/prigon` | no landings → no section | S | 5–10 landings |
| 6 | How it works | remove the fear of the process | `GET /api/v1/content/how-it-works/` (fallback — the current 4 steps from the code, without the promise of tracking when `shipments_enabled=false`) | «Детальніше» (more) → `/how-it-works` | not published → hardcoded steps without a link | S | text |
| 7 | Sell a car | second market — sellers | flag `C2C_PUBLIC_POSTING_ENABLED`, `listing_moderation_hours` | «Подати оголошення» → `/sell` | posting off → «Продати через менеджера» → `#lead`; C2C off → no section | S | flag |
| 8 | Telegram | a free retention channel | `telegram_channel_url`, `TELEGRAM_BOT_USERNAME` | «Підписатися» (channel) / «Відкрити бот» (open the bot) | both empty → no section | S | links |
| 9 | Request from the home page | lead without an independent calculation | `POST /api/v1/leads/` (AllowAny, throttle, honeypot); a new `LeadSource.HOME` is **needed** — now only `calculator/listing/landing` | «Надіслати заявку» (send request) | always; after sending — «Відповімо за N год» (we will reply within N h) (`lead_response_hours`) + link to `/me/leads` | M | — |
| 10 | Reviews | social proof | no model yet; suggest `content.Testimonial` (published, photo with consent) | «Усі відгуки» (all reviews) | **until there are real reviews there is no section at all**, no stubs or fish | L | real reviews, consents |
| 11 | FAQ | SEO + objections | `GET /api/v1/content/faq/` (first 5) | «Усі питання» → `/how-it-works#faq` | no entries → no section | S | texts |

Rhythm (A10): alternate the background `bg` / `muted` / graphite band (figures, Telegram); one lime button per screen. The «before» metrics (A9): `home_visit`, CTA click with `block=<id>`, `telegram_click` — add to `MetricKey` before the redesign (**S**).

## 3. Footer and cabinet

### Footer — M
```
┌ Покупцям ─────────┬ Продавцям ─────────┬ Дилерам ──────────┬ Компанія ─────────┐
│ Пригон з США      │ Продати авто       │ Стати дилером*    │ Про нас*          │
│ Популярні моделі* │ Мої оголошення*    │ Оптова дошка*     │ Контакти, реквізити│
│ Купити в Україні* │ Правила оголошень  │ (column hidden,   │ Telegram-канал*   │
│ Калькулятор       │ Як перевірити авто │  if both links    │ Telegram-бот*     │
│ Як це працює*     │                    │  are hidden)      │                   │
│ FAQ*              │                    │                   │                   │
├───────────────────┴────────────────────┴───────────────────┴───────────────────┤
│ Умови · Правила · Повернення · Конфіденційність · Cookies   © 2026  Реквізити ФОП │
└──────────────────────────────────────────────────────────────────────────────────┘
```
`*` — by flag/content: «Стати дилером» → `/dealers/apply` with `dealers_enabled`; «Оптова дошка» → `/b2b` with `b2b_enabled` + verified dealer; «Про нас» with `about_text`; «Як перевірити авто» — the text `listing_check_tips`. Mobile 360: columns → `Accordion`, the legal row — in 2 lines. The demo text from the footer is to be removed (§4).

### Cabinet `/me` — S/M
Tiles grouped; a tile without data shows an empty state with an action, not «0».
| Group | Tile | Show condition | Empty → |
|---|---|---|---|
| Import | My requests `/me/leads` | always | «Залишити заявку» |
| | My calculations `/me/calculations` | always | «Порахувати» |
| | Car tracking `/me/shipments` | `shipments_enabled` (+ `requireModule`, currently an orphan) | — |
| Ukraine | My ads, Saved searches, Messages, Deals | `c2c.social` | «Подати оголошення» |
| General | Favourites | lots **or** C2C enabled (otherwise an eternal dead end) | «Переглянути каталог» (view the catalogue) |
| | Notifications, Telegram, My partners | always (for partners — a caption «навіщо» (why)) | «Підключити бот» (connect the bot) |
| Roles | Client requests | broker/admin | — |
| | Wholesale board `/b2b` | verified dealer + `b2b_enabled` | — |
| | Become a dealer `/dealers/apply` | `dealers_enabled` and not a dealer | — |
| Account | Profile, Security, My data | always | — |

## 4. Demo banner «Тестові тарифи» (test tariffs) — S
- **Remove** from the hero (`page.tsx:126-128`) and the footer (`Footer.tsx:73-75`): the first screen must not say «don't trust the figures».
- **Show next to the figures**, only when `is_demo=true` (`GET /api/v1/pricing/rates/` → `is_demo`, the text from `demo_banner` — already editable in the admin): above the calculator total, in the block «Приклад розрахунку», in the landing calculation, in the breakdown in `/me/calculations`.
- Look: `Alert` warning, compact, icon ⓘ, no ⚠ in the heading.
- Default text (Ukrainian, for `demo_banner`):
  **Heading:** «Орієнтовний розрахунок на тестових ставках»
  **Text:** «Ставки ще уточнюються, тому суми можуть відрізнятися від фінальних. Точну вартість менеджер підтвердить у заявці — безкоштовно.» + link «Залишити заявку».
- When `is_demo=false`, only the permanent caption «Розрахунок орієнтовний» (the calculation is approximate) remains (`is_estimate: true` — customs clearance is marked «ПРОВЕРИТЬ» (to be checked)).

## 5. New pages and sections
| Page | Why | Content | Dependency | P |
|---|---|---|---|---|
| Hub `/prigon` (extend the index) | landing «пригон авто з США», entry from the header | H1 of the service, stages, grid of models, example of a calculation, request, FAQ; «з Європи» — as a separate block | texts, 5–10 landings; Europe — the owner's decision whether there is such a service | M |
| `/sell` «Продати авто» | the seller's path (now lost on the home page) | benefits, 3 steps, moderation N h, CTA «Подати» → `/local/new`; with posting off — «через менеджера» → request | flag `C2C_PUBLIC_POSTING_ENABLED`; `listing_moderation_hours` | S |
| `/contacts` | trust, details | phone, email, messengers, `site_settings` details | filled-in details | S |
| `/dealers` (landing) | dealer's entry before `/dealers/apply` | terms, B2B board, request | `DEALERS_ENABLED`, decision on 2.9 | M |
| `/reviews` | cases «calculation vs fact» | real reviews and cases | real reviews with consent; content model | L |
| Hubs `/prigon/marka/[brand]`, «до $10k», «електро» (electric) | SEO of the long tail (04) | aggregates of landings | ≥ 3 landings per hub | L |
| `/vin` «Перевірити VIN» — **future only** | the mandatory minimum of the market | VIN → decoder (`/api/v1/vehicles/<vin>/decode/` already exists) → report | `VIN_REPORTS_ENABLED`, provider, payment, legal 11.1 | L |
| Catalogue of lots in the header — **future** | the main product of the market | `/listings` in the submenu «Пригон з США» | `LOTS_ENABLED`, 11.1 (Copart/IAAI ToS, photo rights) | L |
| Viber button | the market more often writes in Viber | in the bottom bar next to Telegram | the owner's Viber account | S |

## 6. Order
1. **Without code (owner):** landings, «Як працює», FAQ, «Про нас», details, Telegram links — these switch on sections 5, 6, 8, 11, the footer, the header item.
2. **S:** the «before» metrics; the header in 1 row at 360 + `Sheet`; remove the duplicate «Порахувати»; the demo banner next to the figures; the strip of figures; `/sell`; `requireModule('shipments')`.
3. **M:** the header by intentions + the avatar menu; the hero with `Tabs`; fresh ads; example of a calculation; request from the home page (`LeadSource.HOME`); the footer in columns; `getVisibleSections` + a test for orphans.
4. **L:** reviews, hubs, VIN, lots — after the owner's decisions.
