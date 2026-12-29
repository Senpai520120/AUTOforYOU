# 02. Market and competitors: importing cars from the USA and Europe (brainstorm 2026-11)

Checked 2026-11-28. Method: web search (WebSearch, Firecrawl search), then Firecrawl scrape of the main page or catalogue of each site with the same 13-item questionnaire. The report contains only what was on the loaded page. The mark «n/a» (n/a) means that this was not found on the checked page. This does not prove that the function is absent from the site: internal pages and the cabinets behind login were not opened.

What is already known in the repo (not repeated):
- `docs/BUSINESS_PLAN.md` §3: AUTO.RIA, OLX, Telegram channels, importers (as a class), BidFax/carVertical as history aggregators; the idea «buy here or import».
- `docs/SPEC_IMPORT_CATALOG_2026-11.md`: catalogue of US/EU lots, lot life cycle, channel, site+bot subscriptions, redesign (tasks 11.1–11.15). Parsers are blocked until 11.1.
- `docs/design/research/`: design resources only (Refero, shadcn, tweakcn, Mobbin, icons). There are no competitors there.

## 1. Whom I checked

| # | Site | Type | What is visible on the first screen |
|---|---|---|---|
| 1 | [stat.vin/uk](https://stat.vin/uk) | Copart/IAAI broker with its own bids | «Купівля та доставка авто з аукціонів Copart та IAAI», **2 CTA** («Створити акаунт», «Як це працює»), live lots below them |
| 2 | [plc.ua/ua](https://plc.ua/ua/) (PLC Group) | Large importer, offices in Kyiv, Dnipro and Odesa | «Купити авто з США, Європи, Кореї, ОАЕ, України», 2 CTA with a callback and a selection form |
| 3 | [carfast.express/ua](https://carfast.express/ua) | Importer with a catalogue of lots | «АВТО З США З ОНЛАЙН АУКЦІОНІВ», search («Знайти») and a button «Передзвоніть» |
| 4 | [ktrans.com.ua](https://ktrans.com.ua/) | Importer, has cars in stock | «Авто з США під ключ», **2 CTA** («Отримати розрахунок», «Обрати авто»); the meta says «42 авто в наявності в Києві» |
| 5 | [lubeavto.com.ua/ru/car-auctions](https://lubeavto.com.ua/ru/car-auctions) | B2B SaaS for car dealers | «Платформа для автодилеров… в одном кабинете», CTA «Попробовать бесплатно» (2 times) |
| 6 | [bidfax.info](https://bidfax.info/) | Free archive of sold lots | Search by VIN or lot, feed of lots with photos and sale price |
| 7 | [autoastat.com/uk](https://autoastat.com/uk/) | Paid archive and price analytics | CTA «Спробувати autoAstat безкоштовно» (14-day trial); 30+ million lots since 2017 |
| 8 | [usautorobot.com](https://usautorobot.com/) | Telegram bot for lot monitoring | The bot sends Copart/IAAI lots by filters and conditions |
| 9 | [bossautoukraine.com.ua](https://bossautoukraine.com.ua/) | Importer (USA, Canada, Korea, Europe) | Catalogue of cars in stock and auction lots with filters |
| 10 | [euauto.pro](https://euauto.pro/) | Import from Europe | «Пригон и растаможка авто», CTA «Вступить в Viber-сообщество» and a request |
| 11 | [auto-gvozd.com](https://auto-gvozd.com/) | Import from Europe and the USA | Firecrawl parsed the page badly, only Telegram and WhatsApp are visible. The data is incomplete |
| 12 | autohelpbot.com | — | **DNS does not resolve**, there is no site. Under a similar name there is [autohelperbot.com](https://autohelperbot.com/) and the bot [@autohelperbot_com_bot](https://t.me/autohelperbot_com_bot) («скрытые данные» of Copart/IAAI lots by VIN). I saw only the search snippet, I did not open the page |
| F1 | [autobidmaster.com](https://www.autobidmaster.com/en/) | Foreign Copart broker | «Buy Clean and Salvage Cars…», 500 000+ lots, many CTAs (Create account, View Inventory, Bid now, Get Quote, Get VIN Report) |
| F2 | [abetter.bid](https://abetter.bid/) | Foreign broker | «Online Car Auctions. Best Deals Near You», 4 CTA (Live Auctions, How It Works, Advanced Search, Register for Free) |
| F3 | [bid.cars/en](https://bid.cars/en/) | Foreign aggregator with delivery to the EU | The page is rendered by JS, Firecrawl got only the catalogue filters (status, type, make, model, year, auction type, sale date). The rest is n/a |

Official Ukrainian landing pages of the auctions, useful as a guide: [Copart for Ukraine](https://www.copart.com/content/us/en/landing-page/ukraine-ua), [IAA for Ukraine](https://www.iaai.com/uk-ua/marketing/auction-vehicles-in-ukraine).

## 2. Competitors × functions

Legend: + present, ± partly, − not on the checked page (n/a).

| Function | stat.vin | PLC | CarFast | KTRANS | LubeAuto | BidFax | autoAstat | USAutoRobot | BossAuto | EuroAutoPro | AutoBidMaster |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Live Copart/IAAI lots with photos | + | + (200 211) | + (5 785) | ± (cars in stock) | + (+Manheim, BCA, Impact) | archive | archive | in the bot | + | − | + (500k+) |
| Catalogue filters | make/model/year | 18+ filters (damage, document type, date) | quick tags + 12 fields | ± | + | make/model/year/price | + | «many parameters» | 8 fields | − | make, damage, state |
| Turnkey calculator / customs | ± (only a heading on the main page) | + delivery and customs | + delivery by lot or VIN | + | + delivery and customs | − | − | delivery in the notification | − | − (only a menu item) | ± (Get Quote) |
| Calculation on the lot card | n/a | two prices on the card | range of bids | n/a | «compare prices between auctions» | − | − | − | − | − | − |
| VIN check / price history | + (final bid prices) | + (checkcar.vin) | + (Carfax, AutoCheck, window sticker) | + (VIN or lot) | + (Carfax, sales history) | + free | + (30 million lots) | − | + | − | + (ClearVin from $14.99) |
| Delivery tracking | + in the cabinet (status of car and documents) | n/a | + (tracking section) | − | + (container on the map, ATD/ATA, photos) | − | − | − | − | − | n/a |
| Personal cabinet | + (deposit, own cars) | n/a | ± (login) | − | + (sub-accounts of dealers) | − | + | bot | − | − | + |
| Reviews / cases / videos | − | ± reviews | + reviews | ± Google reviews | − | − | − | − | + reviews | + orders with prices, videos | + Trustpilot, Google |
| Contract / guarantees | − | + contract, service paid on receipt | + contract, cargo insurance | ± payment in stages | − | − | − | − | − | + contract | − |
| Messengers | − | Telegram, Viber, YouTube | Telegram, WhatsApp, channel @Carfast2 | Viber, Telegram, WhatsApp | − | − | − | Telegram | − | Viber, Telegram, WhatsApp | AI chat |
| Subscriptions / alerts | − | − | + «Зберегти пошук» (save search) | − | + (auctions, car status) | − | − | + (new lot, BuyNow, auction date, a day before the auction) | − | − | − |
| Comparison | − | − | comparison articles | − | prices by auctions | − | − | − | − | − | − |
| SEO by makes and models | + (makes per week) | + (~50 models, blog) | + (makes, models, body, electric, reviews) | − | − | + makes | − | − | − | + countries | + states and cities |
| Service prices open | ± (no participation fee, deposit described) | ± examples of sums in the calculator | ± insurance 1% / 2.5% | + insurance 0.6% / 0.9%, deposit $500, advance 10–20% | − | free | 14-day trial | − | − | − | − (tariffs without numbers) |
| Other source countries | — | Korea, UAE, China, Europe | — | Manheim, Impact | Canada, Korea, Europe | — | Impact | — | Canada, Korea, Europe | Germany, France, Poland, Lithuania, Georgia | — |

Additional services that some players have: credit, certification, franchise and wholesale (PLC); «we show the lot before the bid» and «payment in stages» (KTRANS, meta); cargo insurance with a $200 deductible (CarFast); Window Sticker and Build Sheet (CarFast).

## 3. Top 10 functions of the market (by frequency among 11 UA players and importance for the buyer)

1. **Catalogue of live Copart/IAAI lots with photos and filters**: 6 out of 11, PLC has more than 200 thousand lots. For strong players this is the main entrance to the site.
2. **Check by VIN or lot number** (auction history, Carfax, photos before repair): 8 out of 11.
3. **Calculator of delivery and customs clearance**: 5 out of 11. Most often it calculates by lot number or VIN, with the choice of auction and site.
4. **SEO pages by makes, models and body types**: 6 out of 11, at PLC and CarFast these are hundreds of URLs.
5. **Messengers in the header** (Telegram, Viber, WhatsApp): 6 out of 11. Viber communities are more common than bots.
6. **Reviews** (own or from Google), some players have cases with prices and videos: 6 out of 11.
7. **Filters by damage and documents** (damage type, «runs and drives», Clean Title, Buy It Now). This is the language of the auction buyer (PLC, CarFast).
8. **Delivery tracking** (stat.vin, CarFast, LubeAuto): 3 out of 11, but the leaders always have it.
9. **Contract and payment in stages** («service paid on receipt», «payment in stages», deposit): 4 out of 11.
10. **Alerts for a saved search** (CarFast, LubeAuto, USAutoRobot): 3 out of 11. A whole separate product is built on this (USAutoRobot).

## 4. What we do not have (gaps)

| Gap | Who has it | Our status |
|---|---|---|
| Live catalogue of Copart/IAAI lots | stat.vin, PLC, CarFast, BossAuto | Frozen (3.3, `LOTS_ENABLED`), waiting for 11.1–11.5 |
| Filters by damage, document type, «runs», Buy It Now | PLC, CarFast | Not in SPEC of module E: the filter list there is «price/make/year/fuel/source» |
| Check of VIN or lot and archive of sale prices | BidFax, autoAstat, stat.vin, CarFast | 3.2 (MVS register) FROZEN (3.2b). There is no archive of auction prices |
| Calculator by lot number or VIN, not by manual input | CarFast | No |
| Reviews, «before/after» cases, videos | CarFast, EuroAutoPro, PLC | No model for reviews and cases |
| Open service prices | KTRANS (most of all) | Commission rates only in the local BRAINSTORM (10.11) |
| Korea, UAE, Canada, Manheim, BCA | PLC, BossAuto, LubeAuto | SPEC has only US (Copart/IAAI) and EU candidates |
| Credit and cargo insurance as services | PLC (credit), CarFast and KTRANS (insurance) | No |
| Viber | PLC, KTRANS, EuroAutoPro | Only Telegram |

## 5. Where we are already stronger than the market

- **Comparison «buy a ready car in Ukraine or import»**: none of the 11 has a link between its own C2C catalogue (`local_listings`) and the calculation of importing an equivalent. PLC and KTRANS sell only their own cars in stock.
- **Honest calculator with dated rates**: a snapshot of the rates in `Calculation`, the flag `is_estimate`, tariffs in the admin with `valid_from`/`valid_to`. Competitors' calculators work as a «black box» without the date of the rates and without an explanation of the formula.
- **SEO landings of a model with a ready calculation** (`landings`): PLC and CarFast model pages lead to a list of lots, not to «how much it costs turnkey».
- **Cabinet with tracking and a bot in one system**: tracking exists only at stat.vin, CarFast and LubeAuto (B2B), and no importer has a Telegram bot with subscriptions built into the site (USAutoRobot is a separate product).
- **Site+bot subscriptions (module E)**: after implementation they will close what now exists only at CarFast (save search) and USAutoRobot (bot).
- **Deals and messaging** (`deals`, `messaging`): competitors have only a callback instead.
- **AEO, JSON-LD without personal data** (stage 12): the checked sites show no signs of `llms.txt` (I did not check this specially).

## 6. Five differentiator ideas

1. **«Fair price» on the card.** Show three figures side by side: the auction bid, the turnkey total from our calculator and the median price of the same model in `local_listings` (or AUTO.RIA, if the owner allows). Everything with a date and the mark «орієнтовно» (approximate). Nobody has the third figure. The data already exists: `pricing` + `local_listings` + `landings`.
2. **Alert with a ready calculation.** The notification in the bot about a new lot immediately contains the line «turnkey ≈ $X (rates on <date>)» and the button «Хочу этот». USAutoRobot sends only the lot price and delivery. This is an extension of module E and 11.10, without new sources.
3. **Open price list and payment in stages as a timeline.** A page «How much our services cost» with stages (deposit → buyout → delivery → customs) and what is returned if the lot is not won. The decision on the figures belongs to the owner. On the market only KTRANS has it open, and even it only partly.
4. **Cases «plan versus fact».** For each completed deal (`deals` + `shipments` + `Calculation`) publish, with the client's consent, the calculation before the bid, the actual total, the timing by tracking stages and photos. This gives trust and content for SEO. Competitors publish reviews, but without comparison with the initial calculation.
5. **Calculator by link or lot number.** The user pastes a Copart/IAAI link or a VIN, and the calculator fills in the year, engine, site and auction. It works without parsing the catalogue: only the data of one lot on the user's request. Legality is decided together with 11.1. CarFast does something similar for delivery, but nobody does the full turnkey total this way.

Separately for discussion with the owner: the filters «damage type», «document type» and «runs» in module E and SPEC (section 4 above), and Viber as a second channel.

## Sources (opened 2026-11-28)

- https://stat.vin/uk , https://stat.vin/uk/how-it-works/before-purchase
- https://plc.ua/ua/ , https://plc.ua/ua/auctions/
- https://carfast.express/ua , https://carfast.express/ua/auction
- https://ktrans.com.ua/
- https://lubeavto.com.ua/ru/car-auctions
- https://bidfax.info/
- https://autoastat.com/uk/
- https://usautorobot.com/
- https://bossautoukraine.com.ua/
- https://euauto.pro/
- https://auto-gvozd.com/ (parsed badly)
- https://autohelperbot.com/ (only the search snippet); autohelpbot.com: DNS failed
- https://www.autobidmaster.com/en/ , https://abetter.bid/ , https://bid.cars/en/ (JS, little data)
- https://www.copart.com/content/us/en/landing-page/ukraine-ua , https://www.iaai.com/uk-ua/marketing/auction-vehicles-in-ukraine
</content>
