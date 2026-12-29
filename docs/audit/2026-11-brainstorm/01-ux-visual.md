# 01. UX and visuals of the home page — audit (brainstorm 2026-11)

Date: 2026-11-28. Role: UX/visual designer. Code not changed.
Sources: owner's screenshots (hero, «Два напрямки», 4 steps, «Що входить у розрахунок», footer), `frontend/app/page.tsx`,
`frontend/components/layout/{Header,MobileNav,Footer}.tsx`, `docs/design/DESIGN_SYSTEM.md`, `docs/design/research/01–03`,
`docs/SPEC_IMPORT_CATALOG_2026-11.md` §H, ROADMAP 11.13–11.15, PROGRESS (11.14a, 2.8).
Local stack (2026-11-28): `c2c_enabled=true`, `c2c_public_posting_enabled=true`, `lots/b2b/dealers/shipments_enabled=false`,
published landings 0 (`/api/v1/landings/` → `[]`), in `/api/v1/local/listings/` 10 demo ads with photos.

## 1. What is wrong (with the reason)

### 1.1 The home page is an advertising leaflet for one calculator
- 4 entries to `/calculator` on one screen and just below: header «Калькулятор» (`MobileNav.tsx:32`) + lime button «Порахувати»
  (`Header.tsx:55-61`), hero «Порахувати вартість» (`page.tsx:119-124`), the card «Імпорт з аукціонів США» also leads to
  `/calculator` (`page.tsx:140`), «Відкрити калькулятор» (`page.tsx:228-230`). Total 5 links, 2 of them in the header next to each other.
  Reason: after the lots were frozen (2.8, `PROGRESS.md:895`) the «main product» remained the calculator, and all CTAs converged on it.
  Consequence: the user does not understand what else is on the site; the repeated CTAs lose their value («wallpaper button»).
- The card «Імпорт з аукціонів США» in the block «Два напрямки» promises a catalogue, but leads to the calculator — the expectation does not match
  the result (`page.tsx:140-152`).

### 1.2 Not a single real object on the page
- The home page has no photo and no car at all (`PROGRESS.md:719`: «На главной изображений нет»). The only visual is a semi-transparent
  ship icon in the corner of the hero (`page.tsx:106-110`); in the screenshot it is cut off and looks like an artifact.
- Live data exists but is not shown: 10 ads `/ua` with photos, the NBU exchange rate (hidden in small text below the button,
  `page.tsx:231-236`), popular models (`PopularModels` — the section disappears completely when the list is empty, `page.tsx:206`,
  `PopularModels.tsx:20`). For a marketplace this is the main failure: "liveness" = cars, prices, dates.
- No numbers and no social proof: neither «N авто в каталозі», nor «середня економія», nor an example calculation, nor reviews/cases.

### 1.3 Rhythm and density
- All sections are identical white `Card`s in a grid on a grey background, `space-y-16` (`page.tsx:102`): 4 blocks in a row of the same weight,
  there is nothing for the eye to catch on. Only the hero is dark; below there is not a single contrasting «band».
- The hero is tall (≈530 px on 1080p), but contains 1 heading, 1 line of list and 1 button — a lot of emptiness, nothing on the right or left
  (centred composition without a visual). The banner «⚠ Тестові тарифи» in the hero is the first thing read after the button
  (`page.tsx:126-130`), and it is duplicated in the footer (`Footer.tsx:73-77`).
- «Два напрямки»: two cards with a 48 px icon and two lines of text taking half a screen each — empty and, visually, not clickable
  (no arrow/button, only hover).
- «Що входить у розрахунок» — 8 check marks without numbers (`page.tsx:72-81`; the numbers were removed on purpose, `PROGRESS.md:1369`).
  Without an example sum this is text that nobody reads.
- The heading «Два напрямки» is internal jargon, not a promise to the user.

### 1.4 Header and navigation
- Desktop (`MobileNav.tsx:27-36`): «Каталог Україна», [«Пригон авто з США» — only when landings exist], «Калькулятор».
  Right now the header has 2 items, and one of them duplicates the lime button.
- Missing items: «Як працює пригон» and FAQ (only in the footer, `Footer.tsx:56-59`), «Продати авто» / «Подати оголошення»
  (with `c2c_public_posting_enabled=true` posting is open, but there is no item for it in the header), «Telegram-бот», «Про нас».
- A logged-in user sees `user` (part of the email, `Header.tsx:82-84`) — it is a link to the cabinet, but visually it does not
  look like a menu/avatar; «Обране», «Мої розрахунки», «Мої оголошення» are not available from the header.
- Mobile (`MobileNav.tsx:83-97`): the same short list + «Кабінет/Вийти». The lime button «Порахувати» and the burger share the narrow row
  with «Увійти/Реєстрація» (`Header.tsx:95-98`) — at 360 px the header wraps into 2 lines (`flex-wrap`).
  There is no bottom tab bar, although the landing already has `LandingMobileBar`.

### 1.5 Footer
- A centred column of 4 rows of small text (`Footer.tsx:30-78`): brand, slogan, «Telegram-бот», legal links.
  There are no columns «Покупцям / Продавцям / Компанія / Допомога», no catalogue and no calculator, no social/bot icons.
- The company details are empty (in site-settings everything is `""`) — the footer looks «unfinished»; for trust in an import service (money, prepayment)
  this is critical.

### 1.6 What is done well (do not break)
- Tokens, contrast, focus, `min-h-11` for links, `data-on-dark` — a strong base (`DESIGN_SYSTEM.md`).
- The palette «Графіт і лайм» reads as premium; Manrope with Cyrillic; uniform icon stroke.
- The flags logic is right: blocks of frozen modules are not rendered.

## 2. What to take from the owner's references (`docs/design/research/`)

| Resource | What to take for the home page | Limitation |
|---|---|---|
| **Mobbin** (02, §1) | Patterns «photo-first catalogue», carousel of cards, quick-filter chips, «search at the top» in the header, cost breakdown as in an e-commerce checkout | Structure only, not screenshots; the licence is unclear |
| **Refero Styles** (01, §1) | Structure of the main marketplaces/fintech (Wise, Ramp, Mercury — named in the research): trust numbers under the hero, «example of a calculation» instead of a list of articles | Without brand elements |
| **shadcn/ui** (01, §2) | `Tabs` for the switch «США / Україна» in the hero, `Sheet` for the mobile menu (now a hand-made panel), `NavigationMenu` for «Покупцям/Продавцям», `Badge` for statuses «В дорозі» | Risk of «like any shadcn site» — photos and numbers are needed |
| **tweakcn** (01, §3) | Already worked out (palette). The second level of surfaces (`muted`/dark band) can be taken for the rhythm of sections | — |
| **21st.dev** (03, §2) | Point use: hero with search, testimonials block, card feed, «stats» strip, pricing-like block «example of a calculation» | Limit 2 copies/day, check Tailwind 4/Next 16 |
| **3dicons.co** (03, §1) | 3–5 3D icons (ship, document, key, shield) for the 4 steps and empty states instead of flat lucide — immediately «livelier» | Check the CC0 licence manually; WebP 128–256 px |
| **Storybook** (03, §3; 11.15) | Each new block of the home page — a story with fixtures `frontend/stories/fixtures/`, a11y add-on | — |

The main conclusion from the research: shadcn gives neatness, but uniqueness and «liveliness» are given by **content** — photos, prices, numbers.
This is written directly in the risks of shadcn (01, §2: «all components look the same»). Right now the home page has fallen exactly into this risk.

## 3. Proposals for blocks and navigation

Order of the home page (top to bottom), with flags. All blocks — only from real functionality; with empty data the block is hidden.

### P1 — make first (maximum effect, the data already exists)
1. **Hero with two scenarios instead of one button.** A switch (`Tabs`) «Пригон з США» / «Купити в Україні»:
   - the USA tab: a mini calculator form (lot price + fuel type + engine volume) → «Порахувати» leads to `/calculator?…`
     with pre-filled fields; this is the ONLY calculator CTA in the body of the page;
   - the Ukraine tab (with `c2c.enabled`): search make/model/price up to → `/ua?…`.
   On the right/in the background — a real photo of a car (from the demo ads or a licensed one), instead of the cut-off ship icon.
2. **«Свіжі оголошення по Україні»** (with `c2c.enabled`): a horizontal feed of 4–8 cards from `/api/v1/local/listings/`
   (photo, make/model/year, price, city) + «Дивитися всі N →». Reuse the card from `LocalCatalogGrid`.
3. **Stats strip** on the dark background right under the hero: «N оголошень», «курс НБУ сьогодні: 41,xx грн/$»
   (already loaded, `page.tsx:40-43`), «8 статей у розрахунку», «від X днів доставки» (if there is data). Only real
   numbers from the API; no invented «1000 satisfied clients».
4. **Remove duplicate CTAs**: keep one lime button «Порахувати» in the header; remove the item «Калькулятор» from the navigation
   (or the other way round); lead the card «Імпорт з США» to `/prigon` or `/how-it-works`, not to the calculator; replace «Відкрити калькулятор» at the bottom with the block from P2.5. Goal: ≤2 calculator CTAs per screen.
5. **Navigation**: «Купити в Україні» (`/ua`), «Пригон з США» (`/prigon`, if empty — `/how-it-works`), «Як це працює»,
   «Продати авто» (`/local/new`, when `postingEnabled`), lime «Порахувати». For a logged-in user — an avatar menu («Кабінет»,
   «Мої розрахунки», «Обране», «Мої оголошення», «Telegram», «Вийти»). Mobile — `Sheet` from shadcn + the same items.

### P2 — next iteration
6. **«Приклад розрахунку»** instead of the list of check marks: one real car (e.g. Toyota Camry 2019, 2.5 petrol) and a breakdown of sums in the style of a checkout (Mobbin): lot → fees → delivery → customs → total, badge «Орієнтовно» (`is_estimate`),
   button «Порахувати своє авто». Calculate on the server with the same service as the landings (`landings/services.py`), not hardcoded.
7. **«Популярні моделі»** with photos and the price «під ключ від …» (landings `/prigon/[slug]`) — as soon as the owner publishes
   3–6 pages. Right now the block is empty → publishing the landings = direct growth of the home page.
8. **«Ваш кабінет»** (teaser for anonymous users): 3 mini tiles «Збережені розрахунки», «Обране й збережені пошуки»,
   «Сповіщення в Telegram» → «Створити акаунт». For a logged-in user — «Продовжити»: the last calculation / new results of a saved search.
9. **Telegram block**: «Нові авто і зміни ціни — у Telegram» with a bot button (`telegram_bot_username`) and the channel;
   right now the bot is a single small link in the footer (`Footer.tsx:25`).
10. **«Як це працює»** — 4 steps as a horizontal timeline (number → line → number), 3D icons (3dicons), a link «Детальніше» to `/how-it-works`. Remove «Розмитнення … відстежується в кабінеті» while `shipments_enabled=false`.
11. **Footer in 4 columns**: «Покупцям» («Каталог», «Калькулятор», «Пригон», «FAQ») / «Продавцям» («Подати оголошення», «Правила») /
    «Компанія» («Про нас», «Контакти», «Реквізити») / Telegram + social networks; legal links — in the bottom row.

### P3 — when the data/modules appear
12. **Container tracking** — a block «Де моє авто?» (VIN/number field → `/me/shipments`), only with `shipments_enabled`.
13. **Copart/IAAI lots** «Нові лоти дня» — with `lots_enabled` and after the decision of 11.1 (photo rights).
14. **Reviews / cases** «Привезли для клієнтів»: photos before/after, sum, term — only real ones, with the clients' consent.
15. **Chip «Перевірити VIN»** (`vin_reports_enabled`, partner carVertical) in the hero or next to the catalogue.
16. **Dark theme** — tokens are ready (`DESIGN_SYSTEM.md`, decision 11.14 postponed); not for the home page in the first place.

### Visual rules for new blocks
- Alternate the background: light section → dark band (`bg-header`) → light section; no more than 2 identical card grids in a row.
- Lime — only the fill of the main CTA (DS rule); one lime per screen.
- Photos via `next/image`, the first one — `loading="eager"` + `fetchPriority="high"` (`PROGRESS.md:719`); watch LCP (now h1).
- Demo warning: once, as a compact banner above the hero or in the footer, not inside the hero.
- Each block — a story in Storybook and a check in `e2e/a11y.spec.ts`.

## 4. Open questions for the owner

1. The main scenario of the home page: landing from the USA or the catalogue of Ukraine? (Determines which hero tab is open by default.)
2. May the demo ads `[DEMO]` be shown on the home page before launch, or should the block «Свіжі оголошення» be enabled
   only with N real ones (what N)?
3. Do we have rights to photos for the hero (our own photos of imported cars, stock photos, Wikimedia as in the demo)?
4. When will the first 3–6 landings `/prigon/[slug]` be published? Without them the block of popular models and the menu item are hidden.
5. Which real car to take for «Приклад розрахунку», and should the sum be agreed with a lawyer (now `is_estimate`, tariffs are test)?
6. Are there real cases/reviews and the clients' consent to publish them?
7. Fill in the details and contacts in site-settings (now empty) — without them the footer and trust are weak. Deadline?
8. Name of the menu items: keep «Каталог Україна» (`CATALOG_LABEL`, decision 10.18) or «Купити в Україні»?
9. Telegram channel: is there a URL (`telegram_channel_url` is empty)? Without it the Telegram block is only the bot.
10. Mobile bottom tab bar («Головна» / «Каталог» / «Порахувати» / «Обране» / «Кабінет») — needed, or is the burger enough?
