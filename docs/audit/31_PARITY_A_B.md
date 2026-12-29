# Benchmark comparison: package E1 (section A "Reference data and records", B "Submitting an ad")

Sources: docs/MARKETPLACE_STANDARD.md (A, B), docs/audit/05, docs/tasks/1.10, 3.2, 3.4, 4.2, 4.3, 4.4, 4.5, 6.4, docs/ANSWERS.md (Q9), code (spot checks).
The project code was not changed. Code lines were checked by Grep/Read on 2026-09-29.

Notation: status — present / partial / missing / already in task X.Y. Priority — Launch / Growth / Not needed (with reason).
"New" — tasks that are not in docs/tasks/; working names (Н-1…Н-5) are described at the end of the file. The numbering is assigned by the main session when ROADMAP is updated.

## Section A. Reference data and records

| Item | Status | What is missing (file:line) | Priority | Where |
|---|---|---|---|---|
| A1.1 Catalogue of makes and models (choice from a list, editing in the admin, import from an open source) | missing | `LocalListing.make/model` — free `CharField` (local_listings/models.py:122-123), in the form — text fields; `Vehicle.make/model` is also text (vehicles/models.py:17-18). There are no Make/Model models anywhere. Search — `icontains` (local_listings/filters.py:28,30), index `ll_make_idx` (models.py:182) is useless (05-Q12). Existing ads will have to be normalised by a migration | Launch: without a catalogue "Volkswagen/VW/Фольксваген" are different makes, search and filters fall apart, and saved searches and mailings lose matches | new Н-1 (E5 and E9 depend on it) |
| A1.2 Generations and modifications with years of production | missing | No Generation/Modification models; the generation field is absent in the ad | Growth: for the launch the make and the model are enough | new (after Н-1) |
| A1.3 Synonyms and normalisation ("VW" = "Volkswagen") | missing | No synonym table; the import of lots writes the make as it came from the source (integrations/importer.py, vehicles/models.py:17) | Growth: when choosing from the catalogue (Н-1), input by synonyms is needed only for importing lots and for search; migration of existing values is part of Н-1 | new (extension of Н-1) |
| A2.1 Catalogues of body / fuel / gearbox / condition | partial | Present, but as `TextChoices` in the code (local_listings/models.py:65-92: 5 fuel types, 4 gearboxes, 9 bodies, 3 conditions), not editable in the admin. The single front-end module `labels.ts` — in task 4.4 | Growth: the values are stable, editing through a release is acceptable; there are no prices or rates in them, the brief's principle is not violated | already in 4.4 (labels.ts, item 10-C5) |
| A2.2 Drive and colour | missing | No `drive_type`, `color` fields in `LocalListing` (models.py:122-150), nor in `Vehicle`, nor in the form/filter | Launch: drive and colour are basic fields and filters of any car site; without them the card looks unfinished | new Н-3 (same as B3.2) |
| A2.3 Power (hp/kW) | missing | No power field; only `engine_cc` (models.py:126, optional) | Growth | new (Н-3, second stage) |
| A2.4 Catalogues unified for C2C, the import-from-the-USA catalogue and the bot | partial | Two independent schemes: `LocalListing.FuelType` (models.py:65) and `Vehicle.FuelType` (vehicles/models.py:5); `Vehicle` has no body and gearbox. The match of values with the bot (telegram_bot) was not checked separately | Growth | new (after Н-1, together with E3) |
| A3.1 Regions and cities of Ukraine (full list by KATOTTG) | partial | `seed_regions.py` (181 lines): 24 oblasts + «місто Київ», ~300 cities, literal lists in the file, without the KATOTTG code; there is no Autonomous Republic of Crimea and no Sevastopol; villages and urban-type settlements are missing. `Region`/`City` without a `katottg` field (models.py:8-33). Runs at each start (`docker/entrypoint.sh`). Audit 05 does not cover completeness | Launch: a seller from a village or a small town cannot submit an ad, the answer «Місто не знайдено» (City not found) — lost users | new Н-2 |
| A3.2 City autocomplete | missing | Form: `<select>` of the oblast and then the list of cities (LocalListingForm.tsx:107-116, 333); with a full KATOTTG (tens of thousands of items) a list without search is unusable. API `regions/<id>/cities/` has no `q` parameter | Launch: mandatory together with the full KATOTTG (Н-2), otherwise A3.1 is useless | new Н-2 |
| A3.3 Every ad has a city | present | `city` FK PROTECT, `region` FK PROTECT, check "the city belongs to the oblast" (serializers.py:173-178, models.py:140-141) | — | — |
| A4.1 Currencies USD/UAH/EUR, the seller's currency is stored | present | `Currency` UAH/USD/EUR, field next to the price (models.py:94-97,133-136); the import `Listing` has it too (listings/models.py:12,49) | — | — |
| A4.2 Showing the price in the chosen currency at the NBU rate with the rate date | missing | The card and the detail show the price only in the seller's currency (frontend/components/local/LocalListingCard.tsx, LocalListingDetail.tsx); there is no currency switch and no conversion. Rates are in the DB (`pricing`), there is no endpoint for the listings front end | Growth: the buyer sees the seller's price, the converter is a convenience, not a requirement | new (after 4.4, together with E3) |
| A4.3 Sorting and price filter take conversion into account | already in task 4.4 | Now prices are compared without currency (local_listings/filters.py:41-50,88-94; 05-Q3). Task 4.4 introduces `price_uah`/`price_currency` and tests 23-D81 | Launch: "up to 10 000" lets through a car for 10 000 USD, these are false results | 4.4 (05-Q3) |
| A4.4 NBU rate: source, date, freshness | already in task 3.4 | `pricing/nbu.py:14` `fetch_and_save_rates` works, but an empty answer is silently skipped, the seed writes a "demo rate" without a mark (02-C8). Task 3.4: `source`, retries, warning about the age | Launch: the calculator and the money depend on the rate | 3.4 (02-C8, 02-Q13) |
| A5.1 Phone +380 (format and validation) | partial, already in 4.2 | In the create serializer `contact_phone` has no format validation (serializers.py:153-163, model `CharField(20)`, models.py:150); in task 4.2 the format is checked only in PATCH (the item about `validate_contact_phone`), for POST nothing is said. Registration: field `phone` in users/serializers.py:22 (validation was not checked); requests have E.164 in 2.1 | Launch: junk in the phone makes the ad useless, and messages and notifications go "nowhere" | 4.2 (add: the same check at creation; normalisation to `+380XXXXXXXXX`) |
| A5.2 VIN: 17 characters and allowed symbols | already in task 3.2 | Now only the length: local_listings/views.py:210, LocalListingForm.tsx:119; the symbols `[A-HJ-NPR-Z0-9]` are not checked (05-S8). Task 3.2 (03-S3) introduces a regex and a throttle in `VinPrefillView` | Launch: protection of the external API from junk requests | 3.2 (03-S3), 05-S8 |
| A5.3 VIN: check sum (North American) | missing | There is no check function for the 9th digit (grep over the project: neither `checksum` nor transliteration weights) | Growth: NHTSA itself returns an error for a wrong VIN; a local check saves calls | new (small, add to 3.2 during work or separately) |
| A5.4 Ukrainian licence plate (format) | missing | For C2C there is no field; the regex for the register is in 3.2 (03-S3), but the check of the format of the new Ukrainian plate (with regional codes) is not described | Growth: the licence plate field in the ad is needed only for autofill (B2.2) | 3.2 (for the register), for the ad — new (Н-3) |
| A5.5 Mileage (km, miles for the import) | partial | `mileage_km` `PositiveIntegerField` without an upper bound (models.py:125), the create/update serializers have no range check; for lots the mileage comes with a unit in `odometer` (integrations/tests.py:69, providers.py:237), but `Vehicle` has only `mileage_km` (vehicles/models.py:22), there is no conversion of miles | Growth: for C2C km are enough; an upper limit (for example 5 000 000) is a small fix in Н-3 | new (Н-3) |
| A5.6 Year not greater than the current one + 1 | partial | The check exists only in the create serializer (serializers.py:180-184: 1900…year+1). In `LocalListingUpdateSerializer` (serializers.py:225-280) there is no `validate_year` — PATCH accepts any year up to 32767. On the front end the maximum is hard-coded as 2026 (LocalListingForm.tsx:248; item 10-C3 is closed by 4.2) | Launch: a small fix, but it gives incorrect data in the catalogue | 4.2 (add `validate_year` to update; item 10-C3 is already there) |

## Section B. Submitting an ad

| Item | Status | What is missing (file:line) | Priority | Where |
|---|---|---|---|---|
| B1.1 Step-by-step form (wizard) | missing | One long page: `LocalListingForm.tsx` (429 lines), all blocks at once; there are no steps and no progress indicator. Task 4.2 does not rebuild the form (mobile grid — 6.1) | Growth: one form works, a wizard raises conversion on mobile | new (after 6.1) |
| B1.2 Autosave of a draft and return to it | partial | The `draft` status exists in the model (models.py:104), but `create()` always sets `pending` (serializers.py:207); there is neither a server nor a local (localStorage) draft; if the tab is closed, the data is lost | Growth | new (together with B1.1) |
| B2.1 Autofill by VIN | partial, already in 3.2 | Works: NHTSA vPIC without a key: `VinPrefillView` (local_listings/views.py:205-227), the button in the form (LocalListingForm.tsx:118-133), on error manual input remains. The regex and the throttle (05-S8) are missing — in task 3.2; demo/real modes — 3.2 | Launch (part of 3.2: protection against brute force) | 3.2 |
| B2.2 Autofill by licence plate (Opendatabot) | missing | The adapter `RealOpendatabotProvider` exists (integrations/providers.py:175-243), modes are in 3.2, but in the C2C form there is no licence plate field and no call | Growth: a paid external key; without it the benchmark leaves manual input | new (Н-3, after 3.2) |
| B3.1 Basic fields: make, model, year, mileage, body, engine, gearbox, city, price, currency, negotiation | present | models.py:122-141; negotiation — `price_type` (fixed/negotiable, models.py:99-102,137). There are no generations (see A1.2) | — | — |
| B3.2 Drive, colour | missing | No fields (see A2.2) | Launch: basic buyer filters | new Н-3 |
| B3.3 "Cleared customs yes/no" and "after an accident" | missing | No fields `customs_cleared`, `accident`; indirectly there is `condition=damaged` (models.py:89-92), but it is not the same. For the Ukrainian market "cleared customs" is a key sign (especially for the import from the USA, cf. section K) | Launch: the absence of "cleared customs" on a UA site looks unfinished and creates the risk of mistrust and disputes | new Н-3 |
| B3.4 Exchange, taxi, number of owners, "imported from" (USA/Europe) | missing | None of the fields in `LocalListing` (models.py:122-150) | Growth: clarifying features, the buyer may ask in correspondence | new (Н-3, second stage) |
| B3.5 VIN in the ad + hiding part of it from the public (setting) | missing | `LocalListing` has no `vin` field: the VIN is used only for autofill and is not stored (LocalListingForm.tsx:94, views.py:205-227). There is no hiding setting | Growth: linked to B7.3 and anti-fraud (section C) | new (Н-3, second stage) |
| B3.6 Licence plate and partial hiding | missing | No field | Growth | new (Н-3, second stage) |
| B4.1 Min/max number of photos (setting) | partial | The maximum exists: `LOCAL_LISTING_MAX_PHOTOS`, default 15 (core/settings.py:322, views.py:279-286); there is no minimum — an ad without photos goes to moderation. The front end keeps 15 and 8 MB hard-coded; issuing the limits from the back end is done by 4.2 (`/local/config/`), but the minimum is not included | Launch: an ad without photos looks unfinished and loses trust; setting `LOCAL_LISTING_MIN_PHOTOS` (default 1) in .env | 4.2 (extend `/local/config/` with the field `min_photos`) + check on sending to moderation — new Н-4 |
| B4.2 Sorting (drag-n-drop), cover, rotation | partial | The cover exists: `handleSetPrimary` (PhotoUploadBlock.tsx:51-54,118-122), API primary. The order is fixed `['-is_primary','created_at']` (models.py:211), there is no `position` field; no dragging; no rotation on client/server (1.10 only applies `exif_transpose`) | Growth | new (after Н-4) |
| B4.3 Compression, WebP, several preview sizes | missing | All photos are stored in the original size (models.py:203, `upload_to='local_listings/'`), the limit only by volume (views.py:294). Task 1.10 re-saves in the same format without resizing, thumbnails or WebP (1.10, lines 29-31). In catalogue lists the original is served | Launch (resizing to the maximum side and a thumbnail for lists): 8 MB photos in the catalogue on a mobile network look unfinished and load nginx. WebP — Growth | new Н-4 (built on top of `core/uploads.py` from 1.10) |
| B4.4 Removing EXIF and checking the real file type | already in task 1.10 | Now critical: the type is taken from the client's `content_type`, EXIF/GPS is not removed, the original name is kept (05-S1, 05-S2; views.py:251,292,301-310) | Launch: stored XSS and leak of the seller's address | 1.10 |
| B4.5 Watermark (setting) | missing | No | Growth: an enable-able setting; the owner will provide the watermark image later | new (after Н-4) |
| B4.6 Check for duplicate photos by perceptual hash | missing | No hash fields, no check | Growth: anti-fraud after the first users (section C) | new (in C, E2) |
| B5.1 Limit of description length | missing | `description = TextField(blank=True)` without limits (models.py:142); there is no maximum in the create/update serializers and in the form — a multi-megabyte text can be sent | Launch: security (load, junk in the catalogue and in the Telegram channel, the 4096-character message limit); value in .env `LOCAL_LISTING_DESCRIPTION_MAX` | new Н-5 |
| B5.2 Filter for phones, links, email in the text | partial | There is `detect_contacts` (local_listings/antispam.py:18-54): phone, link, messenger; modes soft/hard/off (core/settings.py:312), works both on creation and on editing (serializers.py:212-220, 270-278). Gaps: e-mail has no separate rule (it is caught by accident by the `.com` pattern); `tg` without a word boundary, false positives (05-Q20); by default the mode is `soft` — only a flag, not a block; the patterns are in the code, not configurable | Launch: by default `hard`, or an explicit decision of the owner in LAUNCH_CHECKLIST, otherwise contacts in the text bypass the paid display of the phone; e-mail and word boundaries — a small fix | new Н-5 (mode — item of LAUNCH_CHECKLIST in 7.7) |
| B5.3 Filter for profanity and stop words (list in the admin) | missing | There is no stop-word model and no check | Growth: until there is a flow of ads, manual moderation is enough | new (after Н-5) |
| B6.1 Preview before publication | missing | There is no "Check" («Перевірити») form; sending creates the ad at once (LocalListingForm.tsx, handleSubmit) | Growth | new (together with B1.1) |
| B6.2 Clear validation errors in Ukrainian | partial | The display of errors under the fields and the general block — task 4.2 (10-Q4), translation of DRF messages and `LANGUAGE_CODE = 'uk'` — 6.4. Now `LANGUAGE_CODE = 'ru-ru'` (core/settings.py:137), standard DRF texts are in Russian, the limit error comes as a list, not as a dictionary (serializers.py:200-204) | Launch | 4.2 (10-Q4) and 6.4 (01-C14) |
| B7.1 Limit of free active ads for a private seller | present | `LOCAL_LISTING_MAX_ACTIVE` (core/settings.py:320) counts active+pending (serializers.py:192-204); the setting via .env matches Q9; moving the check to `validate()` — 4.2. Note: there is no separate limit of "paid" ads and no difference by `seller_type` — the decision on dealers is in section J | — | — (in 4.2 the move to `validate()`) |
| B7.2 Daily submission limit | missing | No throttle is set on creating an ad (in views.py the throttle is only on `contact`, lines 367-368); the limit for the common `user` 300/hour (core/settings.py:215) is too large. The moderation queue can be flooded | Launch: protection of the moderation queue and anti-spam; the rate in .env (`THROTTLE_LISTING_CREATE_RATE`) | new Н-5 |
| B7.3 One VIN — one active ad | missing | The VIN is not stored in the ad (see B3.5), there is no uniqueness | Growth: impossible without the VIN field; enabled together with B3.5 | new (Н-3, second stage) |

## Package totals

Total items (with sub-items): 44.

| Status | Count |
|---|---|
| present | 4 |
| partial | 12 (of them 3 with partial coverage by tasks 3.2, 4.2, 6.4) |
| missing | 24 |
| already in task X.Y | 4 (A4.3 → 4.4, A4.4 → 3.4, A5.2 → 3.2, B4.4 → 1.10) |

| Priority | Count |
|---|---|
| Launch | 19 (of them 4 are fully in existing tasks; 3 more need additions to existing tasks: A5.1, A5.6 → 4.2; B4.1 → 4.2) |
| Growth | 21 |
| Not needed | 0 |
| no priority (item present) | 4 |

## New tasks that are missing (working names)

- **Н-1. Catalogue of makes and models** (A1.1, A1.3): models `VehicleMake`/`VehicleModel` with synonyms, admin, import from an open source, migration of existing `make/model` rows, choice in the form, filter by id. Blocks E5, E9. Sessions: 2 (large).
- **Н-2. Full list of settlements by KATOTTG and city search** (A3.1, A3.2): field `katottg` in `Region`/`City`, an idempotent import command from an open dataset (check the licence), parameter `q` in the cities API, autocomplete in the form and in the filter. Sessions: 1-2.
- **Н-3. Extension of the ad fields** (A2.2, A2.3, A5.5, B2.2, B3.2-B3.6, B7.3): "Launch" stage — drive, colour, "cleared customs", "after an accident", upper mileage bound; "Growth" stage — power, taxi, owners, exchange, "imported from", VIN and licence plate with a hiding setting, VIN uniqueness. Migration, serializers, form, filters, `labels.ts`. Sessions: 1 (launch) + 1 (growth).
- **Н-4. Photo processing beyond 1.10** (B4.1, B4.3, then B4.2, B4.5): resizing to the maximum side, thumbnails for lists, minimum photos (`LOCAL_LISTING_MIN_PHOTOS`), then WebP, order and rotation, watermark. Uses `core/uploads.py` from 1.10. Sessions: 1.
- **Н-5. Text and submission limits** (B5.1, B5.2, B5.3, B7.2): maximum description, a separate e-mail rule and word boundaries in `antispam.py`, a throttle on creation with a setting in .env, then a list of stop words in the admin. Sessions: 1.

Additions to existing tasks: 4.2 — `validate_contact_phone` also for POST, `validate_year` in update, `min_photos` in `/local/config/`; 3.2 — VIN check sum (optional); LAUNCH_CHECKLIST/7.7 — the value of `ANTISPAM_MODE`.

## Check against ANSWERS.md and BRIEF.md

- No item of the package requires hard-coding prices, rates or keys. The new limits (min. photos, description length, daily submission limit) — in .env; stop words and catalogues — in the admin.
- Q9 (term, free renewal, active limit — a setting): B7.1 matches; replacing the limit with "free active ads for a private seller" is already done by the setting `LOCAL_LISTING_MAX_ACTIVE`.
- Q8, Q13: the items of the package do not touch them.
- No contradictions with ANSWERS.md were found.
