# AUTOforYOU readiness plan

Written 2026-12-29: what is checked, what is missing and in what order to finish. Step-by-step actions are in `docs/LAUNCH_CHECKLIST.md`, tasks in `ROADMAP.md`.

## In short

The code for the first wave (calculator, request to the broker, model pages) is ready. What keeps the site closed:

1. No server, domain or working keys.
2. Company details, the partner and real delivery prices are not entered.
3. The documents are not checked by a lawyer.
4. No full rehearsal on a real server with HTTPS, mail and notifications.

## 1. What is already checked

| Check | What it catches | State |
|---|---|---|
| Backend tests, about 8.7k | Errors in server logic | Pass; two do not run on Windows |
| Code coverage of at least 97% | Code that no test runs | Watched on GitHub |
| Mutation tests | Tests that check nothing | Backend about 85% caught, frontend logic 92%, security 100% |
| Browser tests (Playwright) | Broken buttons, forms, screens | Chromium, Firefox, Android and iPhone modes on GitHub |
| Accessibility (WCAG A and AA) | Screens hard to use with poor sight | In place |
| Screenshot comparison | Accidentally shifted layout | In place |
| Access rights and personal data leaks | Other people's data shown to the wrong person | In place |
| Concurrent actions | Double payment, double moderation | In place |
| Vulnerable libraries, secrets in code | Known holes, forgotten keys | In place |
| Backup and restore | A backup that cannot be restored | In place, on every GitHub run |

## 2. Pre-launch checks added on 2026-12-29

### Run weekly (`.github/workflows/readiness.yml`)

| Check | What it does | Pass condition or result |
|---|---|---|
| API fuzzing (Schemathesis) | Random requests to the API as guest, buyer and broker | No 5xx responses |
| Passive security scan (ZAP) | Looks at the running site from outside | No findings of level FAIL |
| Load (k6), 50 visitors | Will the site hold after advertising | 1905 requests, 0 errors, p95 of pages 28 ms (shared runner) |
| Image vulnerabilities (Trivy) | Holes in the system, not in our code | No HIGH or CRITICAL with an available fix |
| Broken links | 404 pages inside the site | 131 checked, 0 broken |

### Run on pull requests that change the pages, and weekly (`.github/workflows/page-speed.yml`)

| Check | What it does | Pass condition or result |
|---|---|---|
| Lighthouse budget, mobile (10.39) | Opens `/`, `/calculator`, `/ua`, a model page, a listing card and `/login` three times each and takes the median | LCP up to 2.5 s, CLS up to 0.1, TBT up to 300 ms, scripts up to 290 KiB, accessibility from 95 (`load/lighthouse-budget.json`). First run in CI (2026-12-29): `/login` failed (LCP 3.5 s, CLS 0.38), being fixed in the page; two single runs failed inside Lighthouse (`NO_NAVSTART`), such a run is now repeated, at most twice per page |

Changes to the backend alone are measured by the weekly run.

The load figures come from a shared runner; only the figures from the real server count.

### Done

- ruff security rules (S) for Python code.
- Tests of e-mail subjects and bodies.
- Tests of the year change in the calculator.
- App manifest (site icon on the phone screen).

### Found and fixed

- 26 vulnerable packages in the Docker images.
- Passwords got into the URL when a form was sent before the scripts loaded.
- A race of imports right after a server start (500).
- A 500 on an offer without a category.

### Still open (technical)

| Item | Pass condition | Task |
|---|---|---|
| Migration test from an older database with data | The older database upgrades without losses | 10.38 |
| Two ZAP findings on CSP `'unsafe-inline'` | Known, not blocking | — |

Mutation tests do not need to reach 100%: the weekly run over the most important parts is enough.

## 3. Checks on real devices (task 10.40)

The iPhone mode in Playwright is not a real iPhone: another browser build, without real memory, network or keyboard. Needs a server with an address and real phones, about an hour.

- [ ] iPhone, Safari: calculator, request, phone field, menu, photos.
- [ ] Android, Chrome: the same.
- [ ] Open the site from Telegram and Instagram: they have their own built-in browsers.
- [ ] Slow internet: 3G mode.
- [ ] Five acquaintances calculate a car and send a request without hints; write down where they stopped.

## 4. Rehearsal on the server

A rehearsal was done on 2026-11-16 on a temporary server, but without HTTPS, mail or external notifications.

- [ ] Server and domain, `deploy.sh`, HTTPS certificate.
- [ ] `launch_check` shows 0 errors.
- [ ] Mail reaches Gmail and ukr.net, not the spam folder.
- [ ] A request from a phone reaches the broker in Telegram, and by e-mail if Telegram is unavailable.
- [ ] Stop the application server: the owner gets an alert. Start it again.
- [ ] Restore a backup from the cloud into an empty database and time it.
- [ ] Update the site and roll it back.
- [ ] Repeat the ZAP and k6 checks on this server.
- [ ] Show the site to a small circle for a week and look at the errors every day.

## 5. Owner's decisions

### Before opening the calculator and requests

| What | Why |
|---|---|
| Server and domain | No site without them |
| Business registration (ФОП or ТОВ) and company details | Required in the documents |
| Partner and contract | Without the partner name the request form is off |
| Real delivery and service prices | The current ones are test values |
| Lawyer: policy, rules, consent | Drafts exist |
| Mail service, Turnstile, Sentry, backup storage | Need the owner's accounts |

### Before opening the listings section

1. **Law No. 4903-IX on digital platforms**, in force from 2027-01-01. A platform through which sellers receive income must register with the tax service, report on sellers and in some cases withhold tax. According to law firm reviews, the fine for not registering is UAH 172,940, and a new platform has 60 days after starting work. Services that only publish ads are excluded. We are probably one of them: money for the car does not pass through the site and the deal price is not stored. But there is a "deal done" mark, so a lawyer's or accountant's answer is needed. The text of the law itself could not be read; this relies on explanations by the Ministry of Finance, Deloitte, PwC and Asters.
2. **The 183-day rule (Law No. 5064-IX)**, applies from 2027-01-01: the first sale within a year of a car owned for less than 183 days is taxed at 23%. The place for the warning in the form is ready; the lawyer's wording is needed (task 10.35).
3. **Payments:** enable only after the offer contract and the accountant's answer on receipts.

The listings section stays closed until the lawyer's answer.

**Watch, do not wait:** the new law on personal data (draft No. 8153) is not adopted yet; the fines in the draft are much higher than the current ones.

## 6. Market and what to add

- The market is shrinking: about 4.6 thousand used cars from the USA were bought in November 2026, 16% less than a year before.
- 36% of them are electric. Leaders: Tesla Model Y (486), Model 3 (448), Ford Escape (368), BMW X3 (306), BMW X5 (288).
- AUTO.RIA has more than 300 thousand ads; competing on quantity is pointless. Our strength is an honest full calculation and a clear path to a request.
- Reviews of import companies complain about prepayment, money not returned and managers who disappear.

| Priority | What to add | Why | Who |
|---|---|---|---|
| 1 | Next to the request: payment stages, contract, refund terms | The client's main fear is losing the prepayment | Text: owner and lawyer; screen: agent |
| 2 | Promised response time and the request status | Complaints about managers who disappear | Owner names the time |
| 3 | Pages of the market leaders: Model Y, Model 3, Escape, X3, X5 | Current demand | Agent checks which are missing |
| 4 | Calculator result: a range and the date of the rates | Prices in other sources differ by thousands of dollars | Agent |
| 5 | "Plan and fact" cases: calculation against real costs | The strongest proof of honesty | After the first clients |

Done already: calculator tests for the year change and the app manifest.

Not needed now: an app in the stores, AI repair estimates, collecting auction lots without the lawyer's answer.

## 7. Order

1. **Now, without the owner:** the open technical items of section 2, priorities 3 and 4 of section 6.
2. **Owner:** server, domain, partner, company details, lawyer.
3. **Together, one or two days:** rehearsal on the server (section 4) and phones (section 3).
4. **Closed preview, one week.**
5. **Opening of the first wave:** calculator, requests, model pages.
6. **Listings:** separately, after the lawyer's answers from section 5.

**The site is ready to publish when:** all checks are green, `launch_check` shows 0 errors, a request from a real phone reached the broker, a backup was restored from the cloud, the lawyer confirmed the documents.

## Sources

- Ministry of Finance on the platform rules, 2026-12-23: https://www.kmu.gov.ua/news/novi-pravyla-dlia-tsyfrovykh-platform-z-1-sichnia-2027-roku-do-choho-hotuvatysia-operatoram-i-prodavtsiam
- Deloitte, who is not a platform: https://www.deloitte.com/ua/uk/services/tax/perspectives/digital-platforms-rules-already-in-force.html
- Asters, fine and deadlines: https://www.asterslaw.com/press_center/legal_alerts/ukraine_passed_platform_income_tax_law/
- PwC: https://www.pwc.com/ua/uk/publications/tax-and-legal-alert/2026/zakon-DAC7-15111-d.html
- The 183-day rule: https://minfin.com.ua/ua/2026/11/28/186632003/
- Draft law No. 8153: https://itd.rada.gov.ua/billinfo/Bills/Card/40707
- Cars from the USA, November 2026: https://news.infocar.ua/import_vzhyvanykh_avtomobiliv_iz_ssha_v_ukrayinu_skorotyvsya_na_16_vidsotkiv_194744.html
- Number of AUTO.RIA ads: https://eauto.org.ua/en/news/101165-used-car-listings-on-auto-ria-in-august-inventory-rose-5-1-median-asking-price-reached-9-100
- Reviews of import services: https://www.vidhuk.ua/uk/poslugi-automobile
- Vercel production checklist: https://vercel.com/docs/production-checklist
- OWASP ASVS: https://owasp.org/www-project-asvs/
- Limits of iPhone testing in Playwright: https://www.browserstack.com/guide/playwright-safari
