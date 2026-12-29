# Standard: what a mature auto marketplace must have (level of AUTO.RIA / OLX Auto)

> A reference for comparison. This is not a requirement to do everything at once: for each item, the comparison
> sets a priority — "before launch" (Launch), "after launch" (Growth) or "not needed" (with a reason).
> The item number (for example, B7) is used in reports and tasks.
> The principle of the brief applies everywhere: prices, rates, limits, texts and keys — in the admin or .env.

---

## A. Reference data

- A1. Directory of makes → models → generations → modifications (with production years). Import from an open
  source + editing in the admin. Synonyms and normalization ("VW" = "Volkswagen").
- A2. Directories: body type, fuel, gearbox, drive, colour, condition, engine volume, power.
  Shared by C2C, the import catalog and the bot.
- A3. Regions and cities of Ukraine (by KATOTTG), autocomplete, each listing has a city.
- A4. Currencies: USD, UAH, EUR. The seller's currency is stored, display in the chosen currency at the NBU rate
  with the rate date. Sorting by price takes the conversion into account.
- A5. Format and validation: phone +380, VIN (17 characters, a check sum for North American ones),
  Ukrainian licence plate, mileage (km/miles for the import), year (not more than the current + 1).

## B. Submitting a listing

- B1. A step-by-step form (wizard) with draft autosave and return to it.
- B2. Autofill by VIN or licence plate (via an adapter Opendatabot/NHTSA, without a key — manual entry).
- B3. Fields: make/model/generation, year, mileage, body, engine, gearbox, drive, colour, city, price, currency,
  bargaining, exchange, customs-cleared yes/no, after an accident, was it a taxi, number of owners, imported from (USA/Europe),
  VIN (hiding part of it from the public — setting), licence plate (partial hiding).
- B4. Photos: min/max number (setting), drag-and-drop sorting, choice of cover, rotation,
  compression and WebP on the server, several preview sizes, EXIF removal, watermark (setting),
  duplicate check by perceptual hash, check of the real file type.
- B5. Description: character limit, filter of phone numbers/links/emails in the text (contacts — only through the fields),
  filter of profanity and stop words (list in the admin).
- B6. Preview before publication. Clear validation errors in Ukrainian.
- B7. Limits: free active listings for a private seller, a submission limit per day, one VIN — one
  active listing.

## C. Moderation and anti-fraud

- C1. Moderation queue with filters, priority for paid ones, a waiting-time counter.
- C2. Automatic checks before the moderator: stop words, duplicate VIN, duplicate photo, price far below the market for the model,
  new account + expensive car, contacts in the text. The result — hint flags for the moderator.
- C3. Rejection with a reason from templates (edited in the admin) + a notification to the author with the reason.
- C4. Repeated moderation when essential fields change (price ±X%, photos, VIN, make/model).
- C5. User reports with reasons. An auto-hide threshold (setting), review by a moderator.
- C6. Blocking a user: full, temporary and "shadow ban". Reason, term, log.
- C7. Audit log of all actions of moderators and admins (who, what, when, before/after).
- C8. Fraud warnings: a banner "do not make a prepayment", highlighting of suspicious
  phrases in correspondence (card, "delivery via a service", external links).

## D. Trust and seller profile

- D1. Seller type: private person / dealer / car showroom. A badge on the listing.
- D2. Verification: phone (SMS or call via an adapter, without a key — off), email,
  dealer — by EDRPOU/INN via Opendatabot (adapter) + manual confirmation.
- D3. Public seller profile: registration date, number of active listings, "on the site since…",
  showroom page with a logo, address, working hours.
- D4. «Перевірений VIN» (Verified VIN) — a badge if the VIN is checked against the registry (adapter).
- D5. Price history on the listing (price reductions are visible to the buyer).
- D6. Reviews of the seller — "Growth" item, if not needed for launch.

## E. Search and catalog

- E1. Filters: all fields from B3, ranges (price, year, mileage, volume), multi-select of makes and models,
  city + radius or region, "only with photos", "only verified VIN", seller type, customs-cleared.
- E2. Sorting: date, price ↑↓, year, mileage. Paid boosts are taken into account by clear rules.
- E3. Result counter, instant update, filters in the URL (can be shared as a link).
- E4. SEO pages: `/used/<make>/<model>/<city>/` with unique title/description/H1,
  canonical, pagination without duplicates, empty pages — `noindex`.
- E5. Full-text search (PostgreSQL FTS) with morphology and typos (trigram).
- E6. Empty result — hints ("widen the filter", similar listings).
- E7. Saved search + notifications about new listings (email/Telegram, frequency chosen by the user).
- E8. Recently viewed, similar listings on the card.
- E9. Performance: indexes for all filters, cursor pagination or with a limit, cache of counters.

## F. Listing card

- F1. Gallery: swipe on mobile, zoom, full-screen mode, lazy loading.
- F2. Characteristics in a table, city, date of publication and update, number of views.
- F3. Phone — on click, for guests through an anti-bot check, a limit of views per day,
  a log of views (for the seller's statistics and protection against scraping). Buttons "Call", Telegram, Viber.
- F4. Write to the seller (internal correspondence), to favourites, share, report.
- F5. schema.org markup (Vehicle/Offer), OpenGraph and Twitter Card with an auto-generated preview image
  (photo + make + price): links look good in Telegram, Instagram, TikTok, Viber.
- F6. A sold/archived listing: the page stays (SEO), with a mark and similar options,
  contacts hidden.
- F7. Block "Import a similar car from the USA" — a link to the calculator with the model filled in
  (link between C2C and the import).

## G. Listing life cycle

- G1. Statuses: draft → on moderation → active → expiring → archive / sold / rejected / blocked.
- G2. Lifetime, renewal, reminders (see ANSWERS Q9).
- G3. "Sold" with a survey, where it was sold (statistics for the owner of the platform).
- G4. Editing, removal, restore from the archive, deletion.
- G5. Statistics for the seller: views, phone reveals, additions to favourites, messages — by day.

## H. Personal cabinet

- H1. My listings (by status) with statistics and quick actions.
- H2. Favourites (with a price-drop notification), saved searches, recently viewed.
- H3. Messages: list of dialogues, unread, link to a listing, photo attachments, blocking the interlocutor.
- H4. Notifications: a notification centre + settings by channel (site/email/Telegram) and type, unsubscribe
  with one link from the email.
- H5. Profile and security: change of password, email, phone, active sessions with logout everywhere,
  Telegram link, data export, account deletion.
- H6. Payments: history, statuses, receipts for download.
- H7. My calculations and import leads with statuses.

## I. Monetisation (code is ready, prices — in the admin)

- I1. Promotion services: raising, TOP for N days, colour highlighting, a VIP block on the home page.
  Tariffs, terms, validity (valid_from/valid_to) — in the admin.
- I2. Packages and subscription for dealers: a limit of listings, a discount on promotion (item "Growth" — if not needed for launch).
- I3. Payment via LiqPay: the amount only from the server, an idempotent callback, signature check,
  sandbox mode, refund, retry of payment, receipt email.
- I4. **Fiscalization.** Check with the accountant whether a FOP/TOV PRRO and a fiscal receipt are needed when paying
  by card over the internet. If needed — an adapter to a PRRO service (Checkbox and similar) with a switch.
  The question for the owner — in LAUNCH_CHECKLIST.
- I5. Promo codes and free promotion for the first users (an acquisition tool, in the admin).

## J. Dealers and B2B

- J1. Application for dealer status → check → the dealer role.
- J2. A showroom page, all its listings.
- J3. Mass upload of listings: a CSV/XML feed by link with a schedule, an import error report
  (item "Growth", if not needed for launch).
- J4. A B2B board of import lots for verified dealers.

## K. Import and broker

- K1. Calculator: a step-by-step breakdown (auction, auction fees, delivery within the USA, port, sea,
  customs clearance by articles, delivery within Ukraine, broker services), date of the rate and tariffs,
  the mark «орієнтовно» (approximate).
- K2. Saving a calculation, a permanent link to the calculation, sending it to yourself by email/Telegram, PDF version
  (item "Growth", if not needed for launch).
- K3. A lead (ANSWERS Q4) with the attached calculation and the source (UTM).
- K4. Broker cabinet — a mini CRM: list of leads, statuses (new → in progress → contract → car bought →
  in transit → customs clearance → issued / refused), comments, assignment of a responsible person, reminders,
  a timestamp of the first response, search for duplicates by phone.
- K5. Notification to the broker: Telegram instantly + a backup email. If Telegram is unavailable — a retry
  from the queue; the lead is not lost.
- K6. The client sees the status of their lead and the container tracking in the cabinet (and by link without login — setting).
- K7. Trust pages for the import: «Як працює пригон» (How the import works), stages and terms, FAQ, real broker cases
  (photos and figures are added by the owner in the admin).

## L. Notifications and communications

- L1. Templates of emails and Telegram messages in the admin, in Ukrainian, with variables.
- L2. Sending queue with retries, delivery log, protection against duplicates.
- L3. Transactional emails: email confirmation, password reset, moderation (approved/rejected),
  expiry, new message, new by a saved search, price drop in favourites,
  payment, lead status.
- L4. Linking Telegram to an account (a deep link with a one-time code), bot commands, unlinking.
- L5. Setting of quiet hours and digest frequency (item "Growth", if not needed for launch).

## M. Platform protection

- M1. Rate limit on all sensitive endpoints (login, registration, phone, messages, leads, search).
- M2. Protection against scraping: phones only on click, limits, no contacts in the HTML and API lists.
- M3. Anti-spam in correspondence: limits on new dialogues for new accounts, a link filter.
- M4. Logs with IP are kept for a limited period (setting), without passwords, tokens and full phone numbers.
- M5. Secrets: scanning in pre-commit and CI.

## N. Legal (Ukraine)

- N1. The default interface is in **Ukrainian** (state language law). Other languages —
  only as an addition.
- N2. Details of FOP/TOV, contacts and address in the footer and in the offer (the e-commerce law).
- N3. Offer, rules of posting, privacy policy, cookies, refunds — texts in the admin,
  with a version and date. On change — repeated consent, if the substance changes.
- N4. Consents are recorded: document version, date, method. The possibility to withdraw consent to cookies
  and marketing in the interface.
- N5. Age 18+ at registration.
- N6. Prohibited content in the rules (cars without documents, wanted, pledged — where possible
  a check via an adapter Opendatabot/MVS (Ministry of Internal Affairs)).

## O. SEO, marketing and analytics

- O1. Dynamic sitemap (listings, SEO pages, articles), robots, canonical, hreflang for
  several languages, 301 for changed URLs.
- O2. Saving UTM and the source at registration, lead, listing submission — to understand
  which TikTok/Instagram video brings leads.
- O3. Meta and TikTok pixels, GA4 or Plausible — through adapters, enabled only after consent
  to cookies, IDs in .env.
- O4. Landing pages for ads (import of specific models) with a quick calculator and a lead form.
- O5. Blog/articles (item "Growth") — managed in the admin.
- O6. Core Web Vitals: LCP < 2.5 s on mobile, optimisation of images, fonts, cache.

## P. Admin and management

- P1. Owner's dashboard: new users, listings, leads, conversion calculation → lead,
  revenue, moderation queue — by day.
- P2. Management of directories, tariffs, templates, page texts, banners, FAQ — without code.
- P3. Roles and rights: admin, moderator, broker, dealer, user — the principle of minimum rights.
- P4. Data export (CSV) for leads and payments.
- P5. Status of integrations: which adapters are enabled, the last successful call, errors.

## Q. Reliability and operation

- Q1. Backups of the DB **and media files**, tested restore (script + instructions).
- Q2. Error monitoring (adapter), uptime check of /healthz, an alert to the owner in Telegram.
- Q3. Background tasks with retries and a dead queue. Periodic tasks: NBU rate, expiry
  of listings, reminders, cleaning of old logs.
- Q4. Feature flags in the admin for all optional modules.
- Q5. Migrations without downtime, deployment rollback with one command.

## R. UX and mobile version

- R1. Mobile-first: the main traffic will come from TikTok and Instagram on phones.
- R2. Burger menu, a bottom bar of quick actions on the card (call / write).
- R3. Loading states, empty states, errors (distinguish "no data" from "server error"),
  a 404/500 page with navigation.
- R4. Accessibility: contrast, focus, field labels, alt for photos.
- R5. A single design system: colours, spacing, buttons, forms.
- R6. Support contacts and a feedback form on every page (footer).
