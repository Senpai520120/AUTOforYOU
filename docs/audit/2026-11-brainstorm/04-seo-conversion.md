# 04 — SEO and conversion of the home page (brainstorm 2026-11)

Date: 2026-11-28. Role: SEO + CRO. The code was not changed. Stage 12 (AEO) is not duplicated — links to 12.x.
The facts were taken from the dev stack `http://localhost` (curl `/`, `/sitemap.xml`, `/robots.txt`).

## 0. What the site actually serves (dev)

| Check | Fact | Assessment |
|---|---|---|
| `<title>` | «AUTOforYOU — пригон авто з США під ключ» | brand first, key phrase second; the query «пригон авто з США» is present |
| description | 137 characters, Copart/IAAI/customs clearance/calculator | OK |
| canonical | `http://localhost` (from `SITE_URL`) | OK, check https + domain on production |
| robots meta | `index, follow` | OK |
| H1 | «Пригон авто з США під ключ в Україну» — one | OK |
| H2 | «Два напрямки», «Як це працює», «Що входить у розрахунок» | not a single commercial key phrase in the H2 |
| JSON-LD | `Organization` only name+url, `WebSite` | empty organisation: the details in `site_settings` are not filled in |
| Internal links of the home page | `/calculator` ×6, `/ua` ×3, legal pages, login/register | **no** `/prigon`, `/how-it-works`, `/about` |
| sitemap | `/`, `/ua`, 5 legal pages, `/local/*` | no `/prigon*`, `/how-it-works`, `/about` (not published in dev) |
| robots.txt | `Disallow: /listings` (LOTS off) | OK; the policy for AI bots — 12.3 |
| Footer details | only «Telegram-бот» | no phone, no email, no «ЄДРПОУ» (Ukrainian company code) |
| «Тестові тарифи» (test tariffs) | on the home page (`home-demo-note`) and in the footer | honest, but hits trust in the hero |

## 1. SEO: findings

**S1. The home page does not link to the landing pages.** `frontend/app/page.tsx:206` — `PopularModels` is rendered only when `getLandingList()` is non-empty; otherwise the home page has zero links to `/prigon`. `/how-it-works` and `/about` are only in the footer (`frontend/components/layout/Footer.tsx:56–59`) and only if published. The card «Імпорт з аукціонів США» leads to `/calculator` (`page.tsx:140`), not to the hub `/prigon`. Reason: the weight of the home page goes to a noindex page.

**S2. The main «money» URL is closed from the index.** `/calculator` is `noindex` (`frontend/app/calculator/layout.tsx:7–12`) and excluded from the sitemap (`frontend/app/sitemap.ts:47`). For the query «розмитнення авто калькулятор» (high-frequency, commercial) the site has nothing to answer with. The solution is already laid down in 12.2 (calculated `/prigon/[slug]` + GET calculation) and depends on 2.19 (real rates). Until then an indexable landing article «Розмитнення авто 2026: з чого складається» (customs clearance of a car 2026: what the sum consists of) without rate figures, with a link to the calculator is needed (see §2, P1).

**S3. Six links to `/calculator` from one page** (HTML: `href="/calculator"` ×6 — header `Header.tsx:60`, navigation `MobileNav.tsx:32`, hero `page.tsx:120`, card `page.tsx:140`, cost block `page.tsx:229`). For SEO these are duplicate anchors («Порахувати», «Калькулятор», «Відкрити калькулятор»), for CRO it is the same step with no alternative.

**S4. H2/H3 without queries.** «Два напрямки», «Як це працює» are service headings. Proposal: «Пригон авто з аукціонів Copart та IAAI», «Скільки коштує розмитнення авто з США», «Популярні моделі для пригону» (in `PopularModels`).

**S5. The title of the home page and the layout diverge.** `layout.tsx:29–31` default «авто з США під ключ», description «Маркетплейс…» (`layout.tsx:33`) — for pages without their own description the text will be «маркетплейс» (marketplace), which does not match the positioning (import through a partner). Check which pages inherit the description.

**S6. Empty `Organization`.** `frontend/lib/jsonld.ts:28–36` takes phone/address/`sameAs` from `site_settings`; in dev everything is empty → the markup contains only the name. This is not code but data: filling `site_settings` is an item for LAUNCH_CHECKLIST. Without the details there is no E-E-A-T signal for either Google or AI (12.5).

**S7. There is no «Європа» at all.** A grep over `frontend/app` — zero mentions of Europe on public pages, although stage 11 (`docs/SPEC_IMPORT_CATALOG_2026-11.md`) is a catalogue of the USA/Europe. The queries «авто з Європи», «пригон з Німеччини/Польщі» (cars from Europe, import from Germany/Poland) are not covered now.

**S8. The landing `/prigon/[slug]` is the strongest page**: its own H1 (`app/prigon/[slug]/page.tsx:82`), FAQ + FAQPage (`:79`, `:95`), request form (`:108`), meta from the admin (`:42–43`). The only problem is that no links lead to it (S1) and it is not in the sitemap in dev.

## 2. Missing landing pages (priority)

| P | Landing page | Market query | What we answer with now | Link |
|---|---|---|---|---|
| P0 | Publish ≥30 `/prigon/[slug]` with a calculation + a link from the home page | «пригон [модель] з США» | the template is ready (2.16), 0 published in dev | 2.16, 12.1, 12.2 |
| P0 | Hub `/prigon` as the target of the card «Імпорт» | «пригон авто з США» | a hub list of names only (`app/prigon/page.tsx:43–49`), no text and no prices | — |
| P1 | «Розмитнення авто: калькулятор і з чого складається сума» (indexable) | «розмитнення авто калькулятор», «скільки коштує розмитнення» | nothing (the calculator is noindex) | 12.2, 2.19 |
| P1 | «Авто з аукціону Copart / IAAI: як купити з України» (guide) | «авто з аукціону Copart», «iaai україна» | 1 line in the hero | 11.1 (legal frame by brands) |
| P1 | `/prigon/marka/[make]` — hubs by makes (Toyota, Tesla, BMW…) | «пригон Toyota з США» | none | 9.9 |
| P2 | Electric/hybrids: «Пригон електромобіля з США» (excise 0, own nuances) | «електромобіль з США під ключ», «пригон Tesla» | none | 9.9, 11.10 (fuel filter) |
| P2 | By budget: «Авто з США до $10 000 / $15 000 / $20 000 під ключ» | «авто з США до 10000» | none; prices exist in the landing calculations | 12.2 |
| P2 | «Пригон авто з Європи» (+ Germany, Poland) | «авто з Європи під ключ» | none | stage 11 |
| P3 | Blog/guides: «Битий авто з США: ризики», «Перевірка VIN», «Як рахується акциз 2026», «Терміни доставки» | informational, top of the funnel | `/how-it-works` + FAQ | `content`, 12.5 |
| P3 | Cases «Пригнали: модель, бюджет, сроки» | «відгуки пригон авто» (reviews of car import) | none | §4 |

Rule for P2/P3: a page is published only with a calculation/fact (as for the landings), otherwise it is thin content.

## 3. CTA strategy: one main goal per screen

Now: the main goal of the site is a request (`leads`), but on the home page **there is no request form**; all CTAs lead to the calculator, the request appears only after the calculation (`components/calculator/CalcBreakdown.tsx:101,117`) or on the landing. The path to the first request: home page → calculator → entering 4–6 fields → result → form = 3 screens + 2 forms. There is no phone or `tel:`/Telegram CTA in the hero; Telegram is only in the footer.

| Screen | Main goal (one) | Secondary (text link) | Remove |
|---|---|---|---|
| Header | «Порахувати» (keep) | — | the duplicate «Калькулятор» in nav → replace with «Пригон з США» (`/prigon`) |
| Hero | «Порахувати вартість» | «Або залишити заявку — передзвонимо» (or leave a request — we will call back) (anchor to a short form at the bottom) / Telegram bot | — |
| «Два напрямки» | card «Імпорт» → `/prigon` (choice of model) | `/ua` | the card's link to `/calculator` |
| «Популярні моделі» | click on a model (`/prigon/[slug]`) with the price «від $X під ключ» | «Усі моделі» (all models) | — |
| «Як це працює» | no button; link «Детальніше» → `/how-it-works` | — | — |
| «Що входить у розрахунок» | **short request** (name + phone/Telegram, `LeadForm source="home"`) | «Відкрити калькулятор» as a text link | the third button to the calculator |
| Mobile | sticky bar «Порахувати / Заявка» (metric `mobile_bar_click` already exists, `metrics/models.py:13`) | — | — |

The warning «Тестові тарифи» (`page.tsx:126–129`): keep it while 2.19 is not closed, but move it out of the hero closer to the calculator/form and word it as «Розрахунок орієнтовний; точну суму підтвердить менеджер» (the calculation is approximate; the exact sum will be confirmed by a manager) — honesty without a «demo» on the first screen.

## 4. Trust

What is missing on the home page (grep «відгук» (review) over public pages — only `/sellers/[id]`):
1. **Details** — the footer shows only «Telegram-бот»; `site_settings` (phone, email, «ЄДРПОУ», address) are not filled → fill before launch; on the home page — a block «Хто ми» (who we are) with a link to `/about`.
2. **Cases/reviews** — there is neither a model nor a block. Minimum: 3 cases «модель — бюджет план/факт — срок» (model — budget plan/fact — term) (data from `deals`/buyouts, without the client's personal data). Do not invent reviews.
3. **Guarantees and conditions** — `/refund`, the contract, «що якщо авто пошкоджене в дорозі» (what if the car is damaged on the road) — move 3 theses into a block next to the form.
4. **Transparency** — «Що входить у розрахунок» is already a strong block; add an example of a real calculation of one model (from the landing) with the total.
5. **Partner model** — `/prigon` says «Послугу пригону надає партнер» (the import service is provided by a partner) (`app/prigon/page.tsx:58`); the home page says nothing about it. One agreed wording is needed (legal risk, 11.1).
6. **Container tracking** (`shipments`) — a strong differentiator, mentioned in one phrase in step 4; show a screenshot of the cabinet.

## 5. Metrics for assessing the redesign

Already exist (`metrics/models.py:6–15`, report `metrics/reports.py:78–86`, 9.50, 10.15): `calculator_visit`, `landing_visit`, `calculation`, `lead_form_start`, `lead_submit_error`, `lead`, `mobile_bar_click`, `phone_view`, request sources.

Missing (only counters in `DailyMetric`, without personal data):
- `home_visit` — without it the CR of the home page cannot be calculated; right now the funnel starts from the calculator/landing.
- `home_cta_click` split by block (hero / directions / models / cost / form) — separate keys, since the key-counter scheme (`home_cta_hero` etc.) shows which CTA works.
- `telegram_click` (footer/hero) — Telegram as a lead channel is not measured now.
- `lead` with `source="home"` — after adding a form to the home page (the field source already exists in `LeadForm`).
- Organic: Google Search Console (impressions/clicks by the queries from §2) — connection is the owner's task; agent traffic — 12.6.

KPIs before/after the redesign (2–4 weeks in each window, weekly report 9.50):
1. `lead / home_visit` — the main conversion.
2. `calculation / calculator_visit` and `lead / calculation` — whether the calculator branch has dropped.
3. `lead_form_start → lead` and `lead_submit_error` — quality of the form.
4. Share of entries to `/prigon/[slug]` from organic (GSC) and `landing_visit` by week.
5. Median of the broker's first response (already in the report) — requests without a response cancel the effect of the redesign.

## 6. Recommendations, briefly

1. Publish the landings (P0) and link to `/prigon` from the home page and from the header.
2. The card «Імпорт» → `/prigon`; remove the third calculator button; add a short request form at the bottom of the home page.
3. Fill in `site_settings` (details → footer + `Organization`).
4. An indexable article on customs clearance until 12.2 is ready.
5. Add `home_visit` and clicks on CTAs before the redesign, so that there is a «before».
</content>
