
# AUTOforYOU: audit, expenses and business plan

·

## Summary

Your model is viable, but its priorities are upside down: the money in the first year will come from the import ($250 per deal), not from promoting listings. The code is ~80% ready for launch; minimum costs are ~$9/month before FOP registration and ~$51/month after it (of which $42 is ESV).

- **What will not work as planned:** selling promotion on an empty board. While the catalog has fewer than ~300–500 listings with traffic, promotion will bring in single UAH. It is not the main income of the first year, but a function "for the future".
- **What will work:** a turnkey calculator + SEO pages for models + a lead form. One deal in 4–5 months already pays back the project.
- **Niche:** not "the Ukrainian car market", but a catalog of "Americans" (cars from the USA, already here and on order) in one or two regions, where each card compares "buy ready" and "import".
- **Main risk:** one partner and payment only upon the fact of purchase. A written contract is needed with a journal of leads, payment in parts and the right to work with other importers.
- **What is missing in the code for launch:** the import lead form, phone confirmation, password reset, HTTPS, backups and analytics. Plus an open hole in the general LiqPay checkout. This is ~2–3 weeks of work.
- **Finances (realistic scenario):** a plus each month from the 7th month, ~$600/month by the 24th. Pessimistic — minus ~$550 over 2 years; this is your "price of the experiment".

## 1. Application audit

Technically the project is more mature than needed for a start: the C2C catalog, moderation, paid promotion via LiqPay and the Telegram bot really work and are covered by tests (433 backend + 33 E2E). What is missing is not functions but the "launch wrapper": phone and email confirmation, password recovery, the import lead form, HTTPS and analytics. The audit was made on a clone of the main branch of 05.10.2026.

### What works and what is a stub

| Module | Status | What is in the code |
|---|---|---|
| local_listings (C2C) | Works | Moderation with re-moderation, a limit of active listings, lifetime, photos, phone hiding, anti-spam (regexps for phones/links/messengers, soft/hard mode) |
| Promotion | Works | 4 tariffs in the DB: renewal 30 days — 49 UAH, raise — 29 UAH, TOP 7 days — 99 UAH, TOP 30 days — 299 UAH. The price is taken from the server, applied via LiqPay webhook. There is no "colour highlighting" type |
| payments (LiqPay) | Partly | The webhook and promotion — OK. The general checkout for listing_unlock/listing_vip accepts the amount from the client — an open hole (AUDIT #24) |
| deals, messaging, favorites, saved_searches, reports | Works | Deals and reviews, internal messages, alerts on saved searches, reports |
| telegram_bot | Works | aiogram 3, account linking, autoposting to the channel. There is no login via Telegram — only linking |
| pricing (calculator) | Works, but approximate | Excise/duty/VAT under laws No. 8487/8488 from the DB; logistics and auction fees — reference (is_estimate: true). No delivery within Ukraine |
| VIN report | Stub | get_vin_provider() always returns StubVinProvider — a fictitious Toyota Camry 2019. Only the free NHTSA decoder is real |
| Auction history (BidFax/Carfax) | Stub | StubAuctionHistoryProvider |
| Opendatabot | Ready for a key | A real client, without a key — demo. The URLs of the endpoints are not checked against the documentation |
| Import of Copart/IAAI lots | Partly | Manual entry + Apify (paid). Photo rights are not clarified |
| shipments, b2b, dealers | Works | Needed only when you run the logistics and dealers yourself — you do not have this |
| cars/ | Junk | The legacy calculator diverges from the real one by 25% and is publicly available |
| Legal pages | Skeleton | /terms, /rules, /refund, /privacy, /cookies exist, the details are not filled in |
| Analytics | None | There is a cookie-consent module, but no analytics system is connected |

### What is missing for launching "listings + promotion + import lead requests"

- **Phone verification.** The phone field exists, there is no check. For C2C this is the main anti-spam — without it resellers and scammers will flood the catalog.
- **Email confirmation and password reset.** is_email_verified exists, there is no process; password recovery does not exist at all.
- **Import lead form.** There is no lead model. It is the only source of real money in your model, and it is not in the code.
- **HTTPS.** In nginx.conf the SSL block is commented out. Without it the LiqPay webhook will not work.
- **Backups.** The instruction in DEPLOY_NOTES describes SQLite and dumpdata — for Postgres in Docker you need pg_dump by cron with the upload outside the server.
- **Analytics and monitoring.** There is neither a counter nor Sentry — you will learn nothing about the funnel or about errors.
- **Legal.** FOP details, the offer for paid services (without it LiqPay will not connect), consent to pass data to the import partner.
- **SEO pages.** sitemap.ts and robots.ts exist, but there are no landing pages "make/model/city" — and those are the main free traffic.

### Minimal work before the MVP, by priority

1. **Import lead form** (model ImportLead: name, phone, budget, make/model, terms, source/UTM, status, lead_id), a button on the calculator and in each listing, a notification to you in Telegram. ~2–3 days.
2. **Login/confirmation via the Telegram bot** (the bot gets the number via the "Share contact" button — free). ~2 days, the bot already exists.
3. **Close the general LiqPay checkout** — disable listing_unlock/listing_vip until a server price list appears. ~0.5 day.
4. **HTTPS + domain + backups** **pg_dump** **to R2** . ~1 day.
5. **Password reset and email confirmation** (standard Django mechanisms + a free SMTP provider). ~1 day.
6. **Hide the VIN stub from the interface** , leave only the NHTSA decoder. A fictitious report in production is a reputational and legal risk. ~0.5 day.
7. **Analytics** (Cloudflare Web Analytics or GA4 via the already prepared consent) + **Sentry** . ~0.5 day.
8. **FOP details and the offer** in the legal pages. ~0.5 day after the FOP registration.
9. **Tariff "colour highlighting"** and the package "TOP + raises". ~1 day.
10. **SEO landing pages** "Buy [make] [model] in [city]" and "Import [model] from the USA — turnkey price". ~3–5 days.

Total ~2–3 weeks of work for one developer.

### Import modules: what to keep, freeze, delete

| Module | Decision | Why |
|---|---|---|
| Calculator /calculator | Keep, make it the main lead magnet | People search "customs calculator" and "import car from USA price"; the calculation result = the perfect moment for a lead |
| Lot catalog /listings | Freeze (or without photos) | Apify costs money, photo rights of Copart/IAAI are not clarified, the relevance of lots is hours. One person will not be able to support it |
| VIN reports | Replace with a partner link | Own integration is an expense; a partner programme of the VIN service is income |
| b2b, dealers | Freeze | There are no dealers and no wholesale lots |
| shipments | Freeze | Logistics is handled by the partner, not you |
| cars/ | Delete | Wrong calculations in public access |

Freeze = remove from navigation and sitemap, make the routes return 404, keep the code.

## 2. Monthly expenses

Infrastructure at the start costs about $8–10 (≈400 UAH) per month, and the largest fixed expense is not the servers but the ESV of the FOP: 1 902,34 UAH (~$42) per month, even without income. Therefore the FOP should be opened at the moment the first payment appears (promotion or a payment to the partner), not on the first day. The exchange rate in the calculations — 45 UAH/$ (PrivatBank at the beginning of October 2026 ~44,8), €1 ≈ $1,15.

### Table of items

| Item | Service / option | $/month | UAH/month | At start | Free alternative |
|---|---|---|---|---|---|
| VPS for Docker (8 containers) | Hetzner CX23: 2 vCPU, 4 GB, 40 GB — €5,49 + €0,50 for IPv4 after the price rise of 15.06.2026 (costgoat, wz-it) | ~7 | ~310 | Yes | No full-fledged one. Oracle Cloud Always Free (ARM) — free, but unstable availability. Note: in September 2026 the CX line was at times reported as unavailable to order — backup option CAX11 (ARM, €5,99) |
| VPS at the growth stage | CX33: 4 vCPU, 8 GB — the price after June is not checked, estimate €9–10 | 10–12 | 450–540 | No | — |
| DB backups | pg_dump by cron → Cloudflare R2 | 0 | 0 | Yes | This is itself the free option. Paid: Hetzner snapshots +20% of the VPS price (~$1,5) |
| Listing photos | Cloudflare R2: 10 GB free, then $0,015/GB, outgoing traffic free (Cloudflare docs) | 0 up to ~3,000 listings | 0 | Yes | Local VPS disk (40 GB is enough for ~8–10 thousand listings, but without a backup) |
| CDN | Cloudflare Free in front of the site and R2 | 0 | 0 | Yes | — |
| Domain | .com.ua — about 200–400 UAH/year (not checked, depends on the registrar) | ~0,7 | ~30 | Yes | .com/.net at Cloudflare Registrar at cost (~$10/year) |
| SSL | Let’s Encrypt (certbot) or Cloudflare | 0 | 0 | Yes | — |
| Phone confirmation | Login via the Telegram bot ("Share contact") + SMS only as a backup | 0–6 | 0–270 | Yes | See the calculation below |
| Transactional emails | Brevo Free (~300 emails/day) or Resend Free (~3,000/month) — limits from memory, to be checked | 0 | 0 | Yes | Gmail SMTP — up to ~500/day, but poor deliverability |
| Payments | LiqPay: 1,3–1,5% per payment (sources differ: PrivatBank — 1.3%, webscraft — 1.5%) | % of turnover | % | Only when promotion is sold | monobank acquiring ~1,3% |
| VIN / registries | NHTSA vPIC (already connected) | 0 | 0 | Yes | — |
| Opendatabot API | The API price is not found in open access | ? | ? | No — postpone | A link to the free check on the Opendatabot/MVS website |
| Apify (Copart/IAAI lots) | Paid actors, depends on the volume | 5–50+ | 225–2 250+ | No — freeze | Manual adding of a lot by link |
| CarVertical | Partner programme, joining is free (carVertical) | 0 | 0 | Yes, as income | — |
| Error monitoring | Sentry Developer (free, ~5 thousand errors/month — from memory) | 0 | 0 | Yes | Logs + a Telegram alert from Django |
| Uptime | UptimeRobot Free | 0 | 0 | Yes | — |
| Analytics | Cloudflare Web Analytics or GA4 + Search Console | 0 | 0 | Yes | — |
| ESV of the FOP | Minimum 22% of the MZP 8 647 UAH (taxer.ua) | ~42 | 1 902 | From the moment the FOP is registered | No |
| Single tax + military levy | 3rd group: 5% + 1% of income (bip.net.ua) | 6% of income | 6% of income | From the moment of registration | — |
| PRRO for card payments | Free PRRO of the State Tax Service or paid cash registers — to clarify with the accountant whether it is needed in your scheme | 0–5 | 0–225 | With LiqPay | PRRO of the State Tax Service |

Why the 3rd group: income from an importer that is a legal entity (TOV) and from individuals; the activities 63.12 "web portals" and 73.11 «Рекламні агентства» (advertising agencies) are allowed in it. The 2nd group limits the circle of payers — clarify with the accountant before registration.

### Phone confirmation: cost at 100 / 1,000 / 5,000 registrations

Assumption: 1.2 sends per registration (retries), SMS 1.26–1.8 UAH (TurboSMS — from 1.26 UAH), Telegram Gateway $0.01 per delivered code (Telegram), flash-call 1.45–1.6 UAH (AlphaSMS).

| Method | 100 reg. | 1,000 reg. | 5,000 reg. | Comment |
|---|---|---|---|---|
| SMS (1.5 UAH) | 180 UAH / $4 | 1 800 UAH / $40 | 9 000 UAH / $200 | Works with everyone; an alpha name is needed (registration up to ~10 days) |
| Flash-call (reset) | ~185 UAH / $4 | ~1 850 UAH / $41 | ~9 300 UAH / $206 | Not cheaper than SMS in Ukraine |
| Telegram Gateway | 54 UAH / $1.2 | 540 UAH / $12 | 2 700 UAH / $60 | Only for numbers with Telegram; the code comes from "Verification Codes" |
| Login via the bot (share contact) | 0 | 0 | 0 | The bot already exists; Telegram itself confirms the number |
| Viber transactional | — | — | — | Minimum monthly payments of providers make it unprofitable at the start |
| **Recommendation: bot + SMS backup for 15%** | **~27 UAH / $0.6** | **~270 UAH / $6** | **~1 350 UAH / $30** | Telegram is installed by the vast majority of drivers in Ukraine |

### Three scenarios

| Item, $/month | Minimum at start | Growth (~1,000 listings) | Scale (~10,000) |
|---|---|---|---|
| Server | 7 (CX23) | 11 (CX33) | 30–45 (CX43 or 2 servers: app + DB) |
| Backups | 0 | 2 | 5 |
| Photo storage R2 | 0 | 0 | 2–5 |
| Domain, SSL, CDN | 1 | 1 | 1 (Cloudflare Pro $20 — optional) |
| Phone verification | 0 | 6 | 30 |
| Email | 0 | 0 | 15–25 |
| Monitoring, analytics | 0 | 0 | 0–26 (Sentry Team) |
| Paid APIs | 0 | 0 | 20–50 (Opendatabot/VIN, if they pay off) |
| Accountant | 0 (ourselves via Taxer/Vchasno) | 0–10 | 20–40 |
| **Infrastructure total** | **~9 (** **≈400 UAH)** | **~20–30 (≈900–1 350 UAH)** | **~125–230 (≈5.6–10.4 thousand UAH)** |
| ESV | 0 before the FOP / 42 after | 42 | 42 |
| **Total fixed** | **9–51 (≈400–2 300 UAH)** | **62–72 (≈2.8–3.2 thousand UAH)** | **167–272 (≈7.5–12.2 thousand UAH)** |
| Variable | 6% taxes + 1.5% LiqPay of revenue | the same | the same |

Technical caveat: 8 containers on 4 GB RAM work at the limit. Reduce GUNICORN_WORKERS to 2, build Next.js as standalone, set --concurrency=2 for Celery — otherwise at the first traffic spike the server will go into swap.

## 3. Market, competitors and niche

Competing with AUTO.RIA as a "general car market" makes no sense: it has ~7 000 new listings a day and millions of buyers (AUTO.RIA). The real entry is a narrow niche where your calculator and import provide what the platforms do not have: **"Americans" — cars from the USA, already in Ukraine and on order** .

| Player | Model | Strong side | Weak spot that can be used |
|---|---|---|---|
| AUTO.RIA | 1 free listing for 6 months (with VIN), then paid: for example 375–429 UAH for a car of ~$9.5–10 thousand; TOP — from 10 UAH/day per level (Super-promo) | Monopoly traffic, VIN check by the MVS registries | A paid listing for resellers and those who sell a second car; the price grows with the price of the car |
| OLX Auto | Since 06.01.2025 private persons get 2 free listings in "Passenger cars" for 6 months, then paid (reviews/OLX answer) | Wide audience, delivery, brand | Weak car specialisation, irritation with paid placement |
| Telegram channels and groups | Free / a paid post with the admin | Speed, trust in "our own" | No search, filters, history; many scammers |
| Importers (sites + Instagram/TikTok) | Commission $300–1,000+ for selection and import (market range, not checked against price lists) | Own marketing, cases | Each one pulls traffic to itself; there is no neutral place to compare "turnkey" |
| History aggregators (BidFax, carVertical, levelcar) | Paid reports | Data | They do not give listings and do not lead to a purchase |

### What is the real difference

As "one more car market" — no difference at all. The buyer goes where there are more cars, the seller goes where there are more buyers. The difference can only be in a combination that RIA and OLX do not have:

1. **An honest turnkey calculator** with current rates (excise/duty/VAT under laws No. 8487/8488) — the main free tool for search traffic.
2. **A catalog of "Americans" in Ukraine** — cars imported from the USA, with a mandatory VIN and a link to the auction history. The buyer of such a car is the same person who considers an import.
3. **A comparison "buy ready here" vs "import to order"** on each card: "This Camry 2019 is sold for $16,500. Importing a similar one from the USA — ~$14,200 turnkey, 2–3 months". This is the lead generation mechanism.

### Niche for entry

- **Type of car:** American models of mass import — Ford Escape/Fusion, Toyota Camry/RAV4, Hyundai Sonata/Tucson, Nissan Rogue, Tesla Model 3/Y, VW Jetta/Passat, Jeep Compass/Cherokee. A narrow list = understandable SEO.
- **Region:** one or two cities where you personally know the market (car services, platforms, communities). A regional catalog is easier to fill manually.
- **Sellers:** resellers and small platforms that sell repaired "Americans" and pay AUTO.RIA for each listing. For them a free listing with you is a real saving, not "one more board".

What not to do: do not position yourself as "AUTO.RIA, but free" for all makes and regions — an empty catalog across all of Ukraine looks dead and kills trust.

## 4. First users without a budget

Without advertising, for the first 6 months the traffic will come only from three channels: search results for the calculator and models, your own Telegram channel and manual "seeding" of the catalog. The rest is auxiliary.

| Channel | What to do specifically | Time per week | When it will give results |
|---|---|---|---|
| SEO: calculator | Separate pages "Customs clearance [model] [year] — calculator", "Import [model] from the USA — turnkey price" with a ready calculation and a lead form. 30–50 pages for a list of popular models | 4–6 h | 3–6 months |
| SEO: catalog | Landing pages "Buy [model] in [city]", "Cars from the USA in [city]", indexing via sitemap.ts, Search Console | 2 h | 4–8 months |
| Content | 2 articles a month with figures: "How much the import of a RAV4 2020 cost in September 2026 — analysis of a real deal" (data from the partner). Such texts collect links and are quoted in groups | 3 h | 2–6 months |
| Own Telegram channel | The bot already does autoposting. Add a daily selection "3 lots of the week with a turnkey calculation" — leads go to the bot | 3 h | 1–3 months |
| Automotive communities | Facebook groups and Telegram chats of owners of the models from the niche list. Not link spam, but answers with a calculation from the calculator | 2 h | 1–2 months |
| Manual seeding of the catalog | Write to sellers of "Americans" from AUTO.RIA/OLX: "Post it for free, I will fill it in myself from your link". Publish only with the owner's consent | 3–4 h | Immediately |
| Car services and body shops | Workshops that restore "Americans" and sell ready cars. Offer a free listing + a badge "Restored at [car service]" + a link to their page | 2 h | 1–3 months |
| Partner importer | Let them place with you the cars that have been delivered and not bought out by clients, and link to your calculator in their social networks | 1 h | 1–2 months |

### On scraping and cross-posting

It is not allowed to automatically copy other people's listings from AUTO.RIA/OLX: this violates their rules, creates a risk of claims over the database and personal data, and you will get duplicates with outdated prices. The safe option is **import by link at the request of the seller themselves** : the seller pastes the link to their listing, the system pulls in the fields, they confirm and publish. Reverse cross-posting (your bot publishes the seller's listing to your channel) is already implemented.

## 5. Promotion tariffs

The current prices in the code (29 / 49 / 99 / 299 UAH) are adequate in level, but selling them before the traffic appears is pointless: people pay for views, not for a position in an empty list. For the first 3 months promotion is free (via a promo code); it becomes paid when a listing in the TOP consistently gets ≥150 views in 7 days.

| Tariff | Price now in the code | Proposed price | Term | Rationale |
|---|---|---|---|---|
| Listing (private person) | 0 | 0, up to 3 active | 60 days | AUTO.RIA has 1 free for 6 months, OLX — 2. Being free is your main argument |
| Listing (reseller/platform, >3 cars) | — | 0 for the first 6 months, then 49–99 UAH | 60 days | Two to four times cheaper than AUTO.RIA (375+ UAH for a car of ~$10 thousand) |
| Raise | 29 UAH | 25 UAH | one-time | An impulse purchase, must be cheaper than a cup of coffee |
| Colour highlighting | none | 39 UAH | 7 days | The cheapest type in development, sells well on boards |
| TOP | 99 UAH | 79 UAH | 7 days | RIA's minimum TOP level is ~70 UAH for 7 days, but with an audience hundreds of times larger — we cannot be more expensive than RIA |
| TOP | 299 UAH | 199 UAH | 30 days | A discount for the term, a benchmark for platforms |
| Package "Quick sale" | none | 149 UAH | 7 days | TOP + highlighting + 3 raises. Packages usually give the main average bill |
| Renewal | 49 UAH | 0 for private persons, 29 UAH for platforms | 30 days | A paid renewal for private persons reduces the number of active listings |
| Guarantee | — | If TOP gave < 100 views — we renew for free | — | Removes the objection "you have nobody there" |

In the financial model the average bill is 90–130 UAH. A separate income item worth trying from the 6th month: **"Verified American"** — 199–299 UAH for a badge with a confirmed VIN, a link to the auction history and photos before the repair. This sells the trust that is missing on common boards.

## 6. Import funnel

Import is the only source that can pay back the project in the first year: one deal ($250) covers ~5 months of infrastructure. But $250 only for the final purchase, without fixing the attribution, is the weak point of the model: the deal cycle is 1–3 months, and it is easy to "lose" the client along the way.

### Collecting leads

1. **Entry points:** a button "Import the same one from the USA" in each card, a form after the calculation in the calculator, the bot (/prigon), SEO pages of the models.
2. **Form (5 fields maximum):** phone (via the Telegram bot — confirmed at once), make/model or class, turnkey budget, when the car is needed, city. Automatically: UTM, the source page, the calculator's calculation.
3. **Consent:** a checkbox "I agree to the transfer of my contacts to the partner [name] for car selection". Without it the data cannot be passed on.

### Qualification (before passing to the partner)

A short call or correspondence in Telegram, 5 minutes. A lead is "hot" if 3 of the 4 conditions are met:

- a turnkey budget from $8,000 (less — the import is almost never profitable);
- a purchase term up to 3 months;
- the client understands that the car is often damaged and the repair is separate or in a package;
- is ready to pay a deposit to participate in the auctions.

Do not pass cold leads to the partner immediately — put them into the bot's mailing with selections of lots. Otherwise the partner will quickly decide that your leads are "junk".

### How to record that the client is yours

- **A unique lead ID** (AFY-2026-0142) and transfer only through a common journal with a timestamp: a Google sheet with "add only" rights or a Telegram group with the partner, where the bot writes the lead. The journal is the proof in a dispute.
- **A promo code for the client:** "Tell the manager the code AFY-0142 — a $50 discount on services" (the discount is given by the partner from its own $). The client brings the attribution themselves.
- **An attribution window of 6–12 months:** if the client from the journal buys a car through the partner within this term, the reward is yours, even if they call the partner directly.
- **A monthly reconciliation:** the partner sends the statuses for each ID (not reached / thinking / deposit / bought / refused).

### What to write into the contract with the partner

A service contract FOP–FOP (or FOP–TOV), not an oral agreement. Key points:

1. Subject: "services for attracting clients" (advertising/informational — agree the wording with the accountant so that the KVED matches).
2. The reward and **the moment it arises** : it is better to split $250 into $75 when the client signs the contract / pays the deposit + $175 when the lot is bought out. This way you get money earlier and depend less on failures at the late stages.
3. Currency and rate: the amount in hryvnias at the NBU rate on the date of the act.
4. Payment term: 5–10 banking days after the event, the act monthly.
5. The attribution window (6–12 months) and what counts as "your" client — an entry in the journal with the ID and date.
6. The right to information: a monthly report on statuses, the right to request confirmation of the purchase (lot number or VIN).
7. Non-exclusivity: you have the right to work with other importers. This is the main protection against dependence.
8. The partner's responsibility to the client: you are not responsible for the quality of the import, the terms, the condition of the car — this must be explicit both in the contract and on the site.
9. Personal data: the partner is an independent controller of the data, uses it only for selecting a car for this client.
10. A penalty/recalculation for concealing a deal (for example, a double reward).

### Conversion expectations (assumptions of the financial model)

Leads from visitors — 0.4–0.7%, qualified from leads — 40–60%, a deal from qualified — 5–8% with a 2-month lag. That is ~100–200 leads per one paid deal at the start. These figures are an estimate, not market statistics: check them on the first 50 leads and recalculate the model.

## 7. Financial model for 24 months

In the realistic scenario the project turns a profit in the 7th month, the accumulated loss does not exceed ~$70 (≈3,100 UAH), and by the 24th month it gives ~$600/month of profit — **80% of it is the import, not promotion** . In the pessimistic scenario over 2 years you lose ~$550 (≈25 thousand UAH) and break even only by the 21st month. The figures are mathematical expectations: in practice deals come one at a time, and a month without a deal is normal.

### Assumptions

| Parameter | Pessimistic | Realistic | Optimistic |
|---|---|---|---|
| Visitors in the 1st month | 300 | 500 | 800 |
| Traffic growth per month | +12% | +16% | +20% |
| Traffic cap, visitors/month | 8,000 | 20,000 | 40,000 |
| Active listings in the 1st month → cap | 30 → 400 | 60 → 1,200 | 100 → 3,000 |
| Share of listings with paid promotion per month (from the 4th month) | 2% | 4% | 6% |
| Average promotion ticket | 90 UAH | 110 UAH | 130 UAH |
| Import lead from visitors | 0.4% | 0.6% | 0.7% |
| Qualified from leads | 40% | 50% | 60% |
| Deal from qualified leads (2-month lag) | 5% | 7% | 8% |
| Reward per deal | $250 | $250 | $250 |
| Infrastructure, $/month | 9 → 20 → 60 as listings grow (300 / 2,000) | the same | the same |
| ESV | $42/month from the 3rd month (FOP registration) | the same | the same |
| Taxes and acquiring | 6% of revenue + 1,5% of promotion | the same | the same |
| Rate | 45 UAH/$ | 45 UAH/$ | 45 UAH/$ |

### Checkpoints

| Month | Scenario | Visitors | Listings | Paid promotions | Leads / qualified | Deals | Revenue, $ | Expenses, $ | Cumulative total, $ |
|---|---|---|---|---|---|---|---|---|---|
| 6 | Pessimistic | 529 | 53 | 1 | 2 / 1 | 0,03 | 11 | 52 | −191 |
| 6 | Realistic | 1 050 | 121 | 5 | 6 / 3 | 0,16 | 53 | 55 | −69 |
| 6 | Optimistic | 1 991 | 229 | 14 | 14 / 8 | 0,46 | 156 | 61 | +210 |
| 12 | Pessimistic | 1 044 | 104 | 2 | 4 / 2 | 0,07 | 21 | 53 | −409 |
| 12 | Realistic | 2 559 | 279 | 11 | 15 / 8 | 0,40 | 127 | 59 | +134 |
| 12 | Optimistic | 5 944 | 618 | 37 | 42 / 25 | 1,39 | 454 | 91 | +1 557 |
| 24 | Pessimistic | 4 066 | 400 | 8 | 16 / 7 | 0,26 | 81 | 67 | −530 |
| 24 | Realistic | 15 188 | 1 200 | 48 | 91 / 46 | 2,37 | 710 | 107 | +3 551 |
| 24 | Optimistic | 40 000 | 3 000 | 180 | 280 / 168 | 12,4 | 3 612 | 327 | +19 763 |

Over 24 months: pessimistic — 2 deals and $694 of revenue, realistic — 16–17 deals and ~$5,150, optimistic — ~73 deals and ~$22,700. The optimistic scenario runs into the throughput of one importer: 12 deals a month from one source is already an argument to demand more than $250 or to connect a second partner.

### Break-even point

Condition: revenue × 0,94 (minus taxes) − acquiring ≥ fixed expenses.

| Stage | Fixed expenses, $/month | Revenue needed, $/month | Import only | Promotion only (ticket 110 UAH) |
|---|---|---|---|---|
| Start without FOP | 9 | ~10 | 0,04 deals (1 in 2 years) | impossible without FOP |
| Start with FOP | 51 | ~54 (2 450 UAH) | 0,22 deals — 1 deal in 4–5 months | ~23 promotions |
| Growth (~1,000 listings) | 62–72 | ~66–77 (3 000–3 450 UAH) | 0,3 deals — 1 in 3–4 months | ~28–32 promotions |
| Scale (~10,000) | 167–272 | ~180–290 (8–13 thousand UAH) | 0,7–1,2 deals a month | ~75–120 promotions |

Conclusion: at ~30 promotions a month, promotion alone pays back the growth stage, but to sell 30 promotions you need ~750+ active listings with real traffic. One import deal per quarter does the same much earlier.

## 8. Risks and how to reduce them

The most dangerous risks are dependence on one partner and an empty catalog; the technical risks of the project are low, the codebase is in good condition.

| Risk | Type | Probability | Consequence | How to reduce |
|---|---|---|---|---|
| The partner does not pay or "loses" your clients | Dependence | High | Zero revenue from the main channel | A written contract, a journal of leads with IDs, a promo code for the client, non-exclusivity, reward in parts (deposit + buyout) |
| The partner leaves the market / does imports badly | Dependence, reputation | Medium | The negativity carries over to your site | 2–3 partners by the 6th month, client reviews after the deal, the disclaimer "the service is provided by the partner" |
| The catalog is empty, sellers do not come | Market | High | No traffic and no sales of promotion | A narrow niche, manual seeding, free listing for platforms, do not launch "across all of Ukraine" |
| Scammers and spamming resellers | Market, reputation | High | Complaints, loss of trust | Entry only via a confirmed phone, manual moderation of the first listings, anti-spam in hard mode, a limit of active listings |
| Photos of Copart/IAAI and third-party content | Legal | Medium | Claims from rights holders | Freeze the lot catalog, show only the link to the lot and your calculation |
| Processing of personal data and passing it to the partner | Legal | Medium | Complaints, claims | Explicit consent in the form, a privacy policy naming the partner, storing only the needed fields |
| Working without a FOP with payments from the partner | Legal, tax | Medium | Fines, inability to accept LiqPay | Open a FOP of the 3rd group before the first payment |
| An incorrect calculator result | Legal, reputation | Medium | The client accuses of deception | The "estimated" flag, the rate date, monthly reconciliation with the partner, deletion of the legacy cars/ |
| The hole in the general LiqPay checkout | Technical | High, while open | Payment of an arbitrary amount | Disable listing_unlock/listing_vip until a server price list |
| Data loss | Technical | Low | Loss of listings and leads | Daily pg_dump to R2, a trial restore once a month |
| The server does not cope with peak load | Technical | Low | Outages as traffic grows | Monitoring, an upgrade to CX33 in one click, Cloudflare cache |
| Change of the rules for importing cars / rates | Market, regulatory | Medium | Falling demand for imports | The rates in the DB are already editable; keep the C2C catalog as a second source of income |
| Burnout of one person | Operational | High | The project is abandoned | Limit work to 10–12 h/week, automate notifications, freeze everything superfluous |

## 9. Plan by stages

Four stages, the transition — only by metrics, not by the calendar. If a metric is not reached by the deadline, "plan B" in the last column is triggered.

| Stage | Term | What we do | Transition metric | Deadline | If not reached |
|---|---|---|---|---|---|
| 0. MVP launch | Month 1 | Work from section 1, deployment, domain, contract with the partner, 30 SEO pages of the calculator | The site on HTTPS, the lead form works, the contract with the partner is signed, 30 listings seeded manually | 6 weeks | Cut the scope: only the calculator + lead form |
| 1. Import validation | Months 2–4 | SEO content, Telegram channel, communities, lead qualification | ≥30 leads/month, ≥10 qualified, ≥1 partner deal in progress (deposit) | Month 6 | Review the model niche or the partner; check whether the partner is "losing" leads |
| 2. Catalog niche | Months 4–9 | FOP, LiqPay, paid promotion, seeding of "Americans" through car services and platforms, a second partner | ≥300 active listings, ≥2,000 visitors/month, ≥10 paid promotions/month, ≥1 deal per quarter | Month 12 | Stop investing in C2C; focus on import lead generation as a content project |
| 3. Growth | Months 9–18 | Expansion of models and 2–3 regions, "Verified American", CarVertical partnership, tariffs for platforms | ≥1,000 listings, ≥8,000 visitors/month, revenue ≥ $300/month for 3 months in a row | Month 18 | Remain at the level of a hobby project with zero loss |
| 4. Scale | Month 18+ | Paid traffic to pages that pay back, subscription for platforms, paid Opendatabot checks | Revenue ≥ $1,000/month, ≥3 import partners, CAC pays back in 1 month | — | — |

Hard stop criterion: if by the 9th month there are fewer than 15 leads a month and not a single deal, the model "board + import" does not work on your traffic. Then switch to the format of lead generation for 2–3 importers with payment per qualified lead (CPL) and close C2C.

## 10. Actions for the next 30 days

1. **Days 1–2.**  Meet the partner-importer and sign the contract on the points of section 6: the reward in parts, the attribution window, the journal of leads, non-exclusivity. Without this do not write a line of code for leads.
2. **Days 1–3.**  Disable the general LiqPay checkout (listing_unlock/listing_vip), delete cars/, remove /listings, /b2b, /dealers, /me/shipments from navigation and sitemap, hide the VIN stub.
3. **Days 3–7.**  Make the ImportLead model + a form on the calculator and in the listing card + a notification to your Telegram + a journal with the ID AFY-….
4. **Days 5–9.**  Login and phone confirmation via the Telegram bot (share contact); postpone the SMS backup until real complaints appear.
5. **Days 8–10.**  Buy a domain, raise Hetzner CX23 (or CAX11), Cloudflare DNS + SSL, R2 for photos and pg_dump by cron, UptimeRobot, Sentry, Cloudflare Web Analytics + Search Console.
6. **Days 10–12.**  Password reset and email confirmation via a free SMTP provider; add to the legal pages the consent to pass data to the partner and the disclaimer about the import.
7. **Days 12–20.**  Make 30 SEO pages "Import [model] from the USA — turnkey price" for the list of niche models, with a real calculation and a lead form.
8. **Days 14–25.**  Manually seed 30–50 listings of "Americans" in your city: visit 5–10 car services and platforms, offer a free listing and a badge.
9. **Days 15–30.**  Launch your own Telegram channel with a daily selection "lot + turnkey calculation" and join 10 groups of owners of the niche models; answer with calculations, not links.
10. **Day 30.**  Sum up the metrics of stage 0: leads, qualified, listings, visitors. If the first payment (a deal or promotion) is expected in the coming month — register a FOP of the 3rd group and apply to LiqPay; if not — postpone the FOP and ESV by another month.
