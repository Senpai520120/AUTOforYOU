# Spec: import catalog from the USA and Europe, parsers, subscriptions, redesign (2026-11-21)

Status: draft spec based on the owner's words of 2026-11-21. Tasks — stage 11 in `ROADMAP.md`. There are no figures, rates or legal conclusions here: everything that requires them is moved to "Risks and owner's decisions" and "Open questions".

## 1. Goals

1. A catalog of import lots from the USA and Europe: a daily inflow of new lots from several platforms.
2. Relevance: a lot removed from the platform is hidden on our side; for those who added it to favourites — a mark «вже не актуально» (no longer relevant) / «авто продано» (car sold).
3. Distribution: lots are published to the Telegram channel via the bot with the caption "where from and from which site".
4. Subscriptions on the site and in the bot: notifications about new lots by price and other parameters.
5. A separate flow of "best" listings for the board (by ratings or from verified dealers at foreign auctions).
6. The Ukrainian catalog (the domestic market) also goes into the bot.
7. Site redesign: the current look is recognised as unattractive.

## 2. User scenarios

- A buyer opens the lot catalog, filters, sees the source and the date of relevance, leaves a lead for the import (the existing lead flow).
- A buyer adds a lot to favourites; the lot is removed from the platform; on the card in favourites and in the listing itself they see «Вже не актуально» / «Авто продано».
- A subscriber on the site or in the bot sets filters (price from–to, make/model, year, fuel, source/region) and gets a notification about a new matching lot; they unsubscribe with one link.
- A subscriber of the Telegram channel sees a new lot with a photo, data and the source caption.
- A buyer of the domestic market receives new Ukrainian listings in the bot according to their filters.
- The owner/moderator sees the status of each collection run, source errors, and can disable a source.

## 3. Modules

### A. Sources and parsers

What it does: gets lot data from external sources and brings it to a single format.
- US: Copart, IAAI.
- EU (candidates for selection only, **to be clarified with the owner**; nothing is claimed about the existence or terms of their API): BCA, Autorola, Openlane/ADESA Europe, mobile.de.
- The source interface (adapter): `fetch_new(limit)`, `check_alive(external_id)`, a single lot DTO. The way of obtaining data (feed, partner API, participating broker, manual import, HTML) is behind the adapter; the choice of the way is the owner's and lawyer's decision (the "Risks" section).
- Data: the source fields in the lot model (see C): `source`, `external_id`, `source_url`, `fetched_at`.
- Reused: task 3.3 "Lot source: import, demo, duplicates, validation" (FROZEN, `LOTS_ENABLED`), 3.1 (clients of external APIs). To unfreeze: 3.3 as a whole (with closing finding B13 about the public `seller` pk).
- Lot photos: task 2.11 "modes off/partner/auction" (FROZEN, currently mode `off`). Without a decision on photo rights — the card without third-party photos or with partner photos.

### B. Scheduler

What it does: once a day, for each enabled source, collects 5–10 new lots (the number is a source setting, not hardcoded) and, in a separate task, checks the relevance of those already saved.
- Implementation: Celery beat + `core.tasks.ResilientTask` (retries, accounting of failed tasks `task_ledger.FailedTask` via 8.9). One source — one task; a failure of a source does not stop the others.
- The scheduler interface is separated from the collection logic (functions-"operators" not tied to Celery), so that it can later be moved to Airflow without rewriting the adapters.
- Data: a log of runs (source, time, found/created/errors), metrics via `metrics.record_metric` (without personal data).
- Reused: the project's Celery beat, 8.9, 8.7.

### C. Lot life cycle

States: `active` → `removed` (removed from the platform) / `sold` (sold); a manual `hidden` by the moderator — to clarify whether it is needed.
- Hiding: `removed`/`sold` disappear from the public catalog and the sitemap; the page by direct link stays with a mark (so that links from favourites and the channel do not get 404) — to clarify with the owner and for SEO.
- The mark: in the favourites list, on the card and on the listing page — «Вже не актуально» / «Авто продано». Distinguish `removed` and `sold` only if the source reports it.
- Data: the lot model — `vehicles.Vehicle` (canonical) + `listings.Listing` (a marketplace listing); add a life-cycle status, `last_seen_at`, `unavailable_since`, the source. Duplicates — by `(source, external_id)` and VIN.
- Reused: `favorites`, `notifications`. Optional — a notification to the owner of favourites about the removal of a lot (with consent, with unsubscribe 4.9).
- Link: 4.4 "Search, filters, favourites" (WAVE-2) — favourites currently show other people's hidden listings (10.26); close them together.

### D. Publication to the Telegram channel

What it does: the bot receives the materials and lot data and publishes them to the channel with the caption «Джерело: <площадка>» (Source: <platform>) and a link to the card on our site.
- Reused: 5.2 "Publication of lots to the channel: only approved, without B2B leak, message_id" (WAVE-2) — extend to import lots; `message_id` is stored so that on `removed`/`sold` the message can be edited or marked. 5.3 — publication of C2C (a sample for the queue and the template). 5.1/5.5 — the bot and linking.
- Limits: Telegram limits on the frequency of publications (a queue with pauses; the values — from the Telegram documentation at implementation time, not from this spec); publication only after passing the checks (fields filled in, no B2B data, photo rights).
- Data: the field "published to the channel" (message_id, time), a caption template with attribution.

### E. Subscriptions (site + bot)

What it does: a user saves their requirements; when a new lot appears, the engine matches it against all active subscriptions and sends a notification.
- Filters: price (from–to, currency), make/model, year, fuel type, source/region (US/EU/platform), if needed mileage/body — list to clarify.
- Engine: the event "lot became active" (a signal/task after saving) → selection of subscriptions by indexed fields (first a coarse selection in the DB, then an exact check in code) → queuing of sends. Not a loop over all subscribers in memory for each lot.
- Frequency/anti-spam: a limit of notifications per user per day, mode "immediately" or "digest" (values — the owner), deduplication "this lot has already been sent to this subscription".
- Unsubscribe: with one link from each message (4.9), pause/deletion of the subscription in the cabinet and by the bot command.
- Reused: `saved_searches` (task 10.22 — the mailing by saved searches, already fixed: a failure of one record does not break the mailing, selection by moderation date); extend the `filters` model for import lots, do not create a parallel system. `notifications`, `telegram_bot` (account linking 5.5).
- Personal data: see "Risks".

### F. A separate parser of "best" listings for the board

What it does: a separate program/task that selects for the listing board (`local_listings`/showcase) the listings with the largest number of positive ratings or from verified dealers who put lots on foreign auctions.
- Open questions (do not invent): what a "positive rating" is (like, rating, review — and on which platform they exist); what a "verified dealer" is (our `is_verified_dealer` from `approve_application` or a status on an external platform); the selection threshold; the source of this data.
- The difference from A: A fills the import catalog; F fills the board with a separate quality criterion. They use the common adapter interface and the common life cycle.
- Reused: the `dealer` role (`users`), 8.6 "Trust in the seller".

### G. The Ukrainian catalog in the bot

What it does: `local_listings` listings (that passed moderation) go into the bot: publication to the channel and/or mailing by subscriptions (E).
- Reused: 5.3 "Publication of C2C listings to the channel" (WAVE-2), `local_listings`, `saved_searches` (10.22). Depends on 4.3a and 4.4 and on the opening of C2C (10.26).
- Only approved listings; the phone — only a confirmed number (10.23), without disclosure in the channel (to clarify).

### H. Redesign

What it does: a new visual language and key pages (home page, lot catalog, card, calculator, lead form).
- Results of the research of resources — see `docs/design/research/` (the orchestrator will add the conclusion). A placeholder section: conclusions, references and the chosen direction are added here by a link.
- Work: design system and tokens → key pages → Storybook and visual tests. For the frontend the skill `modern-web-guidance` is mandatory. Do not break accessibility (10.28) and SEO landing pages (stage 10, 10.9–10.10).
- Link: stage 6 "Design and UX" of the ROADMAP (check at the opening of the task what of it is already done).

## 4. Risks and owner's decisions

1. **Terms of use and rights.** The terms of Copart, IAAI and most platforms prohibit automatic collection; lot photos — third-party rights (see 2.11, modes off/partner/auction). Options: official/partner feeds and paid auction data aggregators; access through a participating broker; manual import (a manager enters lots); HTML parsing — only after the decision of the owner and the lawyer. There is no legal conclusion here: **a check by a lawyer is needed**.
2. **Airflow vs Celery beat.** For 5–10 lots a day from ~5–10 sources, Celery beat is enough; Airflow is a separate service (memory, server). Recommendation: start with Celery beat with an interface that allows a later move to Airflow. Decision — the owner.
3. **Technical aspects of sources.** Anti-bot protection, unstable markup (the adapter breaks, monitoring of "the source returns 0 lots" is needed), request limits, storage of photos (S3, volume and cost), load on the channel (Telegram limits).
4. **Personal data.** Subscriptions store the user's preferences and the link to an account/chat; consent to notifications is needed, unsubscribe with one link (4.9), deletion of subscriptions when the account is deleted. The wording of the consent — with a lawyer.
5. **Accuracy of data.** The price and condition of a lot on the platform change; on the card show the date of the last check and the mark «орієнтовно» (approximate), and the final import amount — through the calculator with the flag `is_estimate`.

## 5. Open questions for the owner

1. How do we get the data of Copart and IAAI: a partner/paid feed, a participating broker, manual import or HTML parsing (after the lawyer)?
2. Which European sources do we take? Candidates to choose from: BCA, Autorola, Openlane/ADESA Europe, mobile.de, others. Do we have access/accounts?
3. Rights to lot photos: the mode of 2.11 (`off`/`partner`/`auction`) for the import? Store copies in S3 or link to the source?
4. The lot is removed/sold: keep the page with a mark or return 404/410? Distinguish "removed" and "sold"?
5. Notify the owners of favourites about the removal of a lot (push/Telegram) or only the mark on the card?
6. What do "positive ratings" mean for the board (likes, rating, reviews) and where are they taken from? What is the threshold?
7. Who is a "verified dealer": our `is_verified_dealer` or a status on an external platform?
8. Subscription limits: how many filters per user, how many notifications per day, is a digest mode needed?
9. Which subscription filters are mandatory at the start (price, make/model, year, fuel, source/region — what else)?
10. The phone and contacts of the seller of Ukrainian listings in the bot/channel: show them or only a link to the site?
11. One channel or separate ones (US, EU, Ukraine)? The language of the captions?
12. Airflow or Celery beat (recommendation — Celery beat with a possible move later)?
13. Show the lots of the import catalog publicly before the decision on rights (flag `LOTS_ENABLED`)?
14. Redesign: who approves the direction after the research in `docs/design/research/`, is a designer needed or do we work on a ready system?
