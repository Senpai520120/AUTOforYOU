# Audit: 08 — Frontend: account and shell

## Composition

Middleware (`frontend/middleware.*`, `frontend/proxy.*`) — **missing**.

| File | Lines | Purpose |
|---|---|---|
| frontend/api/client.ts | 80 | Client fetch wrapper, JWT from localStorage, refresh on 401 |
| frontend/api/me.ts | 16 | Cabinet API: trusted-shops, shipments |
| frontend/lib/auth-context.tsx | 110 | AuthProvider: login/logout/refresh, profile |
| frontend/lib/server-api.ts | 51 | Server-side (SSR) anonymous GET requests, query whitelist |
| frontend/lib/types.ts | 421 | TS types of the API |
| frontend/lib/utils.ts | 15 | `listingSlug` |
| frontend/lib/consent.ts | 77 | (package 11) consent to storage — the link see below |
| frontend/next.config.ts | 38 | remotePatterns for next/image |
| frontend/app/layout.tsx | 46 | Root layout, metadata, AuthProvider, Header/Footer/CookieBanner |
| frontend/app/page.tsx | 227 | Home page (SSR, force-dynamic) |
| frontend/app/error.tsx | 38 | Error boundary |
| frontend/app/global-error.tsx | 30 | Global error boundary |
| frontend/app/not-found.tsx | 25 | 404 |
| frontend/app/login/{layout,page}.tsx | 10 + 55 | Login |
| frontend/app/register/{layout,page}.tsx | 10 + 99 | Registration |
| frontend/app/me/layout.tsx, loading.tsx, page.tsx | 10 + 20 + 71 | Cabinet: menu |
| frontend/app/me/calculations/page.tsx | 63 | My calculations |
| frontend/app/me/deals/page.tsx | 207 | Deals and reviews |
| frontend/app/me/favorites/page.tsx | 104 | Favorites |
| frontend/app/me/local-listings/page.tsx | 302 | My listings (C2C), promotion, «продано» [sold] |
| frontend/app/me/messages/page.tsx | 262 | Correspondence |
| frontend/app/me/notifications/page.tsx | 118 | Notifications |
| frontend/app/me/saved-searches/page.tsx | 117 | Saved searches |
| frontend/app/me/shipments/page.tsx | 87 | Containers |
| frontend/app/me/telegram/page.tsx | 131 | Telegram linking |
| frontend/app/me/trusted-shops/page.tsx | 99 | Partners (service stations etc.) |
| frontend/components/layout/Header.tsx | 107 | Header, unread counters |
| frontend/components/layout/Footer.tsx | 24 | Footer |
| frontend/components/ui/Badge, CookieBanner, CookieSettings, DemoBanner, Skeleton, Spinner | 20/55/67/23/28/6 | UI primitives |

Total ~3270 lines. No models (frontend).

Pages: `/`, `/login`, `/register`, `/me`, `/me/{calculations,deals,favorites,local-listings,messages,notifications,saved-searches,shipments,telegram,trusted-shops}`, 404/errors.

Backend endpoints in use: `POST /api/v1/auth/token/` (auth-context.tsx:81), `POST /api/v1/auth/token/refresh/` (auth-context.tsx:53, client.ts:6), `GET /api/v1/auth/profile/` (auth-context.tsx:39), `POST /api/v1/auth/register/` (register/page.tsx:24), `/api/v1/auth/me/trusted-shops/`, `/api/v1/auth/me/shipments/` (api/me.ts:6-15), `/api/v1/telegram/link-token/`, `/api/v1/telegram/link/` (telegram/page.tsx:35,48), SSR: `/api/v1/listings/?channel=retail`, `/api/v1/pricing/rates/` (page.tsx:35,49).
**Not used:** `POST /api/v1/auth/token/logout/` (users/urls.py:29) — exists on the backend, the frontend does not call it.

## Functions

| Function | State | file:lines | Comment |
|---|---|---|---|
| Login by email/password | done | lib/auth-context.tsx:80-92, app/login/page.tsx:15-26 | Any error (incl. 429/500) → «Невірний email або пароль» [Wrong email or password] (auth-context.tsx:86) |
| JWT storage | broken (per brief) | auth-context.tsx:29-30,60-61,88-89; api/client.ts:4,13,22,71 | access and refresh in `localStorage` |
| Access-token refresh | broken | api/client.ts:3-15,31-38 | The rotated refresh is not saved (client.ts:13); with `ROTATE_REFRESH_TOKENS`+`BLACKLIST_AFTER_ROTATION` (core/settings.py:350-351) the session breaks; race of parallel refreshes (see 08-Q1) |
| `refreshToken` in the context | dead code | auth-context.tsx:49-67 | Called by nobody; a second, diverging refresh implementation |
| Logout | partial | auth-context.tsx:28-33, Header.tsx:27-30, me/page.tsx:66 | Only clears localStorage; the refresh is not revoked on the server |
| Registration | partial | app/register/page.tsx:16-36 | Consent exists (66-85); no captcha, no email confirmation; redirects to `/login?registered=1`, but login does not read the parameter |
| Email confirmation | missing | — | The field `is_email_verified` exists in the model (users/models.py:40), no flow |
| Captcha / anti-bot | missing | register/page.tsx | — |
| Password reset by email | missing | login/page.tsx:49-51 | No «Забули пароль?» [Forgot password?] link, no pages |
| Password change in the cabinet | missing | me/page.tsx:17-28 | — |
| Profile editing (name, phone) | missing | me/page.tsx | PATCH `/auth/profile/` exists on the backend, no UI |
| Account deletion | missing | me/page.tsx | — |
| Export of one's own data | missing | me/page.tsx | — |
| Revoking all sessions | missing | — | — |
| Protection of private pages | partial | each `me/*/page.tsx` (e.g. me/page.tsx:11-15) | Only a client-side `useEffect → router.push('/login')`; no middleware; no `?next=` return |
| SSR requests | done (anonymous) | lib/server-api.ts:32-40, app/page.tsx:33-56 | There is no authenticated SSR — no personal data leaks in SSR HTML; but SSR of private pages is impossible too |
| CSRF | missing | — | Not needed now (Bearer), but mandatory after moving to cookies |
| Broker cabinet | missing | me/page.tsx:17-28, lib/types.ts:9 | The role `broker` is absent both in the type and in the model (users/models.py:25-28) |
| Cabinet: menu | done | me/page.tsx:17-64 | The role label does not know broker (42) |
| My calculations | partial | me/calculations/page.tsx | Only the first page; errors → empty state |
| Deals/reviews | done | me/deals/page.tsx | Load error → «Угод поки немає» [No deals yet] |
| Favorites | done | me/favorites/page.tsx | Deletion errors are swallowed (32-34) |
| My listings | done | me/local-listings/page.tsx | `alert/confirm` instead of UI; modal without a11y |
| Messages | partial | me/messages/page.tsx | Not adapted for mobile (145) |
| Notifications | done | me/notifications/page.tsx | «Прочитать все» [Read all] is optimistic even on error (50-51) |
| Saved searches | done | me/saved-searches/page.tsx | Optimistic update/delete on error (38-46) |
| Containers | done | me/shipments/page.tsx | No catch (34) |
| Telegram | done | me/telegram/page.tsx | Bot name hard-coded (107) |
| Partners | partial | me/trusted-shops/page.tsx | No error handling for create/delete (27,34), deletion without confirmation |
| Header | partial | components/layout/Header.tsx | On mobile navigation is hidden without a burger menu (41) |
| Footer | partial | components/layout/Footer.tsx | No company details/contacts (issue #10) |
| 404 / error / global-error | done | not-found.tsx, error.tsx, global-error.tsx | No sending of errors to monitoring; global-error does not import globals.css (not checked visually) |
| Home page | done | app/page.tsx | Rates hard-coded in the text (85-89) |
| Demo banner | partial | components/ui/DemoBanner.tsx:4 | The flag exists, but the duplicates «Тестові тарифи» [Test tariffs] in Footer/Home do not depend on it |
| Cookie banner / settings | done | CookieBanner.tsx, CookieSettings.tsx | Link to consent.ts (package 11) — see below |

**Link to `lib/consent.ts` (package 11):** consent.ts:4 explicitly states «Сайт зберігає дані в localStorage, а не в cookie» [The site stores data in localStorage, not in cookies], and the banner text (CookieBanner.tsx:30) says «Ми зберігаємо у вашому браузері дані, потрібні для входу в акаунт» [We store in your browser the data needed to log in to the account]. After migrating the JWT to an httpOnly cookie (08-S1), consent.ts:1-11, the CookieBanner text and the `/cookies` page must be rewritten together (the page itself reads localStorage — app/cookies/page.tsx, 4 mentions).

## Check against BRIEF.md

| Brief item | Status | Details |
|---|---|---|
| §3 JWT not in localStorage, httpOnly+Secure+SameSite cookie, CSRF, SSR works | **contradicts** | localStorage (08-S1), no CSRF (08-S3) |
| §3 Registration: email confirmation | not enough | 08-S4 |
| §3 Consent to data processing | matches | register/page.tsx:66-85, the backend checks it (users/serializers.py:11) |
| §3 Captcha or equivalent | not enough | 08-S4 |
| §3 Password reset by email, password change in the cabinet, revoking all sessions | not enough | 08-S5 |
| §3 Login attempt limit | not enough on the frontend (messages), backend — another package | auth-context.tsx:86 masks 429 (08-S8) |
| §3 No leaks through SSR HTML | matches | SSR is only anonymous (server-api.ts:1-9); private pages are client-side |
| §3 Account deletion, data export | not enough | 08-S6 |
| §3 Privacy policy/cookie — link | partly matches | links in Footer.tsx:11-17 and register; the texts are tied to localStorage |
| §3 Roles buyer/dealer/broker/admin | broker missing | lib/types.ts:9, me/page.tsx:42 (08-Q8) |
| §3 Security headers (CSP, HSTS) | missing at the Next level | next.config.ts without `headers()` (08-S9) — possibly solved in nginx (not checked) |
| §1 Broker cabinet with lead statuses | missing | 08-Q8 |
| §2 Everything is configured without code | partly contradicts | 08-C1…C5 |
| §2 Test data is marked and the mark disappears automatically | contradicts | «Тестові тарифи» hard-coded in Footer.tsx:18-20 and page.tsx:118-120, does not depend on the flag (08-C2) |
| §4 Stage 6: mobile version, empty states, errors, accessibility | partly | 08-Q4, Q5, Q6, Q11 |
| §5 No hard-coded contacts | contradicts | bot name (08-C4); company details are absent altogether (08-C1, issue #10) |
| §5 Playwright for functions | not enough | no tests of login/logout/me |

## Security and personal data

| ID | Level | Problem | file:line | How to fix |
|---|---|---|---|---|
| 08-S1 | critical | Access and refresh JWT are stored in `localStorage` — any XSS steals the refresh for 7 days (core/settings.py:349) | lib/auth-context.tsx:29-30,60-61,88-89; api/client.ts:4,13,22,71 | Issue the tokens from the backend in httpOnly+Secure+SameSite cookies, `credentials: 'include'`, remove localStorage |
| 08-S2 | important | Logout does not revoke the refresh: `/api/v1/auth/token/logout/` is not called | lib/auth-context.tsx:28-33; users/urls.py:29 | In `logout()` call POST token/logout/ (or the server clears the cookie + blacklist) |
| 08-S3 | important | No CSRF infrastructure (needed with cookie authentication) | api/client.ts:23-27 | When moving to cookies — CSRF token (double-submit) in the `X-CSRFToken` header for unsafe methods |
| 08-S4 | important | Registration without email confirmation and without captcha; `is_email_verified` is not used | app/register/page.tsx:24-28; users/models.py:40 | Email with a one-time link + Turnstile/hCaptcha (free), UI «перевірте пошту» [check your email] |
| 08-S5 | important | No password reset, no password change and no «sign out from all devices» | app/login/page.tsx:49-51; app/me/page.tsx:17-28 | Pages `/password-reset`, `/password-reset/confirm`, `/me/security` |
| 08-S6 | important | No account deletion and no data export (Law «Про захист персональних даних» [On the protection of personal data]) | app/me/page.tsx:17-28 | Section «Мої дані» [My data]: JSON export and deletion with password confirmation |
| 08-S7 | desirable | Private pages are protected only on the client, no middleware, no return to the original page | app/me/page.tsx:11-15 (and analogues in all me/*) | `middleware.ts` based on the presence of the cookie session + `?next=` |
| 08-S8 | desirable | Any login error (429 block, 500, network) is shown as «Невірний email або пароль» [Wrong email or password] | lib/auth-context.tsx:86 | Distinguish 400/401, 429 («спробуйте через N хв» [try again in N min]), 5xx |
| 08-S9 | desirable | No security headers (CSP, X-Frame-Options, HSTS, Referrer-Policy) at the Next level | next.config.ts:12-36 | `async headers()` in next.config or in the reverse proxy (check the infrastructure package) |
| 08-S10 | desirable | `remotePatterns` with `*.cloudfront.net`, `*.amazonaws.com` — the image optimizer proxies any foreign distribution | next.config.ts:28-33 | Concrete hosts from `.env` |
| 08-S11 | desirable | Display of counterparties' emails (minimisation of personal data): seller/buyer in deals, everyone who wrote in the «продано» [sold] modal | app/me/deals/page.tsx:102; app/me/local-listings/page.tsx:133-134 | Show the name/a mask; check the deals serializers (another package) |
| 08-S12 | desirable | `router.push(item.link)` without a check that the link is relative | app/me/notifications/page.tsx:46 | Allow only paths starting with `/` |

Positive: the SSR layer is anonymous and has a whitelist of queries (lib/server-api.ts:14-29); registration does not allow choosing admin (users/serializers.py:12-18); the B2B link in the header by `is_verified_dealer || is_staff` (Header.tsx:48).

## Readiness for configuration

| ID | What is hard-coded / stub | file:line | Where to move it |
|---|---|---|---|
| 08-C1 | The footer has no company details, contacts, phone, email, address (issue #10) | components/layout/Footer.tsx:9-20 | Site settings model in admin (SiteSettings) → SSR request |
| 08-C2 | «Тестові тарифи — всі розрахунки є демонстраційними» [Test tariffs — all calculations are demonstrational] is hard-coded, does not depend on `NEXT_PUBLIC_DEMO_MODE`/`is_estimate` | components/layout/Footer.tsx:18-20; app/page.tsx:118-120 | Use `DemoBanner`/the flag from `.env` or a sign from the API |
| 08-C3 | Rates in the home page text: «Акциз: 50–150 €/л», «Мито 10%», «ПДВ 20%», ports Klaipeda/Gdansk | app/page.tsx:83-90 | Take from `/api/v1/pricing/rates/` (tariffs are data) or generalise the text |
| 08-C4 | Bot name `@AUTO_F_Y_bot` and «Посилання діє 30 хвилин» [The link is valid for 30 minutes] | app/me/telegram/page.tsx:107,109 | Name from the link-token response / `NEXT_PUBLIC_TELEGRAM_BOT`; the term from `expires_at` (present in the response, line 9) |
| 08-C5 | Fallbacks `http://localhost:8000` (5 places) and `https://autoforyou.ua` — in production, without the variable, the site will silently go to localhost/a foreign domain | api/client.ts:1; lib/auth-context.tsx:6; lib/server-api.ts:10; app/page.tsx:7; next.config.ts:6; app/layout.tsx:8 | A single `lib/config.ts`, fail at build time in production without variables |
| 08-C6 | Default text of the demo banner | components/ui/DemoBanner.tsx:16-18 | Acceptable; if needed — the text from admin |
| 08-C7 | «Зверніться до менеджера» [Contact the manager] without a contact | app/me/shipments/page.tsx:49 | The manager's contact from SiteSettings |
| 08-C8 | Hosts Copart/IAAI/CDN in remotePatterns | next.config.ts:27-33 | `.env` (list of hosts) |

## Code quality

| ID | Level | Problem | file:line |
|---|---|---|---|
| 08-Q1 | critical | Forced logout after 15–30 min: (1) `refreshAccessToken` does not save the new refresh on rotation — the old one is already in the blacklist (core/settings.py:350-351), the second refresh surely fails → clearing and redirect to /login; (2) a race: the Header polls 2 endpoints in parallel every 30 s (Header.tsx:18-23), after the access expires both get 401 and both send the same refresh — the second gets «blacklisted» → logout. A single in-flight promise for refresh is needed | api/client.ts:3-15,31-38 |
| 08-Q2 | important | `apiFetch` on any 401 without a refresh does `window.location.href='/login'` — a guest who hits an endpoint with 401 is thrown to login; also `localStorage` will crash on the server | api/client.ts:22,31-38 |
| 08-Q3 | desirable | Two diverging refresh implementations; `refreshToken`, `tokens` from the context are not used | lib/auth-context.tsx:49-67,100 vs api/client.ts:3-15 |
| 08-Q4 | important | Mobile header: `nav` `hidden md:flex` without a burger menu — on a phone there are no links to catalogues/calculator/B2B; the right part (2 icons + name + «Вийти» [Log out]) may not fit in 360px (not checked) | components/layout/Header.tsx:41,57-91 |
| 08-Q5 | important | Messages are not adapted: the list of dialogues has a fixed width `w-72` next to the thread | app/me/messages/page.tsx:143-145 |
| 08-Q6 | important | API errors are disguised as an empty state («нічого немає» [nothing here]): `.catch(() => {})` or no catch | me/calculations:19; me/shipments:34; me/trusted-shops:22; me/favorites:25; me/notifications:38; me/saved-searches:35; me/deals:40; me/local-listings:54; me/messages:42-43 |
| 08-Q7 | important | Optimistic changes are applied even on error; create/delete without try/catch → unhandled rejection with no message | me/saved-searches:38-46; me/notifications:49-52; me/trusted-shops:25-36; me/favorites:32-34 |
| 08-Q8 | important | No broker role and no broker cabinet (leads with statuses — the main scenario of §1) | lib/types.ts:9; app/me/page.tsx:17-28,42; users/models.py:25-28 |
| 08-Q9 | important | No profile editing (name, phone), although the API exists | app/me/page.tsx |
| 08-Q10 | desirable | `/login?registered=1` — the parameter is not handled, the user does not see «акаунт створено» [account created] | app/register/page.tsx:28; app/login/page.tsx |
| 08-Q11 | desirable | Accessibility: `<label>` not linked to fields (no htmlFor/id) in login and register; partner fields only with a placeholder; stars without aria-label; the «продано» modal without `role="dialog"`/`aria-modal`/Esc/focus trap; error messages without `role="alert"`; Spinner without `role="status"`; the «↻» button only with a title; emoji icons of the menu without aria-hidden | login/page.tsx:34-41; register/page.tsx:51-52,58-59; me/trusted-shops:56-71; me/deals:140-145; me/local-listings:114; login:43, register:87; ui/Spinner.tsx:4; me/messages:203-209; me/page.tsx:56 |
| 08-Q12 | desirable | Mixing of languages in the UI: «Запчасти» [Spare parts] (Russian), «Погрузка» [Loading] (Russian), «Перекупам UA» [For resellers UA] (slang), English «buyer fee, gate, environmental, virtual bid», «ETA», «Алерти» [Alerts]; backend errors can come in Russian (e.g. `'refresh обязателен.'` [refresh is required.], users/views.py:31); Russian comments in UA files | me/trusted-shops:10; me/shipments:18,66; Header.tsx:38; app/page.tsx:83; me/saved-searches:79,93; ui/DemoBanner.tsx:1-3; lib/consent.ts:18-19 |
| 08-Q13 | desirable | `DealCard` is declared inside the render (remounts on every render); `timeAgo` is duplicated | me/deals:90; me/notifications:17-24 = me/messages:9-16 |
| 08-Q14 | desirable | The home page duplicates a server fetch instead of `serverGet` | app/page.tsx:7,33-56 vs lib/server-api.ts:32 |
| 08-Q15 | desirable | No pagination in the cabinet — only the first page is shown | me/calculations:19; me/shipments:34; me/trusted-shops:22; me/local-listings:53 |
| 08-Q16 | desirable | The error message = `res.statusText` (empty on HTTP/2); `Content-Type: application/json` on GET/DELETE → an extra CORS preflight | api/client.ts:23-24,43 |
| 08-Q17 | desirable | error/global-error only `console.error`, no sending to monitoring; `<a>` instead of `Link`; global-error does not import globals.css (styles may not apply — not checked) | app/error.tsx:11-13,29; app/global-error.tsx:1-30 |
| 08-Q18 | desirable | Deletion without confirmation; `alert/confirm` instead of UI | me/trusted-shops:33-36,90; me/saved-searches:38-41,95-100; me/local-listings:59,64,86 |
| 08-Q19 | desirable | Polling of counters every 30 s, including in background tabs | components/layout/Header.tsx:23 |
| 08-Q20 | desirable | Mixed `.then(setX)` without handling and an early `return null` without an indicator (an empty screen while the profile loads) | me/page.tsx:15; me/favorites:37; me/telegram:27 |

## Tests

Covered (Playwright, `frontend/e2e/`, only the Desktop Chrome project — playwright.config.ts:34-38):
- `register.spec.ts` — 5 tests: fields/consent checkbox, block without consent, links to terms/privacy, footer.
- `negative.spec.ts` — 4 registration tests (email, password mismatch, duplicate, simple password) + 5 calculator.
- `test-1.spec.ts` — 5 tests of the header for a guest.
- `home.spec.ts` — 5 tests of the home page; `ssr.spec.ts`, `catalog.spec.ts` — outside the package.
- Django: `users/tests.py` — 38 tests (logout/blacklist, registration with consent, admin role forbidden, etc.) — backend, another package.

Not covered: login (success/error/429), logout (revoking the refresh), refresh token and parallel 401s, guest redirect from `/me/*`, all cabinet pages, mobile header, empty/error states, a11y.

Required scenarios:
- Playwright: login success → /me; wrong password → message; guest on `/me/*` → /login and return via `next`; logout → a repeated request with the same refresh is rejected; «the session lives > 15 min» (time mock / short ACCESS_TOKEN_LIFETIME in the test environment) with parallel requests; a check that there are no tokens in `localStorage` (after 08-S1) and an `HttpOnly` cookie; mobile project (Pixel/iPhone) — burger, messages; API 500 → a visible error message, not an empty state; axe check of login/register/me; password reset/change, account deletion/export (after implementation).
- Django: refresh with rotation + reuse of the old refresh → 401; CSRF is mandatory for cookie authentication; export/deletion endpoints — 401 for a guest, 403/404 for someone else's.

## Summary (≤15 lines)

Readiness of the package ~55%: the shell (layout, header, footer, 404/errors), login/registration with consent and 10 cabinet sections work, SSR is anonymous — there are no personal data leaks in HTML.
Critical: **08-S1** JWT (access+refresh) in localStorage — a direct contradiction of brief §3; **08-Q1** the refresh does not save the rotated token and races on parallel 401s → the user is thrown to /login after 15–30 min.
Important: no refresh revocation on logout (08-S2), CSRF (08-S3), email confirmation/captcha (08-S4), password reset/change and session revocation (08-S5), account deletion/export (08-S6); no broker role and cabinet (08-Q8), no profile editing (08-Q9).
UX: mobile header without a burger (08-Q4), messages not responsive (08-Q5), API errors shown as empty states (08-Q6), optimistic changes on errors (08-Q7).
Configuration: footer without details (08-C1, issue #10), «Тестові тарифи» hard-coded outside the demo flag (08-C2), excise/duty/VAT rates in the home text (08-C3), bot name (08-C4), localhost/domain fallbacks (08-C5).
Link with package 11: consent.ts and CookieBanner describe storing the login in localStorage — rewrite together with 08-S1.
There are no tests for login/logout/cabinet/mobile version.

Count: critical 2 / important 15 / desirable 23.
