# AUTOforYOU analogue services: what exists, why, what to take (2026-12-15)

Supplements `docs/audit/2026-11-brainstorm/02-market.md` (11 Ukrainian players), does not repeat it.
Method: last30days (Reddit, podcasts), YouTube via yt-dlp (12 transcripts, top comments), web search, competitors' pages.
Limitations: Reddit is almost empty on the topic; X, TikTok, Instagram, Telegram are not connected; cabinets behind login were not opened. Competitors' data about themselves is not independently verified.

## New on the market

| Finding | Why it matters | Source |
|---|---|---|
| CarSpy / DSL Auto: calculator by VIN, lot or Copart/IAAI/Encar link | Removes manual input | https://www.carspy.io/calculator |
| CarSpy: table of real customer payments and medians by model | Trust in the numbers, plus SEO content | https://www.carspy.io/calculator |
| CarSpy: table "engine × year" and calculation date in HTML | The answer is visible to search engines and AI agents without input | https://www.carspy.io/calculator |
| CarSpy: lot score 0-100 / A+...F, AI repair estimate | Repair is the least transparent cost item | https://www.carspy.io/tools/car-check |
| Carfast: bids without broker commission, 10% deposit (advertorial) | Pressures the intermediary's commission | https://nikvesti.com/news/business/317238-copart-iaai-bez-poserednika-yak-kupiti-avto-iz-ssha-bez-brokerskoi-komisii |
| AUTO.RIA: 450 check parameters, AI selection, financing (plans for 2026) | Sells checks and trust, not ads | https://thepage.ua/ua/news/autoria-zapuskaye-novi-servisi-u-2026-sho-zminitsya |
| Auto Gvozd: mileage check by VIN against the Norwegian registry | Mass pain point: rolled-back mileage, hidden VIN | https://www.youtube.com/watch?v=u3pwl-FFfiQ |

## Rule changes

1. From 2027-01-01: selling a car owned for less than 183 days is taxed at 23% (18% PIT + 5% military levy). https://minfin.com.ua/ua/2026/11/28/186632003/
2. Bill 15450 (new Customs Code): auction fees explicitly included in the customs value; proposed date 2028-07-01, not yet adopted. https://minfin.com.ua/ua/2026/12/08/187411738/
3. Electronic certification of cars with photo recording (resolution 389). One source only - a broker's blog; the text of the resolution was not checked. https://www.youtube.com/watch?v=6yYRrEX2Hg4

## Auction fee in the customs base

Our `CustomsCalcRule.customs_value_includes_auction_fees` defaults to `False` (waiting for the broker, 2.19).
CarSpy already counts the base as price + fee + delivery: $10 000 + $1 140 + $1 600 = $12 740, duty $1 274.
With a $1 140 fee, the flag changes the total by about $365: duty 114 + VAT 20% of (1 140 + 114) = 251.
Sources disagree: factum-auto and censor.net include the fee, calcify.cc refers to art. 58 and does not include it. The broker decides.

## What to take (in order)

1. Warning about 183 days in the ad form and on the card of a freshly imported car + FAQ. New, S. Text to be checked by a lawyer.
2. Close question 2.19 with the broker; show CarSpy and the bill as an argument. Not code.
3. Table "engine × year" with the rate date on `/calculator` and `/prigon/[slug]`. Addition to 12.2 / 9.54, S-M.
4. "Plan vs fact": 9.25 + 9.52. CarSpy shows the fact, but without the original calculation.
5. "Repair" article in the calculator: manual range, no AI. New, S-M.
6. VIN and mileage history on the C2C card: visible badge «VIN відкрито», link to an external check. Addition to 4.11 / 9.1 / 9.3.
7. Four payments and the timeline by stages (2-6 months according to the importer): timeline on `/how-it-works`.
8. Korea (Encar) as a direction: only the owner's decision, together with 11.1.

## What not to take

- Parsing lots before 11.1 (ToS and photo rights).
- AI repair estimate from photos: needs lot photos and responsibility for the error.
- AI selection and loans like AUTO.RIA: there is neither the data volume nor the partners.
- "Cars from $8000" without the total: this is what buyers complain about.
