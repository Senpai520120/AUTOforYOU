# Audit: 04 «Пригон» [Import from the USA] — listings/, vehicles/, cars/, shipments/

## Composition

### Files (lines)
| App | File | Lines |
|---|---|---|
| listings | models.py 93, views.py 107, serializers.py 45, permissions.py 19, urls.py 13, admin.py 12, apps.py 5, tests.py 166 | 460 |
| vehicles | models.py 50, views.py 23, serializers.py 17, urls.py 8, admin.py 17, apps.py 5, tests.py 2 (empty) | 122 |
| cars (legacy) | views.py 71, models.py 29, serializers.py 16, urls.py 8, admin.py 15, apps.py 5, tests.py 2 (empty) | 146 |
| shipments | models.py 96, admin.py 50, serializers.py 62, views.py 56, urls.py 8, apps.py 5, tests.py 99 | 376 |

Migrations:
- listings/0001–0003 — initial schemas of Listing; 0004 — `express_buyout_until`; 0005 — indexes status/channel/price; 0006 — normalization `status='active'`→`in_stock` + CheckConstraint on status/channel/currency.
- vehicles/0001 — Vehicle, VehicleImage; 0002 — `VehicleImage.source_url`; 0003 — index on fuel_type.
- cars/0001–0002 — Car, CarImage.
- shipments/0001 — Shipment, TrackingEvent.

### Models
- `Vehicle`, `VehicleImage` — vehicles/models.py:4, :40
- `Listing` (+ `ListingCurrency/Channel/Status`) — listings/models.py:29
- `Shipment`, `TrackingEvent` — shipments/models.py:7, :78
- `Car`, `CarImage` (legacy) — cars/models.py:5, :27
- Dealer models live in `users`: flag `CustomUser.is_verified_dealer` (users/models.py:36), `CustomUser.Role` without broker (users/models.py:25-28), `DealerApplication` (users/models.py:87-129); approval service — users/services.py:20-74; admin actions — users/admin.py:65-101; endpoints `/api/v1/dealers/apply/`, `/api/v1/dealers/application/` — users/urls.py:38-41. There is no `DealerProfile` model.

### Endpoints (core/urls.py)
| Path | View | Access |
|---|---|---|
| GET `/api/v1/listings/` | ListingListView listings/views.py:52 | AllowAny (retail; dealer/staff — everything) |
| GET `/api/v1/listings/<pk>/` | ListingDetailView listings/views.py:69 | AllowAny (wholesale → 404 for a non-dealer) |
| POST `/api/v1/listings/create/` | ListingCreateView listings/views.py:84 | IsAuthenticated (anyone) |
| GET `/api/v1/b2b/board/` | B2BBoardView listings/views.py:97 | IsVerifiedDealerOrAdmin |
| GET `/api/v1/vehicles/`, `/api/v1/vehicles/<pk>/` | vehicles/views.py:11, :21 | AllowAny (default core/settings.py:223-225) |
| GET `/api/v1/shipments/`, `/api/v1/shipments/<pk>/` | shipments/views.py:30, :51 | IsAuthenticated + filter watchers/staff |
| GET `/api/v1/auth/me/shipments/` | MyShipmentsView users/views.py:76 (neighbouring module) | IsAuthenticated, watchers |
| GET `/api/calculate/`, `/api/list/` | cars/views.py:26, :58 (legacy) | AllowAny |
| POST `/api/v1/lots/import/` | integrations/views.py:206 (neighbouring) | IsAdminUser — the only source of lots |

Frontend pages: `/listings` (frontend/app/listings/page.tsx, SSR), `/listings/[id]`, `/b2b` (frontend/app/b2b/page.tsx), `/me/shipments` (frontend/app/me/shipments/page.tsx), `/dealers/apply` (frontend/app/dealers/apply/page.tsx).

## Functions

| Function | State | File:lines | Comment |
|---|---|---|---|
| Lot catalog (list) | partial | listings/views.py:52-63; frontend/app/listings/page.tsx:56-80 | Works: SSR, pagination (PAGE_SIZE=20, core/settings.py:240-241; UI — frontend/app/listings/ListingsGrid.tsx:49-61), search make/model/VIN, sorting price/created_at, filters status/fuel_type/currency/max_price. No filters by year, make, mileage, auction, damage. Invalid `max_price` → 500 (see 04-Q1). |
| Catalog data source | partial | integrations/importer.py:16-77; integrations/views.py:206-236; integrations/providers.py:369-374 | Lots get in only via manual admin import (`/api/v1/lots/import/`, manual or Apify). No periodic sync, no «live» Copart/IAAI catalog. If `final_bid` is missing, the listing price = 0 (importer.py:60,67). Photos — hotlink to `source_url` on the auction (issue #11). |
| Lot card | done | listings/views.py:69-78; frontend/components/listings/ListingDetail.tsx | Shows VIN, lot, photos (`image` or `source_url`). |
| N+1 in the catalog | done | listings/views.py:10-11; listings/tests.py:94-116 | select_related vehicle/seller + prefetch images; the test fixes 3 queries. |
| Creating a listing via API | broken (in meaning) | listings/views.py:84-86; listings/serializers.py:34-45 | Any registered user writes into the import catalog without moderation (see 04-S1). The UI does not use it. No update/delete. |
| B2B board | partial | listings/views.py:97-107; listings/permissions.py:4-19; frontend/app/b2b/page.tsx:17-27 | Backend checks `is_verified_dealer or is_staff`. The frontend loads only page 1 without filters (`b2bBoard({})`, page.tsx:23) and decides access by `role==='admin'` instead of `is_staff` (page.tsx:17). Express buyout is sorted to the top; an expired `express_buyout_until` still lifts the listing (ordering by `is_express_buyout`, views.py:103). |
| Dealer application → verification | done (minimal) | users/services.py:20-63; users/admin.py:65-101 | Application → admin action «Одобрить» [Approve] → `is_verified_dealer=True, role='dealer'`. Notification — email with `fail_silently=True` (users/services.py:74), no Telegram. No revocation of verification through the application; the `status` field is edited directly in the admin form without changing the flag (users/admin.py:98-101, see 04-Q6). Documents — URL only (users/models.py:102). |
| Wholesale gating in the catalog | done | listings/views.py:61-62, :76-77 | Covered by tests. Can be bypassed via `/api/v1/vehicles/` (04-S2). |
| Containers: creation/statuses | partial | shipments/admin.py:14-33; shipments/models.py:17-25, :62-75 | Creation and status change only in admin. TrackingEvent is created automatically on a status change (admin.py:26-33), but the admin bypasses `VALID_TRANSITIONS`; `advance_status()` is called nowhere (dead code). |
| Containers: who sees them | done | shipments/views.py:8-20, :36-41, :55-56; shipments/tests.py | Only watchers and staff; anonymous 401, someone else's 404. Covered by 10 tests. |
| Linking a client to a container | stub | shipments/models.py:47-50; frontend/app/me/shipments/page.tsx:130 | Watchers are added only by the admin manually («Зверніться до менеджера» [Contact the manager]). No link to the client's application/deal. |
| Notifying the client about a status change | missing | shipments/admin.py:26-33 | Neither email, nor Telegram, nor in-app (grep over notifications/, telegram_bot/ — no mentions of Shipment). |
| Container detail page (event history) | missing in frontend | shipments/views.py:51; frontend/app/me/shipments/page.tsx | The details API exists, the frontend shows only a list with a progress bar, without events/photos/ETA history. The port is shown as a raw code (`s.arrival_port_eu`, page.tsx:159). |
| Photo upload (VehicleImage, TrackingEvent) | partial | vehicles/models.py:42; shipments/models.py:87; vehicles/admin.py:6-9; shipments/admin.py:7-11 | Only via admin. Type is checked by ImageField/Pillow; size, EXIF, renaming — no (04-S4). |
| Legacy cars `/api/calculate/`, `/api/list/` | works, outdated | cars/views.py:26-71; core/urls.py:34 | The owner decided not to touch it — statement only (04-S3, 04-C1). The frontend does not call it. |

## Check against BRIEF.md

**Matches**
- Section 1: lot catalog, container tracking, B2B for verified dealers — the framework exists.
- Section 3 «Access to data»: containers are closed to outsiders, 401/404 tests exist (shipments/tests.py:44-99); wholesale detail is closed (listings/tests.py:48-75).
- Section 3 «Roles»: B2B access by `is_staff`, not by the self-assignable `role` (listings/permissions.py:8-19).

**Contradicts**
- Section 2 «everything from the admin, no hard-coding»: legacy `/api/calculate/` uses hard-coded rates and `float`, without `is_estimate` (cars/views.py:29-52) — public and in OpenAPI.
- Section 3 «File uploads: type, size, EXIF, safe names»: EXIF is removed nowhere (grep `exif` over the project — empty), there is no size limit for VehicleImage/TrackingEvent, names are original (`upload_to='vehicle_photos/'`, `'tracking_photos/'`).
- Section 3 «No leaks through lists»: `/api/v1/vehicles/` publicly returns all cars, including wholesale-only and those in containers (04-S2).
- Section 1 «B2B for verified resellers»: any logged-in user can publish a wholesale/retail listing on their own (04-S1).
- Section 6 «No silent stubs»: import sets `make/model='Unknown'`, `year=2000`, `price=0` when data is missing (integrations/importer.py:38-41, :60).

**Missing**
- Notifying the client about a container status change (section 1 + brief section 5 «Telegram bot: notifications»).
- Linking a container to an application/client, self-service tracking by the client.
- The broker role (users/models.py:25-28 — only buyer/dealer/admin) — the broker manages containers through is_staff.
- A «lot source» adapter with real/demo and a status in admin — partly in integrations (not audited here); no periodic catalog update.
- Notifying a broker about a new dealer application (only an email to the applicant after the decision exists).
- Playwright tests for B2B, containers, the dealer application.

## Security and personal data

| ID | Level | Problem | File:line | How to fix |
|---|---|---|---|---|
| 04-S1 | critical | `POST /api/v1/listings/create/` is open to any logged-in user: one can publish a listing for **any** `vehicle` (someone else's imported lot with photos), with any price, `channel=wholesale`, `status=sold`, `is_express_buyout`, and attach someone else's `calculation`; without moderation it goes straight into the public import catalog. The UI does not use this endpoint. | listings/views.py:84-86; listings/serializers.py:34-45 | Restrict to `IsAdminUser`/broker (or remove the URL), validate ownership of `calculation`, introduce moderation. |
| 04-S2 | important | `/api/v1/vehicles/` and `/<pk>/` — AllowAny, `fields='__all__'`: they return VIN, lot number, damage of all cars, including wholesale-only ones and those tied to clients' containers. Bypasses B2B gating and the purpose of the shipments fix (shipments/views.py:12-16). | vehicles/views.py:11-23; vehicles/serializers.py:12-17; core/settings.py:223-225 | Limit the selection to cars that have a retail listing, or close the endpoint (the frontend does not use it). |
| 04-S3 | important | Legacy `/api/calculate/` is public, calculates on hard-coded rates, `float`, without `is_estimate`, in OpenAPI (deprecated). Risk: a third-party/old client shows the user an «exact» price. The owner decided not to touch it — recorded. | cars/views.py:26-54; core/urls.py:34 | (owner's decision) — at minimum: disable the URL with a flag or add `is_estimate: true`. |
| 04-S4 | important | VehicleImage/TrackingEvent photos: no EXIF removal (GPS from the broker's phone at the port), no size limit, original file names. Tracking photos are served publicly via `/media/` (nginx/nginx.conf:24-25) while the container API is closed. | vehicles/models.py:42; shipments/models.py:87; nginx/nginx.conf:24 | Common validator/`save()` hook: Pillow re-save without EXIF, limit from .env, `uuid` name; tracking photos — via private storage/signed URLs. |
| 04-S5 | desirable | `ListingSerializer` publicly returns `seller` (user id) and `calculation` (calculation id) — enumeration of staff/calculation ids. | listings/serializers.py:17-19 | Remove `seller`/`calculation` from the public serializer. |
| 04-S6 | desirable | The frontend B2B decides access by `user.role === 'admin'` instead of `is_staff` — a mismatch with the backend (users/serializers.py:51-54 describes exactly this bug for the header). No leak (the backend returns 403), but the UX breaks. | frontend/app/b2b/page.tsx:17 | Replace with `user.is_staff`. |
| 04-S7 | desirable | Dealer verification is only a flag; it can be revoked only by manually clearing `is_verified_dealer`; changing the application `status` in the admin form does not touch the flag. Documents — external URL without checks. | users/admin.py:98-101; users/models.py:102; users/services.py:40-50 | `status` read-only, action «Отозвать верификацию» [Revoke verification] through the service. |

## Readiness for configuration

| ID | What is hard-coded / stub | File:line | Where to move it |
|---|---|---|---|
| 04-C1 | Legacy calculator rates: auction 10%/600, delivery 2200, excise 50/75, duty 10%, VAT 20% | cars/views.py:34-42 | Do not touch by the owner's decision; when switched off — `.env` flag `LEGACY_CARS_API_ENABLED`. |
| 04-C2 | EU ports — only Klaipeda/Gdansk in TextChoices | shipments/models.py:27-29 | A reference model of ports in admin. |
| 04-C3 | Import: fallbacks `'Unknown'`, `year=2000`, `price=0`, `status=in_transit`, `channel=retail` | integrations/importer.py:38-45, :60-70 | Do not substitute fake data — reject the import / mark as draft; the default channel — a setting. |
| 04-C4 | Sender address `noreply@autoforyou.ua` in the letter about the dealer application decision (neighbouring module) | users/services.py:74 | `DEFAULT_FROM_EMAIL` from .env. |
| 04-C5 | «промт 7»/«промт 11» TODOs: moving photos to S3, Telegram notification to the dealer | vehicles/models.py:43; users/services.py:8, :73 | Close with tasks; `source_url` — hotlink to Copart/IAAI (issue #11). |
| 04-C6 | Catalog page size 20 — global | core/settings.py:241 | Acceptable; if needed — `.env`. |

## Code quality

| ID | Level | Problem | File:line |
|---|---|---|---|
| 04-Q1 | important | `max_price=abc` → an unhandled `django.core.exceptions.ValidationError` in `filter()` → HTTP 500 (checked in shell: ValidationError is raised, while `except` catches only ValueError/TypeError). The catalog is public and SSR. | listings/views.py:29-33 |
| 04-Q2 | important | No notifications to the client on a container status change; `advance_status()` is dead code, the admin bypasses `VALID_TRANSITIONS`. | shipments/models.py:62-75; shipments/admin.py:26-33 |
| 04-Q3 | important | An expired express buyout stays at the top of the B2B board (sorting by a boolean flag, not by `is_express_active`). | listings/views.py:103; listings/serializers.py:26-31 |
| 04-Q4 | desirable | Duplication: `MyShipmentsView` repeats `ShipmentListView` (the same watchers filter). | users/views.py:76-86; shipments/views.py:30-41 |
| 04-Q5 | desirable | N+1 in admin: `vehicle_count` → `obj.vehicles.count()` for each row; `TrackingEvent.__str__` hits `shipment`. | shipments/admin.py:22-23; shipments/models.py:95-96 |
| 04-Q6 | desirable | The `status` field of DealerApplication is editable in the admin form — approving through the form does not set `is_verified_dealer`. | users/admin.py:98-101 |
| 04-Q7 | desirable | No index for the default catalog sorting `-created_at` (Listing) and for `Shipment.status`; `VehicleImage` has no `ordering` and no «one main photo» constraint. | listings/models.py:62-68; shipments/models.py:54-57; vehicles/models.py:48-50 |
| 04-Q8 | desirable | A useless `try/except` around a lazy `filter()`; the status/channel/currency filters are not validated against choices (silently empty response). | listings/views.py:14-34 |
| 04-Q9 | desirable | The frontend `/me/shipments` shows the raw port code and does not show event history/photos; the B2B page has no pagination and no filters. | frontend/app/me/shipments/page.tsx:159; frontend/app/b2b/page.tsx:23 |
| 04-Q10 | desirable | Mixed languages: docstrings/comments in shipments — Ukrainian, listings — Russian (not critical, for consistency). | shipments/views.py:9-17; shipments/tests.py:1-6 |
| 04-Q11 | desirable | Legacy `cars` — a dead app with a model, migrations and public URLs; `float` for money. Kept by the owner's decision. | cars/views.py:29-45; cars/models.py:16-17 |

## Tests

**Covered (Django)**
- listings/tests.py — 12 tests: wholesale-detail gating (5), number of catalog queries (2), CheckConstraint (5).
- shipments/tests.py — 10 tests: access for anonymous/someone else's/watcher/staff, no VIN for someone else's container.
- users/tests.py:129-200 — B2B board gating (4) and wholesale filter in the catalog (3); service/API of the dealer application (users/tests.py:36-125, 364+).
- tests/test_e2e.py:403-500 — B2B gating and the full cycle «application → approval → access» (≈10).
- vehicles/tests.py, cars/tests.py — empty (0).

**Playwright**: frontend/e2e/catalog.spec.ts — 2 tests for the catalog (200 + no demo banner), the rest — the calculator. B2B, containers, dealer application, lot card, filters/pagination — not covered.

**Django tests needed**
- `/api/v1/listings/create/`: buyer → 403 (after the 04-S1 fix); someone else's `calculation` → 400.
- `/api/v1/vehicles/`: anonymous does not see VINs of wholesale-only/container cars.
- `max_price=abc` → 400/ignored, not 500.
- B2B: an expired express buyout is not higher than a regular one.
- Container status change → a TrackingEvent is created and a notification goes to watchers (mock Telegram/email); an invalid transition is rejected.
- Approval/revocation of a dealer through admin actions; repeated application → 409.
- Photo upload: EXIF removed, excess size rejected, name replaced.

**Playwright scenarios needed**
- Catalog: filter + pagination (success), invalid `max_price` in the URL — the page does not crash (error).
- Lot card: retail opens; wholesale by direct link — 404 for a guest (bypass).
- B2B: a buyer sees «Доступ обмежено» [Access restricted], a verified dealer sees the board, staff without the admin role — the board is available.
- Dealer application: sending without consent is blocked; success — pending status in the cabinet.
- `/me/shipments`: a watcher sees the container and progress; a guest → redirect to /login; someone else's container via API — 404.

## Summary

Readiness of the «Пригон» [Import from the USA] package — about 55%. The catalog (SSR, pagination, search, no N+1) and the closing of containers/wholesale work and are covered by tests. But lots get into the catalog only through manual admin import, and there are no client notifications about container status changes.
Critical: **04-S1** — any logged-in user via `POST /api/v1/listings/create/` publishes a listing on any imported lot (including wholesale) without moderation.
Important: **04-S2** — the public `/api/v1/vehicles/` exposes VIN/lots of wholesale and container cars, bypassing B2B; **04-S3** — legacy `/api/calculate/` on hard-coded rates (not touched by the owner's decision, risk recorded); **04-S4** — no EXIF/size limit/safe names for photos, tracking photos are public via /media/; **04-Q1** — `max_price=abc` brings the catalog down with a 500; **04-Q2** — no notifications about container status, transitions in admin are not validated; **04-Q3** — an expired express buyout hangs at the top of B2B.
Dealer verification — the flag `users.CustomUser.is_verified_dealer` + `users.DealerApplication` (there is no DealerProfile model); there is no verification revocation and no broker role.
The frontend needs: B2B pagination/filters, container details and Playwright tests for B2B, containers and the dealer application.
