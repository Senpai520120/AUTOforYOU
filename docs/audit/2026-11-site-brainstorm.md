# Brainstorm on the AUTOforYOU site — consolidated audit (2026-11-28)

The author's role is "director": the audit was done by four role agents; here are the conclusions and priorities. The code was not changed.
Detailed reports of the roles:

| Role | File |
|---|---|
| UX / visual designer | [01-ux-visual.md](2026-11-brainstorm/01-ux-visual.md) |
| Market researcher (14 sites, checked 2026-11-28) | [02-market.md](2026-11-brainstorm/02-market.md) |
| Product analyst: features and navigation | [03-product-navigation.md](2026-11-brainstorm/03-product-navigation.md) |
| SEO and conversion | [04-seo-conversion.md](2026-11-brainstorm/04-seo-conversion.md) |
| Designer (stage 2): target structure of the header, home page, footer, cabinet | [05-design-structure.md](2026-11-brainstorm/05-design-structure.md) |

The decision plan for this audit — [2026-11-site-plan.md](2026-11-site-plan.md).

---

## 1. Short answer to the owner

**The home page is boring not because of the palette, but because it has not a single real object** — no car, no photo, no number, no review. The design system «Графіт і лайм» made the page neat; the "liveliness" comes from content, and this risk was recorded in the shadcn research (`docs/design/research/01_refero_shadcn_tweakcn.md`, §2) — the home page fell into it.

**There are not 4 links to the calculator but 5:** the header «Порахувати» (`frontend/components/layout/Header.tsx:55-61`), the item «Калькулятор» (`frontend/components/layout/MobileNav.tsx:32`, shown in the header), the hero «Порахувати вартість» (`frontend/app/page.tsx:120`), the card «Імпорт з аукціонів США» (`page.tsx:140` — promises a catalog, leads to the calculator), «Відкрити калькулятор» (`page.tsx:229`).

**Why it happened.** After the freeze of the lot catalog (2.8, waiting for 11.1) the calculator remained the only "product", and all paths converged on it. The rest is hidden by three layers:
1. **Flags** — `LOTS`, `B2B`, `DEALERS`, `SHIPMENTS`, `C2C_*` are off by default for production (`core/settings.py:283-300`, `core/middleware.py`). In dev C2C is on (10 demo ads with photos).
2. **Unpublished content** — 0 landings `/prigon/[slug]`, «Як працює пригон», FAQ, «Про нас», the `site_settings` details are empty. The header/footer items and the block `PopularModels` (`page.tsx:206`) appear only when there is content — that is why they are absent.
3. **Real navigation gaps** — orphans `/dealers/apply`, `/me/shipments`; almost orphans `/listings`, `/b2b`; no «Продати авто», no broker request from the home page, Telegram is one small link in the footer.

**The market** (11 Ukrainian + 3 foreign sites): the mandatory minimum — a live catalog of Copart/IAAI with photos and filters, VIN check, reviews/cases, messengers (Viber more often has bots), SEO for models. We have only the calculator and (empty) landings from this. But **we have what nobody else has**: the link «buy a ready car in Ukraine or import it» on top of our own C2C catalog, a calculator with dated rates and a snapshot, model landings with a ready calculation, the cabinet + bot + subscriptions in one system.

---

## 2. What is wrong — by priority

| # | Problem | Why it matters | Source |
|---|---|---|---|
| A1 | The home page has no real objects (photos, cars, numbers, reviews) | "Boring", no trust | 01, 02 |
| A2 | 5 CTAs to the calculator, no second goal (request / selection / Telegram) | One funnel, the path to a lead is long: home → calculator → result → form | 01, 03, 04 |
| A3 | Header of 2 items; no «Як це працює», «Продати авто», cabinet menu; at 360 px it wraps into 2 lines | Functions are not visible, the mobile header breaks | 01, 03 |
| A4 | Content not published (0 landings, FAQ, «Як працює», «Про нас», details) | Without it sections and `PopularModels` do not appear at all — this is **without code** | 03, 04 |
| A5 | False/outdated promises: step 4 "the container is tracked in the cabinet" when `shipments_enabled=false`; the card «Каталог Україна — незабаром» is not clickable when C2C is on in dev | Undermines trust | 01, 03 |
| A6 | Orphans and dead ends: `/dealers/apply`, `/me/shipments` (no tile in the cabinet; the flag is already checked in `app/me/shipments/layout.tsx` — the suspicion of 03 about "an error instead of 404" was not confirmed on checking), `/listings`, `/b2b` | Hidden functionality | 03, plan |
| A7 | SEO: no links from the home page to `/prigon`, `/how-it-works`, `/about`; `/calculator` is `noindex`; H2 without commercial queries; default description "marketplace"; Europe is mentioned nowhere | We do not catch «пригон авто з США», «розмитнення калькулятор», «авто з Європи» | 04 |
| A8 | «Тестові тарифи» inside the hero and in the footer | The first screen says "do not trust the numbers" | 01, 04 |
| A9 | No "before" metrics: `home_visit`, CTA clicks by block, `telegram_click` | The effect of the redesign cannot be measured | 04 |
| A10 | Rhythm: 4 identical white sections, a tall hero with one button and a cropped icon; footer — one column | Visual monotony | 01 |

## 3. What the market has and we do not

| Market feature | Who has it | We have |
|---|---|---|
| Live catalog of Copart/IAAI lots + filters | PLC Group (200 thousand lots), CarFast, bid.cars | Frozen until 11.1 |
| VIN check / archive of sale prices | stat.vin, BidFax, autoAstat | No |
| Auction filters (damage, document, "starts", Buy Now) | CarFast, bid.cars | No, not even in SPEC module E → add to 11.10 |
| Reviews, "before/after" cases, video | most | No |
| Open price list of services | KTRANS | No (owner's decision) |
| Messengers (Viber more often than Telegram) | most | Only the Telegram bot |
| Delivery tracking | stat.vin, CarFast, LubeAuto | Yes, but behind a flag |
| Alerts for a saved search | CarFast, LubeAuto, USAutoRobot | Yes, a base (`saved_searches`, 11.10) |

**Our differentiators (nobody has them together):** the choice «Пригнати / Купити в Україні»; a calculator with a snapshot of rates and the flag «орієнтовно»; model landings with a turnkey calculation; deals and correspondence instead of a "callback".

Differentiator ideas from the market researcher: "three prices" on the card (rate / turnkey / median of the same model on the Ukrainian market); an alert to the bot right away with the calculation and the button «Хочу цей»; an open price list as a timeline of payments; cases "calculation before the rate vs the actual total"; a calculation by link to a lot / VIN (legality — in 11.1).

## 4. What to take from the owner's references (`docs/design/research/`)

- **Refero (Wise / Ramp / Mercury)** — a strip of real numbers, an example of a calculation as in fintech.
- **Mobbin** — a "photo-first" catalog, a cost breakdown as in checkout.
- **shadcn** — `Tabs` (hero «Пригнати / Купити»), `Sheet` (mobile menu), `NavigationMenu` (header).
- **21st.dev** — blocks of hero, reviews, stats.
- **3dicons** — icons for the 4 steps.

## 5. Director's priorities

1. **Without code, right away (owner, admin):** publish 5–10 landings, «Як працює пригон», FAQ, «Про нас», the `site_settings` details, the link to the Telegram channel. This alone will add 3–4 sections to the header/footer and will switch on `PopularModels`.
2. **Quick wins (code, S):** "before" metrics; one entry point to the calculator in the header; the card «Імпорт» → `/prigon`; remove the false tracking promise; move the demo banner from the hero to the calculation; the mobile header.
3. **Medium (M):** a new header by intentions + `Sheet` + the cabinet menu; the home page from real blocks (fresh ads, a strip of numbers, an example of a calculation, popular models, Telegram, a request from the home page); a footer «Покупцям / Продавцям / Дилерам»; a single function "visible sections" + a test for orphans.
4. **Large (L, after decisions):** lot catalog (11.1→11.5), VIN check, reviews/cases, Viber, hubs by brands/budget/electric/Europe, "three prices".

The detailed plan with estimates and dependencies — in [2026-11-site-plan.md](2026-11-site-plan.md).
