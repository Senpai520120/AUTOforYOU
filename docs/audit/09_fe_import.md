# Audit: Package 09 «Фронтенд: пригон» [Frontend: import from the USA]

## Composition

**Pages (`frontend/app/`)**

| File | Lines | Page / purpose |
|---|---|---|
| `app/calculator/layout.tsx` | 11 | calculator metadata, `robots: { index: false }` |
| `app/calculator/page.tsx` | 141 | `/calculator`, client calculation form (`'use client'`, `useSearchParams` in `Suspense`) |
| `app/listings/page.tsx` | 52 | `/listings`, server rendering of the lot catalog, `dynamic = 'force-dynamic'` |
| `app/listings/ListingsGrid.tsx` | 71 | server grid, empty and error state, pagination «Назад/Далі» [Back/Next] |
| `app/listings/WholesaleHint.tsx` | 30 | client hint for dealers with a link to B2B |
| `app/listings/loading.tsx` | 12 | catalog skeleton |
| `app/listings/[id]/page.tsx` | 74 | `/listings/<id>[-slug]`, SSR of the lot card + `generateMetadata` (OG/Twitter/canonical) |
| `app/listings/[id]/loading.tsx` | 22 | card skeleton |
| `app/b2b/page.tsx` | 95 | `/b2b`, B2B board (client rendering) |
| `app/dealers/apply/page.tsx` | 161 | `/dealers/apply`, application for dealer status |

**Components**

| File | Lines | Purpose |
|---|---|---|
| `components/calculator/CalcBreakdown.tsx` | 56 | table with the breakdown of the calculation result |
| `components/listings/ListingCard.tsx` | 74 | lot card (catalog and B2B) |
| `components/listings/ListingDetail.tsx` | 124 | lot card: gallery, specifications, CTA buttons |
| `components/listings/ListingFilters.tsx` | 68 | catalog filters (status, fuel, max price, search) |

**API layer (`frontend/api/`)**

| File | Lines | Endpoints |
|---|---|---|
| `api/pricing.ts` | 21 | `POST /api/v1/pricing/calculate/`, `GET /api/v1/auth/me/calculations/` |
| `api/listings.ts` | 29 | `GET /api/v1/listings/`, `GET /api/v1/listings/<id>/`, `GET /api/v1/b2b/board/` |
| `api/dealers.ts` | 19 | `POST /api/v1/dealers/apply/`, `GET /api/v1/dealers/application/` |
| `api/client.ts` | 80 | common fetch client with JWT (used by all pages above) |

Also used: `lib/server-api.ts` (anonymous SSR requests), `components/ui/DemoBanner.tsx`, `lib/types.ts`. There are no models in the package (frontend only).

## Functions

| Function | State | File:lines | Comment |
|---|---|---|---|
| Calculator form | partial | `app/calculator/page.tsx:55-123` | 8 fields. No battery capacity field for electric cars, no choice of member/payment/title type, no delivery within Ukraine |
| Pre-filling from a lot via query | partial | `app/calculator/page.tsx:22-29`, `components/listings/ListingDetail.tsx:110` | The lot price (retail, in the lot's currency) is substituted as the auction price in USD, see 09-Q3 |
| Where the figures come from | done | `api/pricing.ts:16-17` | All amounts are calculated by the server `pricing/views.py:144`. There are no customs rates on the frontend, **but** the labels «Пошлина 10%» [Duty 10%], «НДС 20%» [VAT 20%] are hard-coded (09-C2), and so are the lists of ports and locations (09-C1) |
| Demo banner / is_estimate | partial | `components/ui/DemoBanner.tsx:4`, `app/calculator/page.tsx:135`, `components/calculator/CalcBreakdown.tsx:18,51-53` | The banner depends on the build variable `NEXT_PUBLIC_DEMO_MODE`, not on `is_estimate` or on whether the tariffs are filled in. The frontend does not read `result.is_estimate`. `warning` is displayed |
| Breakdown of the result | partial | `components/calculator/CalcBreakdown.tsx:14-56` | No rows: delivery within Ukraine, broker services, certification/registration. `rates_validity_date` and `exchange_rate_date` are not shown (the server returns them: `pricing/views.py:342-343`, but they are not in the type: `lib/types.ts:84-89`). The interface is in Russian |
| Application after the calculation (name, phone, contact method, parameters, consent) | **missing** | — | The frontend has neither a form nor a CTA. The backend has no application model either (search for `class .*Lead` / `Inquiry` found nothing) |
| What the client sees after sending an application | missing | — | Nothing to send |
| Calculator errors | partial | `app/calculator/page.tsx:45-48,122` | The user sees the raw `JSON.stringify` of the server response, including 422 «no tariffs» |
| Lot catalog (SSR) | done | `app/listings/page.tsx:27-52`, `lib/server-api.ts:55-63` | Whitelist of parameters; on API error null → error message |
| Catalog filters | partial | `components/listings/ListingFilters.tsx:16-67` | Status, fuel, max price, search are present. No make, year, mileage, sorting (the server supports `ordering`: `app/listings/page.tsx:24`) |
| Pagination | partial | `app/listings/ListingsGrid.tsx:49-68` | Only «Назад/Далі» [Back/Next], no page numbers |
| Empty and error state of the catalog | done | `app/listings/ListingsGrid.tsx:18-35` | |
| Lot card (SSR + SEO) | partial | `app/listings/[id]/page.tsx:27-74` | OG/Twitter/canonical are present. No JSON-LD. Canonical does not match the slug URL from the sitemap and cards (09-Q14) |
| Copart/IAAI lot photos (#11) | partial / legal risk | `components/listings/ListingCard.tsx:22`, `components/listings/ListingDetail.tsx:20`, `app/listings/[id]/page.tsx:41`, `next.config.ts:31-33` | Photos are loaded directly by `source_url` and proxied through the Next optimizer. Used as og:image. No attribution |
| B2B board | partial | `app/b2b/page.tsx:11-95` | The server checks access correctly (`listings/permissions.py:14-18`). The client checks by `role === 'admin'` (09-S2). No pagination, filters or error handling. Links to lots lead to 404 (09-Q2) |
| Hint for dealers in the catalog | done | `app/listings/WholesaleHint.tsx:16-30` | |
| Dealer application | partial | `app/dealers/apply/page.tsx:9-161` | Consent exists (client + server). Server errors (409 «заявка уже есть» [an application already exists], field errors) do not reach the user (09-Q8). The current status of the application is not checked |
| Container tracking for the client | partial (outside the package) | `app/me/shipments/page.tsx:31-34` | Only in the cabinet `/me/shipments`. There is no public tracking by container number/VIN. This fetch also has no `catch`. Not audited in detail |
| force-dynamic | done | `app/listings/page.tsx:9` | Present on `/listings`. `/calculator`, `/b2b`, `/dealers/apply` are client pages, `useSearchParams` is wrapped in `Suspense` (`app/calculator/page.tsx:136`, `app/listings/page.tsx:43`), so prerender traps are not visible. `[id]` is a dynamic route. The combination of `force-dynamic` and `next.revalidate: 60` in `serverGet` (`lib/server-api.ts:57`) — the resulting caching is not checked |
| Mobile layout | partial | `app/calculator/page.tsx:56`, `components/calculator/CalcBreakdown.tsx:20` | The form is always in 2 columns; the breakdown table with 3 columns has no `overflow-x`. The catalog and the card are responsive. Not checked in a browser |

## Check against BRIEF.md

| Brief item | Status | Comment |
|---|---|---|
| §1 Main scenario: calculation → application (name, phone, contact method, parameters) → broker instantly | **contradicts** | The chain breaks right after the calculation. There is no form, endpoint or application model (09-Q1) |
| §1 Lot catalog | partly matches | SSR, filters and SEO exist. Few filters, questions about photos (#11) |
| §1 Container tracking | not enough | Only a list in the cabinet, no public tracking |
| §1 B2B board for verified dealers | partly matches | The server is closed correctly. On the client the role check is wrong, lot cards are unavailable (09-S2, 09-Q2) |
| §2 Tariffs in admin, no hard-coding | partly contradicts | Amounts come from the server, but the duty/VAT percentages and the reference lists of ports/locations/auctions are built into the frontend (09-C1, 09-C2). The endpoint `/api/v1/pricing/rates/` (`pricing/urls.py:7`) is not used by the frontend |
| §2 Demo marks disappear automatically after filling in | contradicts | The banner is controlled by the build flag `NEXT_PUBLIC_DEMO_MODE` (`components/ui/DemoBanner.tsx:4`), not by data (09-C3) |
| §2 Honest «not configured» status | not enough | The 422 response «Отсутствуют активные тарифы» [No active tariffs] is shown to the user as raw JSON (09-Q6) |
| §3 JWT not in localStorage | contradicts (known) | `api/client.ts:4,13,22,71`. Because of this the B2B/dealer content cannot be rendered on the server (`app/listings/WholesaleHint.tsx:9-12`) |
| §3 Consent to data processing | matches for the dealer application | `app/dealers/apply/page.tsx:127-143`, the check exists also on the server (`api/dealers.ts:9`). For an application after the calculation there is no consent, because there is no application itself |
| §3 No leaks through SSR HTML | matches in general | The RSC payload of the card contains the whole `Listing`, including `seller` (id) and `calculation` (id) (09-S4) |
| §4 Stage 6: mobile version, empty states, errors, SEO | partly | See 09-Q10, 09-Q14, 09-Q15 |
| §5 Playwright per function | partly | The calculator and the catalog are covered. B2B, the dealer application and the lot card are not covered |

## Security and personal data

| ID | Level | Problem | File:line | How to fix |
|---|---|---|---|---|
| 09-S1 | important | JWT (access/refresh) in localStorage (a known violation of brief §3) | `frontend/api/client.ts:4,13,22,71` | Move to httpOnly cookies + CSRF (stage 1), SSR will be able to render content for dealers |
| 09-S2 | important | Access to B2B on the client is checked by `user.role === 'admin'`, and the role is chosen by the user. The server checks `is_staff` correctly, so there is no leak. But staff without the admin role see «Доступ обмежено» [Access restricted], while a «self-proclaimed admin» sees an empty board instead of 403 | `frontend/app/b2b/page.tsx:17` (cf. `listings/permissions.py:14-18`, `frontend/components/layout/Header.tsx:46-48`) | Replace with `user.is_verified_dealer \|\| user.is_staff` |
| 09-S3 | important | Copart/IAAI photos are loaded by `source_url`, proxied and cached by the Next optimizer, and given in og:image without attribution (issue #11) | `frontend/components/listings/ListingCard.tsx:22`, `frontend/components/listings/ListingDetail.tsx:20,52`, `frontend/app/listings/[id]/page.tsx:40-41`, `frontend/next.config.ts:31-33` | The owner's decision on #11. A flag in admin/.env «show auction photos» and a placeholder/attribution |
| 09-S4 | desirable | The whole `Listing` object, including `seller` (seller id) and `calculation` (calculation id), is serialized into the RSC payload of the SSR page | `frontend/app/listings/[id]/page.tsx:73`, `listings/serializers.py:17-19` | Remove `seller`/`calculation` from the public serializer or pass only the needed fields to the client component |
| 09-S5 | desirable | The calculator error is shown as raw `JSON.stringify(err.data)`. On 500 the server puts the exception text into the response (`pricing/views.py:279-280`), and it gets into the UI | `frontend/app/calculator/page.tsx:47` | Map error codes to clear messages, do not show the 500 text |

## Readiness for configuration

| ID | What is hard-coded / stub | File:line | Where to move it |
|---|---|---|---|
| 09-C1 | Calculator reference lists: auctions (copart/iaai), US ports (houston/baltimore/new_jersey), EU ports (klaipeda/gdansk), locations (general/california), fuel types. A route added in admin will not appear on the frontend | `frontend/app/calculator/page.tsx:71-74,86-87,94-96,103-104,111-112` | Return active values from `GET /api/v1/pricing/rates/` (tariff models in admin) |
| 09-C2 | The labels «Пошлина 10%» [Duty 10%] and «НДС 20%» [VAT 20%] are built into the frontend | `frontend/components/calculator/CalcBreakdown.tsx:35-36` | Take the rates from `rates_snapshot` of the response (tariff models) |
| 09-C3 | The demo banner is controlled by the build variable `NEXT_PUBLIC_DEMO_MODE` (enabled by default) and does not depend on `is_estimate` or on whether tariffs are filled in. Changing it requires rebuilding the frontend | `frontend/components/ui/DemoBanner.tsx:4`, `frontend/components/calculator/CalcBreakdown.tsx:18` | A flag «demo tariffs» in the settings model in admin → a field in the API response → banner by `result.is_estimate`/the flag |
| 09-C4 | Fallback URLs: `https://autoforyou.ua` (canonical/OG) and `http://localhost:8000` | `frontend/app/listings/[id]/page.tsx:8-9`, `frontend/api/client.ts:1` | Only `.env` (`NEXT_PUBLIC_SITE_URL`, `NEXT_PUBLIC_API_URL`), without a fallback value in production (build error if the variable is not set) |
| 09-C5 | Default form values ($10 000, 2000 cm³, 2020, Copart, Houston, Klaipeda). Hidden parameters `member_type`/`payment_type`/`title_type` are taken from server defaults, the user does not see them | `frontend/app/calculator/page.tsx:10-19`, `pricing/views.py:156-158` | Defaults in the calculator settings model. Show the hidden parameters or label them explicitly |
| 09-C6 | The banner text («ставки … плейсхолдерами» [rates … placeholders]) and the `warning` with the date «янв–чер 2026» [Jan–Jun 2026] are hard-coded | `frontend/components/ui/DemoBanner.tsx:16-18`, `pricing/views.py:344-348` | Texts in the settings model (admin) |

## Code quality

| ID | Level | Problem | File:line |
|---|---|---|---|
| 09-Q1 | **critical** | No application after the calculation. `CalcBreakdown` has no CTA, no form (name, phone, contact method, consent) and no endpoint/application model. The main business scenario of brief §1 does not work | `frontend/components/calculator/CalcBreakdown.tsx:14-56`, `frontend/api/pricing.ts:15-21` |
| 09-Q2 | **critical** | Cards on the B2B board lead to `/listings/<id>`, while the SSR page of the lot requests the API anonymously. For anonymous users the server returns only retail (`listings/views.py:76-77`), so any wholesale lot opens as 404 | `frontend/components/listings/ListingCard.tsx:26`, `frontend/app/b2b/page.tsx:78,87`, `frontend/app/listings/[id]/page.tsx:14` |
| 09-Q3 | important | «Порахувати вартість» [Calculate the cost] substitutes `listing.price` (retail price in `listing.currency`, possibly UAH/EUR) into the field «Ціна аукціону ($)» [Auction price ($)]. The result is overstated or calculated in the wrong currency | `frontend/components/listings/ListingDetail.tsx:110`, `frontend/app/calculator/page.tsx:25` |
| 09-Q4 | important | There is no field `battery_capacity_kwh` for electric cars. The server takes 0 (`pricing/serializers.py:19`, `pricing/views.py:320`), excise = rate × 0 (`pricing/calculator.py:190`), so for EVs it is always 0 | `frontend/app/calculator/page.tsx:68-75`, `frontend/api/pricing.ts:4-13` |
| 09-Q5 | important | The breakdown has no delivery within Ukraine, no broker services, no certification/registration. The exchange-rate date and the tariff date (`exchange_rate_date`, `rates_validity_date`) are not shown, and they are not in the type either | `frontend/components/calculator/CalcBreakdown.tsx:29-37`, `frontend/lib/types.ts:84-89` |
| 09-Q6 | important | Calculator errors: raw JSON instead of a clear message. The 422 «нет активных тарифов» [no active tariffs] is not turned into «калькулятор ещё не настроен» [the calculator is not configured yet] | `frontend/app/calculator/page.tsx:45-48` |
| 09-Q7 | important | An anonymous user with an expired token in localStorage gets 401 on the `AllowAny` calculator request (JWT authentication rejects the invalid token). The client then redirects to `/login` and the form is lost. The logic is visible from the code; not checked at runtime | `frontend/api/client.ts:31-38` |
| 09-Q8 | important | The dealer application reads `err.detail`, but the client puts the server response into `err.data`. Because of this the 409 «already has a pending application» (`users/views.py:136-137`) and field errors (phone, URL) are never shown, the user sees a generic «Помилка» [Error] |  `frontend/app/dealers/apply/page.tsx:64`, `frontend/api/client.ts:43` |
| 09-Q9 | desirable | The dealer application page does not check the current application or status: `dealersApi.getApplication` is not used anywhere. An already verified dealer sees the form. For an anonymous user the form flashes before the redirect (`loading=false`, `user=null`) | `frontend/api/dealers.ts:17-18`, `frontend/app/dealers/apply/page.tsx:24-28` |
| 09-Q10 | important | In B2B `b2bBoard().then().finally()` has no `catch`: 403, 500 and network failure are shown as «Оптових лотів поки немає» [No wholesale lots yet]. Only the first page is loaded, no pagination and filters (the API supports them: `listings/views.py:100-107`) | `frontend/app/b2b/page.tsx:23,53,64-67` |
| 09-Q11 | desirable | The interface language is mixed: the calculator breakdown and the catalog filters are in Russian, the rest of the site is in Ukrainian | `frontend/components/calculator/CalcBreakdown.tsx:19-41`, `frontend/components/listings/ListingFilters.tsx:19-60` |
| 09-Q12 | desirable | Filters: `<label>` without `htmlFor`/`id` (accessibility). Uncontrolled `defaultValue` values are not synchronised on back navigation. «Макс. цена ($)» [Max price ($)], but the server compares `price__lte` without regard to currency (`listings/views.py:29-31`). No sorting, make, year | `frontend/components/listings/ListingFilters.tsx:19,32,46-52,56-63` |
| 09-Q13 | desirable | Pagination only «Назад/Далі» [Back/Next]. `Number(rawPage)` is not checked for NaN | `frontend/app/listings/ListingsGrid.tsx:37-38,49-68` |
| 09-Q14 | desirable | SEO: canonical `/listings/<id>`, while cards and the sitemap lead to `/listings/<id>-make-model-year` (duplicates). No JSON-LD (Vehicle/Offer). No 301 to the canonical slug | `frontend/app/listings/[id]/page.tsx:43`, `frontend/app/sitemap.ts:45`, `frontend/components/listings/ListingCard.tsx:26` |
| 09-Q15 | desirable | Mobile layout: the calculator form is always `grid-cols-2`; the breakdown table with 3 columns has no `overflow-x-auto`. Not checked in a browser | `frontend/app/calculator/page.tsx:56`, `frontend/components/calculator/CalcBreakdown.tsx:20` |
| 09-Q16 | desirable | The dictionaries of statuses and fuel are duplicated in 4 places. Any unknown status is shown as «Продано» [Sold] | `frontend/components/listings/ListingCard.tsx:7-15`, `frontend/components/listings/ListingDetail.tsx:10-12,92`, `frontend/app/listings/[id]/page.tsx:38`, `frontend/components/listings/ListingFilters.tsx:25-43` |
| 09-Q17 | desirable | Dead code: `listingsApi.list`/`detail` and the local `buildQuery` are not used after the move to SSR. `pricingApi.myCalculations` is not used in the package (where it is used is not checked) | `frontend/api/listings.ts:13-25` |
| 09-Q18 | desirable | Client-side container tracking only in the cabinet, no `catch` in the fetch. No public tracking by container number/VIN (outside the package, for the summary) | `frontend/app/me/shipments/page.tsx:31-34` |

## Tests

**What is covered (Playwright, `frontend/e2e/`):**
- `catalog.spec.ts` (5 tests): `/listings` responds 200, no demo banner on the catalog, the calculator form fields are labelled and there is a banner, the calculation gives the full breakdown, 404.
- `negative.spec.ts` (9 tests, of which 5 about the calculator): negative and non-numeric price, volume above the limit, year < 1990, empty form. All checks are only at the level of browser HTML validation.
- `ssr.spec.ts` (4 tests): the import catalog returns content without JS.
- `home.spec.ts`, `test-1.spec.ts`: transitions to the calculator and the catalog.

**Django:** `listings/tests.py` (12 tests, including B2B gating on the detail view), B2B/dealers partly in `users/tests.py` and `tests/test_e2e.py` (the number of tests specifically for these endpoints is not checked).

**Not covered:** the B2B page, the dealer application, the lot card and its metadata, filters and pagination, calculator errors (422/500), mobile layout, application after the calculation (it does not exist).

**Required scenarios:**
- Playwright: calculation → application form → successful submission → screen «заявку отримано, брокер зв'яжеться» [application received, the broker will contact you] (success). Sending without consent and without a phone is blocked (error).
- Playwright: the calculator with no tariffs (422) shows a clear «не настроено» [not configured], not JSON.
- Playwright: an electric car with battery capacity → excise ≠ 0.
- Playwright: `/b2b` for a guest → redirect to `/login`. For a regular user → «Доступ обмежено» [Access restricted]. For a user with `role=admin` without `is_staff` → «Доступ обмежено» (regression 09-S2). For a verified dealer → the list; the transition to a lot does not give 404 (09-Q2).
- Playwright: `/dealers/apply` repeated submission → the 409 message is visible. An invalid URL of documents → a field error is visible.
- Playwright: `/listings` filter + pagination keep the parameters. `/listings/<id>` contains title/og:image/canonical, and the canonical matches the URL from the sitemap.
- Playwright (viewport 375px): the calculator and the breakdown without horizontal scrolling.
- Django: the application endpoint (201, 400 without consent, throttle, notification to the broker mocked), access to applications only for broker/admin (401/403).

## Summary

Readiness of the package about 55%. The catalog (SSR, empty and error states, SEO metadata, force-dynamic) is generally ready. The calculator counts on the server, the demo banner is present. The main scenario of the brief breaks at the calculation.

Critical:
- **09-Q1**: no application after the calculation (neither form, nor endpoint, nor model).
- **09-Q2**: lots from the B2B board open as 404, because the lot's SSR requests the API anonymously, while wholesale lots are visible only to dealers.

Important:
- **09-S2**: the client-side B2B check uses the self-chosen `role`, not `is_staff`.
- **09-S3**: Copart/IAAI photos are proxied and go into og:image (#11).
- **09-S1**: JWT in localStorage (known).
- **09-Q4**: excise for electric cars is always 0, because there is no battery field.
- **09-Q3**: the lot price is substituted as the auction price in USD.
- **09-Q8**: dealer application errors (409, field errors) are not shown.
- **09-Q6, 09-Q10**: raw JSON and silent errors instead of an honest «не настроено» [not configured].
- **09-C1, 09-C2, 09-C3**: reference lists, percentages and the demo flag are built into the frontend or into the build variable.
- **09-Q5**: no delivery within Ukraine and no broker services in the breakdown.
- **09-Q7**: an expired token throws an anonymous user out of the calculator to `/login`.

Count of findings: critical 2 / important 13 / desirable 14 (total 29).
