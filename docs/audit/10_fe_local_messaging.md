# Audit: 10 — Frontend: ads and communication

Branch `finish-site` @ `d4cbfab`, date 2026-09-25. The code was not changed. The cabinet pages (`frontend/app/me/*`: messages, deals, notifications, my ads, favourites, saved searches) are not part of this package. I touch them only where they call the API modules of this package.

## Composition

**Pages (app):**

| File | Lines | Route | Type |
|---|---|---|---|
| `frontend/app/ua/page.tsx` | 74 | `/ua`: catalogue of ads across Ukraine | server, `force-dynamic` |
| `frontend/app/ua/LocalCatalogGrid.tsx` | 79 | catalogue grid and pagination | server |
| `frontend/app/local/new/page.tsx` | 24 | `/local/new`: submitting an ad | client |
| `frontend/app/local/[id]/page.tsx` | 42 | `/local/<id>`: ad page (SSR and metadata) | server |
| `frontend/app/local/[id]/LocalListingDetail.tsx` | 216 | body of the ad page | client |
| `frontend/app/local/[id]/edit/page.tsx` | 37 | `/local/<id>/edit`: editing | client |

**Components:**

| File | Lines | Purpose |
|---|---|---|
| `frontend/components/local/LocalListingCard.tsx` | 72 | card in the catalogue, badge «ТОП» |
| `frontend/components/local/LocalListingFilters.tsx` | 181 | catalogue filters, state in the URL |
| `frontend/components/local/LocalListingForm.tsx` | 429 | create and edit form, VIN autofill, photo selection |
| `frontend/components/local/PhotoUploadBlock.tsx` | 143 | upload, deletion and choice of the main photo (edit mode) |
| `frontend/components/local/PromoteModal.tsx` | 135 | choice of the promotion tariff and transition to LiqPay |
| `frontend/components/local/SaveSearchButton.tsx` | 117 | saving the current search |
| `frontend/components/favorites/HeartButton.tsx` | 74 | add to favourites or remove |
| `frontend/components/messaging/WriteSellerButton.tsx` | 86 | first message to the seller |
| `frontend/components/reports/ReportButton.tsx` | 126 | report on an ad or a user |

**API modules (frontend/api):** `local.ts` (71), `favorites.ts` (23), `saved-searches.ts` (21), `messages.ts` (35), `deals.ts` (27), `notifications.ts` (18), `reports.ts` (7). In total 202 lines.

**Endpoints used:** `/api/v1/local/listings/` (list/create), `/api/v1/local/listings/<id>/` (GET/PATCH/DELETE), `.../images/`, `.../images/<img>/` (DELETE/PATCH), `.../contact/`, `.../promote/`, `/api/v1/local/regions/`, `/regions/<id>/cities/`, `/vin-prefill/<vin>/`, `/tariffs/`, `/my-listings/`, `/api/v1/favorites/` (+`status/`), `/api/v1/saved-searches/`, `/api/v1/messages/{conversations,start,unread-count}/`, `/api/v1/deals/...`, `/api/v1/notifications/...`, `/api/v1/reports/`.

It has no models of its own, it is frontend.

## Functions

| Function | State | File:lines | Comment |
|---|---|---|---|
| Catalogue `/ua` with SSR | done | `app/ua/page.tsx:35-74`, `LocalCatalogGrid.tsx:16-79` | Server rendering, whitelist of parameters (`page.tsx:29-33`). An API failure differs from an empty result (`LocalCatalogGrid.tsx:23-44`) |
| Filters and URL state | partly | `LocalListingFilters.tsx:14-67` | Filters are written to the URL and read from it. The state is taken from the URL only on mount, it is not synchronised on «back». `body_type` has no `convertible`/`other` (`:126-135`), although they are in the form (`LocalListingForm.tsx:289-290`) |
| Pagination | partly | `LocalCatalogGrid.tsx:46-76` | A link to each page is output. With `?page=abc` we get `currentPage=NaN` (`:48`). `PAGE_SIZE=20` is hardcoded and must match `core/settings.py:241` |
| SEO of the catalogue | partly | `app/ua/page.tsx:14-23` | Static title and description, no canonical and no noindex for combinations of filters |
| Ad page (SSR) | done | `app/local/[id]/page.tsx:10-42` | SSR goes anonymously. `generateMetadata` and the OG image are in place. No JSON-LD and no canonical |
| Phone on click, not in the SSR HTML | done | `LocalListingDetail.tsx:52-67`, backend `local_listings/serializers.py:133-134`, `views.py:364-377` | Detail always returns `contact_phone=None`. The phone comes only from `/contact/` (auth, throttle `contact`, only ACTIVE). There is no phone in the SSR HTML |
| Definition of «I am the owner» | broken | `LocalListingDetail.tsx:38` | The owner is determined by comparing the display name (see 10-Q2) |
| Submitting an ad | partly | `LocalListingForm.tsx:137-181`, `app/local/new/page.tsx` | First create, then upload photos. After success the screen «на модерации» (on moderation) (`:187-199`). Field errors are shown partly (10-Q4). A photo upload error is lost (10-Q5) |
| Editing | broken | `app/local/[id]/edit/page.tsx:22-25`, `LocalListingForm.tsx:90,141-149` | Every save erases the seller's phone and sends an active ad for re-moderation again (10-Q1, 10-Q3) |
| Photos: client check | partly | `LocalListingForm.tsx:12-17,36-37`, `PhotoUploadBlock.tsx:24-40,77-84` | The type is checked only by the `accept` attribute. The size is not checked on the client, although the text says «до 8 МБ» (up to 8 MB). The limit 15 is hardcoded. A server check exists (`views.py:279-297`) |
| Photos: main and deletion | partly | `PhotoUploadBlock.tsx:42-58,117-136` | The buttons are visible only on hover, unavailable on touch devices. Drag-and-drop is promised, but there is no drop handler (`:99`) |
| VIN autofill | done | `LocalListingForm.tsx:118-135` | — |
| Moderation statuses in the UI | partly | `LocalListingForm.tsx:187-199`; the statuses themselves in `app/me/local-listings/page.tsx:16,210-216` (outside the package) | On the edit page there is neither the status nor `rejection_reason`. The owner does not see his own pending ad via `/local/<id>`: SSR is anonymous, it will be 404 |
| Favourites (heart) | partly | `HeartButton.tsx:13-45`, `api/favorites.ts` | Only on the detail page, there is none in the catalogue cards. Errors are swallowed silently (`:40-41`). DELETE is sent with a body (`favorites.ts:13-16`) |
| Saved searches | done | `SaveSearchButton.tsx`, `api/saved-searches.ts` | `ordering` also gets into the filters, so after any «Применить» (apply) the button appears even without real filters (`LocalListingFilters.tsx:57`, `SaveSearchButton.tsx:18`) |
| Reports | partly | `ReportButton.tsx:33-51`, `api/reports.ts` | The error message from the server is not shown (10-Q6). For an anonymous user the button is not visible (`:31`) |
| Write to the seller | done | `WriteSellerButton.tsx:28-40`, `api/messages.ts:21-31` | Hidden for the «owner», but the owner is determined incorrectly (10-Q2) |
| Correspondence (polling/ws) | partly | `api/messages.ts`; polling in `app/me/messages/page.tsx:82`, `components/layout/Header.tsx:23` (outside the package) | Only polling (counter every 30 s), no WebSocket. Acceptable for the current scale |
| Deals (API) | done (API) | `api/deals.ts` | `sellerRating` is not used anywhere. `listingBuyers` returns the buyers' emails (10-S3) |
| Notifications (API) | done | `api/notifications.ts` | The type of `markAllRead` `{marked: string}` does not match `markRead` `{marked: number}` (`:13,17`) |
| Promotion with payment | partly | `PromoteModal.tsx:32-56` | Prices come from the server (`/tariffs/`). The checkout sum is calculated by the server (`views.py:402-452`), only `tariff` comes from the client, so #24 does not apply here. The SANDBOX banner is hardcoded (10-C1). There is no empty state for an empty list of tariffs |
| Empty and error states | partly | see 10-Q7 | The catalogue is done well, the rest is silent or shows emptiness |
| Mobile layout | partly | see 10-Q9 | — |
| XSS | done | — | There is no `dangerouslySetInnerHTML` in the package. The description is output as text (`LocalListingDetail.tsx:209-210`), `tel:` with a prefix is safe |

## Check against BRIEF.md

| Brief item | Status | Comment |
|---|---|---|
| §1.2 C2C: submission, moderation, photos, filters, favourites, saved searches, reports, deals, correspondence, promotion | mostly matches | All elements are present on the front end. Editing is broken (10-Q1, 10-Q3) |
| §2 «everything is configured without code change» | partly contradicts | Photo limits (15 and 8 MB), SANDBOX banner, maximum year 2026, page size 20 are hardcoded on the front end, while on the back end they are configured through `.env` (`core/settings.py:322-323`) |
| §2 «test marks disappear automatically» | contradicts | The banner «Тестовий режим (SANDBOX)» is always shown (`PromoteModal.tsx:70-74`), even with `LIQPAY_SANDBOX=false` |
| §2 honest status «not configured» | missing | PromoteModal does not distinguish «LiqPay not configured» from «an error». The back end creates a checkout with empty keys (`payments/liqpay_client.py:35-40`), it is not verified what the user will see then |
| §3 JWT not in localStorage | contradicts | All modules of the package work through `api/client.ts`, and it reads tokens from `localStorage` (`frontend/api/client.ts:4,13,22,71`). The main finding of package 08, here for the link |
| §3 no leaks through SSR HTML | partly | The phone does not get into SSR. But `owner_name` with an empty name equals the local part of the email (`local_listings/serializers.py:92-95`) and is given to the public SSR (`LocalListingDetail.tsx:145`) (10-S1) |
| §3 phone and email are seen only by the owner or a role | partly | The phone is seen by any authorised user (as intended). `listing-buyers` gives the seller the emails of the correspondents (10-S3) |
| §3 uploads: type and size check | partly | Only on the server. On the client only `accept`, the size is not checked |
| §4 stage 6: mobile version, empty states, SEO, accessibility | partly | See 10-Q7…Q11 |
| §5 Playwright for functions | missing | There are no e2e tests for submission, phone, favourites, reports, correspondence and promotion (see «Tests») |

## Security and personal data

| ID | Level | Problem | File:line | How to fix |
|---|---|---|---|---|
| 10-S1 | important | With an empty first and last name the public `owner_name` equals the local part of the email. It gets into the SSR HTML of the ad page and into the catalogue | `LocalListingDetail.tsx:145`, `LocalListingCard` (via the list), backend `local_listings/serializers.py:92-95` | Backend: return «Продавець» / a nickname, not part of the email |
| 10-S2 | important | Tokens in `localStorage`. All calls of the package (contact, correspondence, deals, reports) are authorised with a Bearer token from `localStorage` | `frontend/api/client.ts:4,22,71` | Switch to httpOnly cookie + CSRF (task of package 08) |
| 10-S3 | important | `dealsApi.listingBuyers` returns the emails of everyone who wrote about the ad. The seller sees the buyers' emails | `frontend/api/deals.ts:23-26`, backend `deals/views.py:102` | Return id and display name without email (check against package 06) |
| 10-S4 | desirable | «I am the owner» is determined on the client by a name match. Not a vulnerability, since the backend checks the rights, but two users with the same name see «Редагувати» (edit) on other people's ads | `LocalListingDetail.tsx:38` | The backend returns `is_owner`, or compare `owner_id` with `user.id` |
| 10-S5 | desirable | The edit page does not check the owner on the client. A stranger sees the editing form of an active ad, saving fails with 403 | `app/local/[id]/edit/page.tsx:22-34` | Load via `/my-listings/<id>` or check `is_owner`, otherwise 404 |
| 10-S6 | desirable | There is no check of the size and number of photos on the client before sending. Large files go in full, refusal comes only from the server | `LocalListingForm.tsx:12-17`, `PhotoUploadBlock.tsx:24-30` | Check `file.size`/`file.type`/limit before upload, take the limits from the API |
| 10-S7 | desirable | Redirects to `/login` do not keep `next`, so after login the user loses the context. If `next` is added, a check against open-redirect is needed | `LocalListingDetail.tsx:54`, `HeartButton.tsx:29`, `WriteSellerButton.tsx:24`, `SaveSearchButton.tsx:23`, `app/local/new/page.tsx:12` | Add `?next=` with a check of the relative path |

No XSS found: there is no `dangerouslySetInnerHTML` in the package, the user text is output as React text.

## Readiness for configuration

| ID | What is hardcoded / stub | File:line | Where to move |
|---|---|---|---|
| 10-C1 | The banner «Тестовий режим (SANDBOX)» is always output | `PromoteModal.tsx:70-74` | The flag `sandbox` from the API (it is already in the checkout response, `payments/liqpay_client.py:88`), better to give it in `/tariffs/` or in a public `/config/` |
| 10-C2 | The limit of 15 photos and «до 8 МБ» | `LocalListingForm.tsx:14,31,36`, `PhotoUploadBlock.tsx:67,72,99` | Take from the API (`LOCAL_LISTING_MAX_PHOTOS`, `LOCAL_LISTING_PHOTO_MAX_SIZE_MB`, `core/settings.py:322-323`) |
| 10-C3 | Maximum year 2026 in the form | `LocalListingForm.tsx:248` | `new Date().getFullYear()+1` |
| 10-C4 | `PAGE_SIZE = 20` | `app/ua/LocalCatalogGrid.tsx:6` | Count from `next`/`count` in the response or take from the API |
| 10-C5 | Reference lists of fuel, gearbox, body and condition are duplicated in 4 places | `LocalListingCard.tsx:5-10`, `LocalListingFilters.tsx:89-135`, `LocalListingForm.tsx:262-298`, `LocalListingDetail.tsx:15-27` | A common module `lib/labels.ts` or choices from the API |
| 10-C6 | Text «Раз на день» (once a day) about the frequency of the saved-search mailing | `SaveSearchButton.tsx:94` | Check against the backend schedule or take from the settings |
| 10-C7 | The base URL of the API is duplicated in the ad page instead of `lib/server-api.ts` | `app/local/[id]/page.tsx:8-18` | Use `serverGet` |

## Code quality

| ID | Level | Problem | File:line |
|---|---|---|---|
| 10-Q1 | **critical** | **Editing erases the seller's phone.** The edit page loads the ad through the public detail, where `contact_phone` is always `None` (`local_listings/serializers.py:133-134`). The form gets `''`, PATCH sends `contact_phone: ''`, and the phone in the DB is erased at every save. `LocalListingOwnerSerializer` inherits the same nulling, so the owner does not see his own phone anywhere | `app/local/[id]/edit/page.tsx:24`, `LocalListingForm.tsx:90,147` |
| 10-Q2 | important | The owner is determined by a match of `owner_name`. The buttons «Редагувати», «Написати продавцю» and «Поскаржитися» are shown incorrectly when names match or after a name change | `LocalListingDetail.tsx:38,181-202` |
| 10-Q3 | important | The form always sends all fields, so any save of an active ad (even a change of phone) puts it into `pending`. The backend compares keys, not values (`local_listings/serializers.py:256-260`, `services.py:16`) | `LocalListingForm.tsx:141-152` |
| 10-Q4 | important | Validation errors are shown only for make, model, year, mileage_km, price, region, city, agreed_to_rules. Errors of `description` (anti-spam hard), `contact_phone`, `engine_cc`, `non_field_errors`, `detail` (ad limit, throttle 429) are not shown: the form silently does not save | `LocalListingForm.tsx:168-177`, display `:239-407` |
| 10-Q5 | important | If the photos were not uploaded after creation, `photoError` is set, but at once `setSubmitted(true)` replaces the form with the success screen, and the error disappears | `LocalListingForm.tsx:157-165,187-199` |
| 10-Q6 | important | ReportButton reads `err.detail`, while `apiFetch` puts the response into `err.data`. Server reasons for refusal (repeated report etc.) are not shown | `ReportButton.tsx:46`, `api/client.ts:43` |
| 10-Q7 | important | Empty and error states: the regions in the form did not load, and the ad cannot be submitted without explanations (`LocalListingForm.tsx:107`). The same in the filters (`LocalListingFilters.tsx:30`). The edit page on error silently takes to `/ua` (`edit/page.tsx:24`). `/local/new` renders `null` while loading (`new/page.tsx:15`). Favourites swallow errors (`HeartButton.tsx:40`). In PromoteModal there is no empty state of tariffs (`:79-111`) | see links |
| 10-Q8 | important | The owner cannot open his own pending, rejected or hidden ad via `/local/<id>`: SSR is anonymous, it will be 404. A sold ad also gives 404 instead of a «Продано» (sold) page | `app/local/[id]/page.tsx:10-18,40` |
| 10-Q9 | desirable | Mobile layout: the form `grid-cols-2`/`grid-cols-3` without breakpoints (`LocalListingForm.tsx:235,303,330`). The `/ua` header `flex justify-between` without wrapping (`app/ua/page.tsx:47-63`). Photo controls only on hover (`LocalListingForm.tsx:51`, `PhotoUploadBlock.tsx:117`) | see links |
| 10-Q10 | desirable | Accessibility: modal windows without `role="dialog"`/`aria-modal`, focus traps and closing by Esc (`PromoteModal.tsx:61`, `ReportButton.tsx:63`, `WriteSellerButton.tsx:52`, `SaveSearchButton.tsx:64`). `<label>` are not linked to fields (no `htmlFor`/`id`) in the filters and the form. The close button `×` without aria-label (`PromoteModal.tsx:66`) | see links |
| 10-Q11 | desirable | SEO: no canonical and no noindex for pages with filters, the title does not depend on filters (`app/ua/page.tsx:14-23`). No JSON-LD `Vehicle`/`Offer` on the ad page. In the title the price is not formatted (`app/local/[id]/page.tsx:27`). OG description is the whole description without a length limit (`:31`) | see links |
| 10-Q12 | desirable | Memory leak: `URL.createObjectURL` is called on each render and is never released | `LocalListingForm.tsx:44` |
| 10-Q13 | desirable | Filters are not synchronised with the URL on «back/forward» navigation (`useState` is initialised once) | `LocalListingFilters.tsx:14-27` |
| 10-Q14 | desirable | Pagination outputs all pages in a row. `page=abc` gives NaN | `LocalCatalogGrid.tsx:48,61` |
| 10-Q15 | desirable | Dead code: `localApi.list`, `localApi.myListings`, `dealsApi.sellerRating` are never called. `PhotoUploadBlock` promises drag-and-drop without a handler | `api/local.ts:24-25,48-49`, `api/deals.ts:20-21`, `PhotoUploadBlock.tsx:99` |
| 10-Q16 | desirable | `seller_avg_rating && …` with a value of 0 will output «0». An extra `useEffect` without the `router` dependency in edit | `LocalListingDetail.tsx:153`, `edit/page.tsx:22-25` |
| 10-Q17 | desirable | DELETE with a JSON body for favourites: some proxies and CDNs cut the body | `api/favorites.ts:12-16` |
| 10-Q18 | desirable | Cache of the ad page `revalidate: 60`: after removal from publication or a sale the ad is still visible for up to a minute | `app/local/[id]/page.tsx:12` |

## Tests

**What is covered:** in `frontend/e2e/` the package is touched only by `ssr.spec.ts` (`/ua` returns cards in the HTML, `/ua` is in the sitemap: `ssr.spec.ts:18,49-51`) and the navigation checks of the link to `/ua` (`home.spec.ts:36`, `test-1.spec.ts:37,56`). There are no unit tests of the front end (jest/vitest). I did not count the exact number of e2e tests of the package: not verified.

**Not covered:** submitting an ad, uploading photos, editing, showing the phone, favourites, saved searches, reports, the first message, promotion, moderation statuses.

**Needed Playwright scenarios:**
1. Submission: success (fields + 2 photos → screen «на модерации»). Error: a file >8 MB or a .gif is rejected with a clear message, the 16th photo is unavailable.
2. Editing: change the price → the phone is kept (regression 10-Q1). A change of only the phone does not send to moderation (10-Q3). A stranger gets 404/403 on `/local/<id>/edit`.
3. Ad page: in the HTML response (`page.request.get`) there is no phone and no email. An anonymous user clicking the button goes to `/login`. An authorised user sees the phone.
4. Form errors: anti-spam (a contact in the description) shows an error at the field `description`.
5. Filters: apply, get a URL with parameters, reload, the filters are restored. Check «back».
6. Favourites: add → it is in `/me/favorites`. An anonymous user goes to `/login`.
7. Saved search: save → it is in `/me/saved-searches`.
8. Report: success. A repeated report shows the text of the server error (10-Q6).
9. Write to the seller: leads to `/me/messages?conv=…`. The button is not visible to the owner.
10. Promotion: choosing a tariff leads to the URL `liqpay.ua/.../checkout` with the sum from the tariff. With `LIQPAY_SANDBOX=false` there is no banner.
11. Mobile viewport 375px: the form without horizontal scrolling, a photo can be deleted.

**Django tests (for the link, backend):** `PATCH` without `contact_phone` does not erase the phone. The owner serializer gives the owner his phone. `owner_name` does not contain part of the email.

## Summary

Readiness of the package is about **70 %**. The catalogue `/ua` with SSR, filters in the URL, phone on click (not in the SSR HTML), favourites, saved searches, reports, the first message and promotion (price from the server, the LiqPay checkout is built by the backend) are implemented. No XSS found.
- **10-Q1 (critical):** editing erases the seller's phone. The form gets `contact_phone=None` from the public detail and sends `''`.
- 10-Q3: any save of an active ad sends it for re-moderation again (the form sends all fields).
- 10-Q2 / 10-S4: «the owner» is determined by a name match.
- 10-Q4, Q5, Q6: server errors are lost (the fields description and detail, photos after creation, the text of the refusal in reports).
- 10-S1: part of the email in the public `owner_name`, gets into the SSR. 10-S3: `listing-buyers` gives the seller the buyers' emails. 10-S2: JWT in localStorage (package 08).
- 10-C1: the SANDBOX banner is hardcoded. 10-C2: photo limits are hardcoded. There is no client check of the photo size.
- 10-Q8: the owner does not see his own pending ad. A sold one gives 404.
- The mobile layout and the accessibility of the modals are partial. There are almost no Playwright tests for the C2C functions.

Count: critical 1 / important 10 / desirable 14 (+ 7 configuration findings C1–C7 without a level).
