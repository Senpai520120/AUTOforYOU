# AUTOforYOU project timeline

How it started, what options there were, what was chosen and why. Compiled 2026-12-27 from the logs (`PROGRESS.md`,
`docs/PROGRESS_ARCHIVE.md`), decisions (`docs/ANSWERS.md`, `ROADMAP.md`), reviews (`docs/audit/`) and the list of pull requests.

- The reason is given only where it was recorded. If the sources do not contain it, it says so: «причина не записана» (reason not recorded).
- The terms with the partner and the prices are not repeated here: they are in `docs/BUSINESS_PLAN.md`.
- This is history. How the site is built now — `README.md` and `CLAUDE.md`; what is left to do — `ROADMAP.md`.

## In brief

| When | What happened |
|---|---|
| June 2026 | First version: calculator, catalog, cabinet, bot, payment in test mode |
| July | Section for private ads, messaging, deals, launch of the whole site in Docker |
| September | First audit, fixing security holes, tests started running automatically |
| October | Brief, business plan, roadmap. Decided to open in two waves. Security, leads, integrations |
| November | Code of the first wave is ready, a trial server in AWS, a large review, new design |
| December | Ads, deals, publishing to the channel, service pros, dealers, broker workplace, customs clearance based on official data |

---

## 1. June: first version

**June 17.** Start. In one day the basis was made in Django (users, cars, tariffs, calculator, ads) and the first
site in Next.js: catalog, calculator, cabinet, dealer board.

Rules that were laid down right away and still apply:

| Decision | Why |
|---|---|
| The calculator is a separate function that does not access the database itself | It is easy to test: identical data always gives an identical result |
| Money only in `Decimal` | Ordinary fractional numbers lose cents when rounded |
| Rates are stored in the admin with validity dates | Prices and taxes change, and a programmer is not needed for that |
| Each calculation stores a snapshot of the rates and the exchange rate | An old calculation will not change when the tariffs change |
| The result is always marked "approximate" | The broker confirms the exact amount |

**June 18–24.** Build-up in turns ("prompts" 2–14):

- real customs rates, the NBU exchange rate and VIN decoding through NHTSA: both sources are free and need no key;
- fee grids of Copart and IAAI, dealer checks, the Opendatabot registry, LiqPay payment in test mode;
- lot import: a working manual method, while the paid Apify was left as a placeholder;
- PostgreSQL, file storage in S3, request rate limiting, cache, background tasks, Telegram bot;
- search engine optimization, legal template pages, first end-to-end tests.

## 2. July: private ads and Docker

**July 1–3.** The section «Авто в Україні» (Cars in Ukraine) was added: ads, moderation, messaging, favorites, saved searches,
promotion, reports, deals and reviews.

| Question | What was chosen | Why |
|---|---|---|
| Extend the import catalog or make a separate section | A separate application `local_listings` | Do not affect the working import catalog |
| Where to show the seller's phone | Only by a separate request with a rate limit | So that numbers cannot be collected by a program |
| Block a suspicious ad immediately | No, mark it and hand it to a moderator | The decision remains with a person |
| Who can leave a review | Only a participant of a real deal, once | Protection against review inflation |
| Promotion prices | In the database, not in the code | They change without a site release |

**July 3–23.** The whole site was assembled in Docker, the database was moved to PostgreSQL. Errors 502 and 404 were fixed; a full review found
two critical errors.

## 3. September: audit and first serious fixes

**September 3.** An audit was carried out (`AUDIT.md`). The main things it showed:

- anyone could register as an administrator by specifying a role in the request;
- a foreign site could make requests to ours on behalf of a logged-in user;
- hidden ads could be read without logging in;
- the tests were not run at all in the automatic check, and some tests could not fail;
- the catalog reached the search engine empty.

**September 8–10.** All of this was fixed (PRs 12–35). At the same time the rule was established: code gets into `main` through a pull request.

The old calculator `cars/` differed from the real one by 25%. Options: delete it, fix it or leave it alone. **They decided to leave it alone**;
later it was closed by a flag and is not visible to visitors.

## 4. October: brief, business plan and launch order

### 4.1. How we chose what to do first

The brief, a standard of a good marketplace and a comparison with it, 17 questions to the owner and the business plan were drafted.

**Main decision: open in two waves.** All directions stay, but not at the same time.

| Wave | What it includes | State of the code |
|---|---|---|
| 1. Import | Calculator, lead, broker cabinet, SEO pages of models, trust, legal minimum | Closed 2026-11-03 |
| 2. Ads | Self-service posting, search, moderation, deals, channel | Ready, enabled by flags |
| Frozen | Lot catalog, dealer board, container tracking, VIN reports | Code kept, closed by flags |

Reason for the order: a lead for import is the only source of income according to the business plan, so leads were brought up earlier than the rest.
For the case of lack of time, a "plan B" with a minimal set was described. It was not needed.

### 4.2. Owner's decisions on questions

| Question | What was considered | Decision |
|---|---|---|
| Protection against bots | Several free services | Cloudflare Turnstile and a hidden trap field. Without a key only the trap works, the site does not crash |
| Account deletion | Erase everything or anonymize | Anonymize: correspondence stays with the counterpart, deals are kept without the name, 14 days to cancel |
| Who can leave a lead | Only a logged-in user or anyone | Anyone, with a phone and consent |
| Photos of auction lots | Show with a source caption or not | By default do not show: a neat placeholder. The mode is changed by a setting when there are rights |
| Ad lifetime | 30 days → 60 days | 60 days, extension is free |
| Who moderates | Only the admin or a separate role | A separate moderator role with no access to payments and leads |
| Broker's tariff grid | Open or close | Guests see only the result of the calculation |
| Payments at launch | Enable or not | Disabled until the accountant's answer and confirmation of prices |
| Seller's phone for a guest | Only after login or after CAPTCHA | After CAPTCHA with a daily limit. In the first wave — only for logged-in users |
| First ads | A general form or manual entry | "Seeding": an employee enters them through the admin with the sellers' consent |
| What the partner sees in the common group | The whole lead or a part | Only the number, model, budget, city and time. Name and phone — personally to the broker |
| Lead number | — | Format `AFY-2026-0001`, which is also the promo code for the client |
| Site language | — | Ukrainian, under the law on the state language |
| Visit counters | Plausible, GA4, own | Own counters without personal data; GA4 only after consent; Plausible is not needed |

### 4.3. What was done

- **Stage 0.** Tests stopped depending on the internet and on personal keys; a separate stand for browser checks appeared.
- **Security.** Login through protected cookies instead of storing the key in the browser, email confirmation, protection against password guessing,
  password reset, roles, a log of consents, export and deletion of personal data.
- **Import.** Leads, a notification to the broker with a backup channel, the broker's cabinet, the model pages «Пригон [модель] з США» (import [model] from USA).
- **External services.** Each has a real mode, a test mode and an honest "not configured" state.
- **October 25** a security audit was carried out: 78 findings, 4 critical. **It was decided** to close the urgent ones before launch (tasks
  1.15–1.18, 2.17, 5.5); this was done by November 3.
- **October 28** single sign-on Keycloak (SSO) was added. The account is not created automatically, linking only with a confirmed
  email: otherwise a stranger could get access through a pre-created account.

## 5. November: first wave ready, server, review, new design

**November 3.** The code of the first wave was closed. The Entire tool was removed from the project by the owner's decision.

**November 6–9.** Ad posting: form, photos, cities, phone confirmation through Telegram, limits, seller trust.
Phone confirmation: SMS or Telegram. **Telegram was chosen**, SMS was left as a disabled placeholder for the future.

**November 11. Large review:** 74 findings were consolidated into 30 tasks (stage 10). The most important: the calculator's total in dollars was understated,
because it did not include customs payments. **Owner's decision of November 19:** show the full amount; the old value remains
in the calculation snapshot. The broker also sees the full amount.

**November 16–17. Server.**

| Option | Decision |
|---|---|
| Hetzner CX23 | Chosen for the production site according to the business plan |
| AWS EC2 on free credits | Raised temporarily to test the deployment, database copies, rollback and load |

The check passed; during it several deployment errors were found and fixed. On November 17 the server was deleted. Now the site works only
on the owner's computer.

**November 20.** The timing of reminders to the broker (2 and 24 hours), the window for repeated leads (60 minutes), and deletion of photos of sold
and rejected ads after 30 days were confirmed. The excise tax on hybrids was corrected according to the Tax Code.

**November 21. Design.** A common design system on shadcn/ui components was introduced. The owner **chose the palette «Графіт і лайм»** (graphite and lime). The dark theme was
prepared but not enabled: first all pages had to be switched to the common colors.

**November 21–22. Catalog of US and European lots** (stage 11). Options were proposed: an official feed, access through a broker, manual entry,
reading auction pages. **It was decided not to start automatic collection** until the owner and the lawyer answer about the auction rules and
the rights to photos. The question is open (11.1).

**November 26–28.** Mutation testing started: the code is deliberately broken, and the tests must notice it. An analysis of the main page
showed that the site does not tell about its capabilities; stage 13 appeared. Its rule — first counters, then changes.

**Repository visibility** was changed several times: opened November 6 → closed November 10 → opened again November 26 → **closed
December 25** by the owner's decision, because the documents contain terms with the broker.

## 6. December: the whole site

### 6.1. Until December 19

- Ad lifecycle, search and filters, reports, deals without races, LiqPay payment, unsubscribing from emails with one link.
- Publishing to the Telegram channel. The post follows the ad: it changes the price, gets the mark «ПРОДАНО» (SOLD), disappears when the ad is removed.
- A block of NHTSA recall campaigns on the car page.
- **December 15** previous reviews were checked against the code, new competing services were studied.

### 6.2. December 21: brainstorms and rejecting the superfluous

Six independent checks gave a long list of advice. It was re-checked against the code, and some of it was **rejected**:

| Proposed | Why rejected |
|---|---|
| A loading screen for the catalog | Harmful: the page would reach the search engine hidden |
| Filter by the saved price in dollars | The rate in it is old. First a daily recalculation was made |
| Describe all test pages with classes | A few of the most frequent are enough |
| New libraries for requests and data validation | The lists are short, there is no problem |
| Complex optimizations for large traffic | Premature: first visitors and measurements |

Conclusion of the brainstorms: the launch is held up not by code rework, but by external conditions — the server, the domain, keys and the broker's rates.

**December 22.** The owner decided that the agent works on its own and does not wait for approval of each step. Ask about money, keys,
legal texts and irreversible actions.

### 6.3. December 22–25: capabilities

| Topic | Decision |
|---|---|
| Service pros and services | A catalog of pros with moderation, booking by time, "before and after" works, a feed of client requests |
| Responses from pros | At first no more than 5 per request. On December 24 the limit was **cancelled**: the client sorts the responses, notifications no more than once an hour |
| Dealers | Partners without a limit and a paid package that the administrator grants manually. A car dealership page |
| Uploading ads by a dealer | From a CSV file and by a file address. A file that lost more than half of the cars is not applied as a whole |
| Dealer verification | The owner wants BankID or Diia. Cannot be connected yet: a legal entity is needed. The administrator checks |
| Partner's commission | Visible only to the administrator. The broker role is given only to the company's own employees |
| Login through Google and Telegram | Made, disabled. Login through the bot was removed after a security check |
| Private messages | You can write to a pro or a seller without an ad, but only to those who have an open page |
| Instagram | Auto-publishing is ready, disabled until the Meta keys and the consent text |
| MVS registry | Registration history by VIN from open data; part is visible to all, the full list — to the owner and the moderator |
| Repair in the calculator | Shown separately and not included in the total |
| Pages for AI search | `llms.txt` and the rules for robots are ready, the owner enables them |

**December 24. Customs clearance checked against official sources.** The age of a car is now counted one year less, hybrids with charging —
by the engine formula, the thresholds of the pension fee — for 2026 and 2027. Questions for the broker remain in `docs/LAUNCH_CHECKLIST.md`.

**December 25.**

- The bot got a menu by role, car search and ad posting in one message. The bot does not guess what it does not understand, it asks.
- A phone field with a country code, one rule for the number for the site and the bot.
- Analysis of payments: a way to get the service for free or twice was not found, but double orders and refunds were fixed.
- Telegram linking: before, someone else's link could be substituted. Now the bot shows the account's email and asks for consent.
- A full code check, fixes and cleanup (PRs 203–207).

### 6.4. December 26–27

| Topic | Options | What was chosen |
|---|---|---|
| Pension fee | Count from the full cost or from the customs value | From the customs value, the calculation was fixed |
| Updating auction fees | Automatically take from the auction sites or check against an independent source | A weekly check with a service and a warning about a discrepancy. The rates are not changed by it |
| Moving one's own ad by a link (9.46) and the dealer file (9.22) | Two pages or one | One page. The link fills in the form, nothing is published automatically. Disabled until the lawyer's answer |
| Policy and site rules | Copy someone else's or use as a basis | Use as a basis and write for our own service. Drafts await the lawyer |
| The «Обране» (Favorites) button | — | Responds immediately, a deleted item can be restored |
| An announcement for the whole site | — | A bar at the top, the text is changed in the admin |
| Mutation testing | Linux on the same computer or copies in Windows | Copies in Windows: Linux is on the same disk and would take more space |

### 6.5. December 29

| Topic | Options | What was chosen |
|---|---|---|
| Language of the repository | Mixed or one | English everywhere; the site texts for visitors stay Ukrainian |
| Which model does what | The main session may write small fixes itself, or only orchestrates | Opus only orchestrates, Sonnet writes all code, Haiku searches and runs the checks |
| Pre-launch checks and listings | Run the checks locally or on GitHub; open listings with the first wave or later | Checks run on GitHub; listings stay closed until the lawyer's answer |

### 6.6. January 1, 2027

| Topic | Options | What was chosen |
|---|---|---|
| Registration through Telegram | Only sign-in to an existing account, or a new account without an email | A new account, the email is added later in the cabinet. Made, disabled until the keys and the live check |
| An account without an email | A technical address or an empty field | An empty field: a technical address would receive letters and show up in exports |
| What such an account may do | Write and post at once, or only after an email | Only after a confirmed email (owner), as for everybody else |
| Proof instead of a password | Trust an open session, or confirm in Telegram again | Confirm in Telegram: a stolen session must not add an address or delete the account |
| The bot chat as a way to sign in | — | Still not: only the Telegram a person registered with or connected for sign-in |

### 6.7. January 2, 2027

| Topic | Options | What was chosen |
|---|---|---|
| Menu of the cabinet | Only the tiles of `/me` and the avatar menu, or a side panel | A dark panel that folds to icons, tried in the cabinet only; another section gets it by one line in `SIDEBAR_PATHS`. The sheet «Меню» takes the same look and gets icons (replaces "no icons" of 10.36) |
| A click on the avatar outside the cabinet | The short menu, or the panel of the cabinet | The same panel over the page at the right edge, in one movement from under the avatar; the cabinet itself is unchanged |
| After saving the profile | Stay with a line under the form, or go to the cabinet | Go to `/me` with the message: the person sees the result, the photo included |

---

## 7. What was rejected or postponed

| What | State | Why |
|---|---|---|
| Automatic collection of lots from auctions | Awaiting decision | Auction rules and rights to photos |
| Container tracking, VIN reports | Frozen | Not needed for the first income |
| Phone confirmation by SMS | Placeholder | Telegram solves the same task |
| Shadow blocking | Not done | The person is not told about it; the owner decides |
| Watermark on photos | Not done | The owner decides |
| Fiscal receipts (PRRO) | Connection point exists | Needs the accountant's answer |
| Korea as a direction | Not started | Only together with a decision on lot sources |
| Dark theme | Not enabled | It was not a priority |

## 8. Which decisions await the owner

- company details, domain, server, keys and prices;
- the broker's tariffs and delivery;
- the lawyer's answer on the drafts of documents and on the ad from a link;
- the accountant's answer on payments;
- lot sources and rights to photos (11.1).

The full order — `docs/LAUNCH_CHECKLIST.md`.

## 9. How to keep it going

A new line is added when a **decision is made**: date, what the options were, what was chosen and why. What exactly was done in the code
is written in `PROGRESS.md`.
