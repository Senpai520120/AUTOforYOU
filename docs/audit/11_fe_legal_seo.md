# Audit: Package 11 — Frontend: legal and SEO

## Composition

| File | Lines | Purpose |
|---|---|---|
| frontend/app/privacy/page.tsx | 106 | Privacy policy (template) |
| frontend/app/terms/page.tsx | 90 | Terms of use (template) |
| frontend/app/rules/page.tsx | 115 | Rules for placing ads (template) |
| frontend/app/refund/page.tsx | 145 | Refund policy (template) |
| frontend/app/cookies/page.tsx | 164 | Cookie/storage policy + block of settings `CookieSettings` |
| frontend/app/robots.ts | 22 | robots.txt |
| frontend/app/sitemap.ts | 59 | sitemap.xml (static + import lots + local ads) |
| frontend/lib/consent.ts | 77 | Storage of consent (`cookie_consent` in localStorage), gate `hasAnalyticsConsent()` |

Related metadata files (read point by point): frontend/app/layout.tsx (46), app/page.tsx, app/listings/page.tsx, app/listings/[id]/page.tsx, app/local/[id]/page.tsx, app/ua/page.tsx, app/calculator/layout.tsx, app/login/layout.tsx, app/register/layout.tsx, app/me/layout.tsx, app/not-found.tsx. Links: components/layout/Footer.tsx, components/ui/CookieBanner.tsx, components/ui/CookieSettings.tsx, app/register/page.tsx, app/dealers/apply/page.tsx, components/local/LocalListingForm.tsx.

The package has no models or endpoints. Pages: `/privacy`, `/terms`, `/rules`, `/refund`, `/cookies`, `/robots.txt`, `/sitemap.xml`.

## Functions

| Function | State | File:lines | Comment |
|---|---|---|---|
| Privacy policy | partly | frontend/app/privacy/page.tsx:8-106 | Template with the banner «потребує перевірки юристом» (needs lawyer's review) (:11-13); no owner of personal data, email/term/date are placeholders (:77, :85, :101); the list of data does not match the models |
| Terms of use | partly | frontend/app/terms/page.tsx:7-90 | Template; describes only the import from the USA (:29-32), no C2C/paid services/applicable law; email and date are placeholders (:80, :85) |
| Rules for placing ads | partly | frontend/app/rules/page.tsx:8-115 | The literal text `{LOCAL_LISTING_MAX_ACTIVE}` is shown to the user (:33); the term of 30 days is hardcoded (:95); details — placeholder (:110) |
| Refund policy | partly | frontend/app/refund/page.tsx:8-145 | Substantively the most complete; the table of services is hardcoded (:27-47) while there is a model `PromotionTariff`; email/date — placeholders (:116, :140) |
| Cookie policy + settings | done (as a description of the current code) | frontend/app/cookies/page.tsx:8-164 | Precisely reflects the current keys `access`/`refresh`/`cookie_consent` (:87-107); but it records storage of the JWT in localStorage, which contradicts brief §3 |
| Cookie banner | done | components/ui/CookieBanner.tsx:13-55, frontend/lib/consent.ts:41-77 | Two buttons («Лише необхідні» (only necessary) / «Прийняти всі» (accept all)), no flicker at hydration; before consent only the necessary is set |
| Withdrawal of consent | done | components/ui/CookieSettings.tsx:107-114, frontend/lib/consent.ts:53-58 | `clearConsent()` brings back the banner |
| Analytics gate | done (not used) | frontend/lib/consent.ts:64-66 | `hasAnalyticsConsent()` is called nowhere — there is no analytics (grep `gtag|next/script|googletagmanager` — 0 matches) |
| Owner's details (issue #10) | missing | rules/page.tsx:110; privacy/page.tsx:18-22; Footer.tsx:9-10 | Nowhere is there a legal name, «ЄДРПОУ»/«РНОКПП» (Ukrainian company/taxpayer codes), or address |
| Mechanism of data subject rights (deletion/export) | missing | users/urls.py:26-40; users/views.py:52 | There are no endpoints for account deletion/export, `ProfileView` is only Retrieve/Update; there is no UI in `/me`; privacy refers only to a placeholder email (privacy/page.tsx:75-78) |
| Linking of pages (footer) | done | components/layout/Footer.tsx:11-17 | All 5 documents are in the footer |
| Linking with registration | done | app/register/page.tsx:68-81 | Checkbox + links to `/terms`, `/privacy` |
| Linking with the ad form | done | components/local/LocalListingForm.tsx:392-407 | `/rules`, `/terms` (via `<a>`, not `Link`) |
| Linking with the dealer request | done | app/dealers/apply/page.tsx:129-138 | `/privacy` |
| Cross-links of documents | partly | privacy:93 → cookies; cookies:296 → privacy; rules:67 → refund; refund:94 → rules | terms does not link to privacy, nor to rules/refund |
| robots.txt | partly | frontend/app/robots.ts:5-21 | `'/me/'` and `'/b2b/'` do not match `/me` and `/b2b` (prefix with a slash); `/local/new` is not closed; `/calculator` is allowed, but noindex |
| sitemap.xml | partly | frontend/app/sitemap.ts:23-58 | Only the 1st page of each list (PAGE_SIZE=20, core/settings.py:241); lot URLs do not match the canonical; `/calculator` with noindex is included |
| Root metadata | done | frontend/app/layout.tsx:10-29, :33 | `metadataBase`, template, OG `locale: uk_UA`, `<html lang="uk">` |
| Metadata of legal pages | partly | privacy:4-6, terms:3-5, rules:4-6, refund:4-6, cookies:5-7 | No `description`; title with the suffix `| AUTOforYOU` + template from layout.tsx:14 → double suffix |
| Metadata of a lot card | done | app/listings/[id]/page.tsx:27-62 | canonical, OG, twitter |
| Metadata of a local ad | partly | app/local/[id]/page.tsx:20-35 | No canonical and no twitter |
| Metadata of catalogues | partly | app/listings/page.tsx:11-20, app/ua/page.tsx:14-23 | No canonical for filters/pagination |
| noindex of private pages | partly | me/layout.tsx:3-6, login/layout.tsx, register/layout.tsx, calculator/layout.tsx:6 | `/b2b`, `/local/new`, `/dealers/apply` — client pages without layout metadata, they inherit `index: true` from layout.tsx:25-28 |
| JSON-LD (Organization/Vehicle/Offer/Breadcrumb) | missing | — | grep `application/ld+json` over frontend/app — 0 |
| Default OG image | missing | frontend/app/layout.tsx:17-21 | No `opengraph-image`/`images`; the app has only favicon.ico |
| hreflang / language | done (single language) | layout.tsx:33, :20 | The site is only in Ukrainian, hreflang is not needed |

## Check against BRIEF.md

| Brief item | Status | Comment |
|---|---|---|
| §3 «privacy policy and cookies (the pages already exist — check the links)» | partly matches | The links footer/registration/ad form/dealer request exist; the content is a template with placeholders |
| §3 user rights: account deletion, data export | missing | There is neither a back-end mechanism, nor UI, nor a link to it from privacy (11-S2) |
| §3 JWT not in localStorage (httpOnly cookie) | contradicts | cookies/page.tsx:87-107 documents `access`/`refresh` in localStorage — and that is indeed so in lib/auth-context.tsx:60-61, :88-89. After the migration to a cookie the page must be rewritten (11-S5) |
| §3 no leaks through sitemap / SSR HTML | matches | The sitemap takes only `id`/`updated_at` of public records (sitemap.ts:44-57); the public list of local ads — only ACTIVE (local_listings/views.py:137-138); the phone is excluded from the public serializer (local_listings/serializers.py:89) |
| §2 everything is configured without code change | contradicts | The email for requests, details, retention period, ad term, list of paid services are hardcoded in TSX (see «Readiness for configuration») |
| §2 test marks disappear automatically | contradicts | The banners «Шаблон — потребує перевірки юристом» (Template — needs lawyer's review) (privacy:11-13, terms:11, rules:11-14, refund:11-13, cookies:11-13) and the line in the footer (Footer.tsx:18-20) are static, not controlled by a flag |
| §2 `docs/LAUNCH_CHECKLIST.md` | missing | The file is absent; `NEXT_PUBLIC_SITE_URL` and the legal data are not entered there |
| §4 stage 6 — SEO | partly | Basic metadata exists; there is no JSON-LD, canonical of catalogues, OG image, full sitemap |
| §5 item 4 no hardcoded contacts | contradicts | privacy:77 / terms:80 contain the domain `autoforyou.ua` in a placeholder |

## Security and personal data

| ID | Level | Problem | File:line | How to fix |
|---|---|---|---|---|
| 11-S1 | critical | The owner of personal data («володілець») is not named — legal name, «ЄДРПОУ»/«РНОКПП» code, address; the Law «Про захист персональних даних» (art. 12) requires informing the subject about the owner. Issue #10 | privacy/page.tsx:18-22; rules/page.tsx:110; terms/page.tsx:78-81; Footer.tsx:9-10 | Model «Реквізити компанії» (company details) (singleton in the admin) + output in privacy/terms/refund/rules/footer |
| 11-S2 | critical | The rights of the subject (copy of data, deletion, withdrawal of consent) are declared, but there is no mechanism: no deletion/export endpoints, `ProfileView` only Retrieve/Update, there are no buttons in `/me` | privacy/page.tsx:67-78; users/urls.py:26-40; users/views.py:52-57 | Endpoints `DELETE /api/v1/auth/profile/` and `GET /api/v1/auth/me/export/` + buttons in `/me` + a link from privacy |
| 11-S3 | important | The list of collected data does not match the models. Not mentioned: correspondence (messaging/models.py:67), deals and reviews (deals/models.py:6, :79), reports (reports/models.py:6), ads with a phone that is given to other users (local_listings/models.py:150, local_listings/views.py:378), ad photos, the dealer request — full name/company/phone (users/models.py:99-101), partner contacts (users/models.py:68), saved searches, favourites, notifications, payments, container tracking, VIN reports. The declared «переглянуті оголошення» (viewed ads) are not collected (there is no view tracking — grep is empty) | privacy/page.tsx:26-33 | Rewrite §2 according to the actual models, by categories and purposes |
| 11-S4 | important | The third-party recipients are not named: LiqPay, the SMTP provider, providers of VIN/registry data (NHTSA, carVertical, Opendatabot), S3/R2, the CDN of Copart/IAAI; there is no section on cross-border transfer (Telegram, cloud storage — art. 29 of the Law) | privacy/page.tsx:55-64 | Add to §5 the list of recipients and the cross-border transfer |
| 11-S5 | important | The cookie page legally fixes the storage of the JWT in localStorage (contradicts brief §3); after the transition to httpOnly-cookie the text becomes false | cookies/page.tsx:87-110 | Update the table at the same time as the JWT migration task (stage 1) |
| 11-S6 | important | There is no retention period («[X] років» (X years)) and the right to complain to the Ombudsman of the Verkhovna Rada on human rights (art. 8 of the Law) is not stated | privacy/page.tsx:85, :67-78 | Fill in the period from the settings and add a clause about complaints to the Ombudsman |
| 11-S7 | desirable | Cookie consent is stored without the policy version and date — it is impossible to prove which edition the consent was given to, and to re-request it on changes | frontend/lib/consent.ts:15, :47-51 | Store `{level, version, ts}`, show the banner again when the version changes |
| 11-S8 | desirable | There is no mention of the age restriction (children) and of the procedure for processing the personal data of minors | privacy/page.tsx | Add a clause |

Checked and in order: before consent no analytics/advertising scripts are loaded (grep `gtag|next/script|googletagmanager|plausible|clarity|facebook` over frontend/app, components, lib — 0); `cookie_consent` is the only key «not related to login»; the sitemap contains no private URLs and no personal data (sitemap.ts:30-57).

## Readiness for configuration

| ID | What is hardcoded / placeholder | File:line | Where to move |
|---|---|---|---|
| 11-C1 | Platform details `[вписати юридичну назву, «ЄДРПОУ», адресу, контакти]` (enter legal name, «ЄДРПОУ», address, contacts) | rules/page.tsx:110 | Admin model `CompanyDetails` (singleton) |
| 11-C2 | Email for requests `[privacy@autoforyou.ua — заповнити]`, `[email@autoforyou.ua — заповнити]`, `[email — заповнити]` (fill in) | privacy/page.tsx:77; terms/page.tsx:80; refund/page.tsx:116 | The same model (fields `privacy_email`, `support_email`) |
| 11-C3 | Retention period `[X] років` | privacy/page.tsx:85 | Model/setting `DATA_RETENTION_YEARS` |
| 11-C4 | Update date `[дата — заповнити]` in all 4 documents | privacy:101; terms:85; refund:140; cookies:159 | The field `updated_at` of the document (model `LegalDocument` or a version constant) |
| 11-C5 | Banners «Шаблон — потребує перевірки юристом» are shown publicly | privacy:11-13; terms:11; rules:11-14; refund:11-13; cookies:11-13 | Flag `LEGAL_DOCS_APPROVED` (.env/admin), the banner is hidden automatically |
| 11-C6 | The literal text `{LOCAL_LISTING_MAX_ACTIVE}` is output to the user instead of a number | rules/page.tsx:33 | Substitute the value from the API (`core/settings.py:320`, env `LOCAL_LISTING_MAX_ACTIVE`) |
| 11-C7 | The ad term «30 днів» (30 days) is hardcoded, while `LOCAL_LISTING_EXPIRY_DAYS` exists | rules/page.tsx:95; core/settings.py:324 | Take from the public configuration endpoint |
| 11-C8 | The list of paid services and the terms in the table are hardcoded, although the tariffs are the model `PromotionTariff` | refund/page.tsx:27-47; local_listings/models.py:38-48 | Render the table from `PromotionTariff` |
| 11-C9 | The fallback domain `'https://autoforyou.ua'` is duplicated in 4 places and diverges from the docker default `http://localhost` | layout.tsx:8; listings/[id]/page.tsx:9; robots.ts:3; sitemap.ts:6; docker-compose.yml:62; Dockerfile.frontend:18 | One module `lib/site.ts`; if `NEXT_PUBLIC_SITE_URL` is absent in production — a build error, not a silent localhost in canonical/sitemap |
| 11-C10 | `NEXT_PUBLIC_SITE_URL` is baked in at build time; there is no `docs/LAUNCH_CHECKLIST.md` with this item | Dockerfile.frontend:18-19; .env.example:33 | Put into LAUNCH_CHECKLIST.md (rebuild the front end after a domain change) |
| 11-C11 | The line «Тестові тарифи — всі розрахунки є демонстраційними» (test tariffs — all calculations are demonstrative) in the footer is static | components/layout/Footer.tsx:18-20 | Show by the flag/status of the tariffs from the API (like `is_estimate`) |

## Code quality

| ID | Level | Problem | File:line |
|---|---|---|---|
| 11-Q1 | important | The sitemap takes only `page=1` of each list → at most ~60 cards (PAGE_SIZE=20); the other ads do not get into the sitemap | sitemap.ts:10-13, :19; core/settings.py:241 |
| 11-Q2 | important | The lot URLs in the sitemap (`/listings/{id}-{slug}`, sitemap.ts:45) do not match the canonical (`/listings/{id}`, listings/[id]/page.tsx:43) — the sitemap is made of non-canonical URLs | sitemap.ts:45; listings/[id]/page.tsx:43 |
| 11-Q3 | important | Double suffix of the title: the legal pages set `'… | AUTOforYOU'`, and the root template `'%s | AUTOforYOU'` adds one more → «Політика конфіденційності | AUTOforYOU | AUTOforYOU» | privacy:5; terms:4; rules:5; refund:5; cookies:6; layout.tsx:14 |
| 11-Q4 | important | robots: the rules `'/me/'` and `'/b2b/'` do not close `/me` and `/b2b` (prefix with a slash); `/local/new` is not closed; `/b2b`, `/local/new`, `/dealers/apply` are client pages without noindex, they inherit `index: true` | robots.ts:10-11; layout.tsx:25-28; app/b2b/page.tsx:1; app/local/new/page.tsx:1; app/dealers/apply/page.tsx:1 |
| 11-Q5 | desirable | `/calculator` is in the sitemap and allowed in robots, but with `noindex` — contradictory signals | sitemap.ts:27; robots.ts:7; calculator/layout.tsx:6 |
| 11-Q6 | desirable | No canonical on the catalogues `/listings`, `/ua` (filters/pagination → duplicates) and on `/local/[id]` | listings/page.tsx:11-20; ua/page.tsx:14-23; local/[id]/page.tsx:26-34 |
| 11-Q7 | desirable | No JSON-LD (Organization, Vehicle/Offer, BreadcrumbList) on any page | frontend/app (grep 0) |
| 11-Q8 | desirable | No `description` on 5 legal pages; no default OG image | privacy:4-6 etc.; layout.tsx:17-21 |
| 11-Q9 | desirable | Terms describes only the import from the USA, not C2C ads, paid services, applicable law/disputes; does not link to privacy/rules/refund; shows the user the technical term `is_estimate: true` | terms/page.tsx:29-37 |
| 11-Q10 | desirable | The markup of the legal pages is duplicated on 4 of 5 (the banner, the `section/h2` wrappers, the date line) — calls for a common component `LegalPage` | all 5 page.tsx |
| 11-Q11 | desirable | `hasAnalyticsConsent()` is not used — expected (a reserve), but without a test the gate may degrade unnoticed | consent.ts:64-66 |
| 11-Q12 | desirable | A backend error during sitemap generation silently gives an empty list of ads (serverGet → null); when building in Docker without the backend — an empty sitemap until revalidate (not verified at runtime) | sitemap.ts:14, :20; lib/server-api.ts:35-38 |

## Tests

Covered (Playwright, frontend/e2e):
- register.spec.ts (5 tests): the links from the registration checkbox to `/terms` and `/privacy` open (:35-62), the footer contains 4 of the 5 links (:64-73) — «Повернення коштів» (refund) is not checked.
- ssr.spec.ts (4 tests): the sitemap contains `/ua` (:44).
- In all other specs the banner is simply suppressed by writing `cookie_consent` (catalog.spec.ts:37, home.spec.ts:14 etc.).
There are no Django tests for the package (there is no back-end part).

Not covered and needed:
- Playwright: the banner is shown at the first visit; «Лише необхідні» / «Прийняти всі» hide it and write the value; «Відкликати згоду» (withdraw consent) on `/cookies` brings back the banner; before consent there are no network requests to third-party domains (except images).
- Playwright: `/robots.txt` — `/me`, `/b2b`, `/local/new`, `/admin/`, `/api/` are closed; `/sitemap.xml` — does not contain `/me`, `/b2b`, `/local/new`, inactive ads, the lot URLs match the canonical.
- Playwright: each public page has a `<title>` without a double suffix, has `meta description`, `html[lang=uk]`; private ones have `noindex`.
- Playwright: on the legal pages there are no strings `[... заповнити]`, `{LOCAL_LISTING_MAX_ACTIVE}` and the «Шаблон» banner when the approval flag is on; the footer contains all 5 links.
- Django (after implementing 11-S2): account deletion and data export — 200 for the owner, 401 for an anonymous user; the export contains the data of all models from 11-S3.
- Unit (vitest/jest, if it appears): `consent.ts` — safety when localStorage is unavailable.

## Summary (≤15 lines)

Readiness of the package is ~55%: the structure is there (5 documents, banner, robots, sitemap, basic metadata), the links footer/registration/ad form/dealer request work; there is no analytics before consent, the sitemap has no personal data.
Critical: 11-S1 — there are no owner details of the personal data anywhere (issue #10); 11-S2 — the rights to deletion/export are declared, but there is no mechanism either on the back end or in the UI.
Important: 11-S3 the policy does not match the actual data (correspondence, deals, reports, phone in ads, dealer request; «views» are not collected); 11-S4 LiqPay/SMTP/VIN providers/storage are not named; 11-S5 the cookie page fixes the JWT in localStorage (against brief §3); 11-S6 there is no retention period and no right to complain to the Ombudsman.
SEO: 11-Q1 the sitemap has only the first 20 records of each list; 11-Q2 the lot URLs in the sitemap ≠ canonical; 11-Q3 double title suffix on the legal pages; 11-Q4 robots does not close `/me`, `/b2b`, `/local/new`, and they have no noindex.
Configuration: 11-C1…C11 — all contacts/details/dates/terms/tariffs are hardcoded in TSX, the literal `{LOCAL_LISTING_MAX_ACTIVE}` is shown to the user (11-C6), the «Шаблон» and «Тестові тарифи» banners are static, the fallback domain is duplicated in 4 files, `docs/LAUNCH_CHECKLIST.md` is absent.
