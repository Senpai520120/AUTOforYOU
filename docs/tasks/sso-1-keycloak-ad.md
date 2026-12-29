# Task SSO-1: sign-in via Keycloak (SSO) with Active Directory accounts, one person = one email

> Session model: **Opus** (authorization, foreign tokens, account binding). A security-reviewer (Opus) is mandatory (`CLAUDE.md`: changes to access rights and personal data); critical and important remarks must be fixed before closing. Estimate: 1–2 sessions.
> The owner decided: Keycloak answers «who are you», while **roles, ban and deletion remain in AUTOforYOU**. A user in Keycloak is unique by email, and in AUTOforYOU it is found by the same email.

## End result
A person with one email, for example `ad_alice@corp.example.test` from Active Directory, clicks «Увійти через SSO» (Sign in via SSO) on `/login`, enters the login and password from AD on the Keycloak page and returns to the site already signed in to **their own** AUTOforYOU account with this email. If they are already signed in through Keycloak in another realm application (Users & Roles at http://127.0.0.1:8000), the Keycloak form is not shown. The usual password sign-in works as before.

## Context: what is already ready (in another repository, change nothing there)
Keycloak and AD are started from `D:\Django-application-e2e`, branch `feature/active-directory`:
```powershell
cd D:\Django-application-e2e
docker compose -f docker-compose.yml -f docker-compose.sso.yml -f docker-compose.ad.yml up -d --build --wait
```
- Realm `myapp`. Keycloak for the browser: `http://localhost:8080`, from Docker: `http://keycloak:8080`. Console: `http://localhost:8080/admin`, `admin` / `admin`.
- **The issuer in tokens is always `http://localhost:8080/realms/myapp`** (`KC_HOSTNAME` is set), even if the request went to `keycloak:8080`. Discovery: `http://keycloak:8080/realms/myapp/.well-known/openid-configuration`. Authorization and logout go to `localhost:8080` (the browser sees it), token and certs go to `keycloak:8080`. Verified: a container in the network `sso-shared` gets the discovery.
- The client is already set up: `autoforyou`, confidential, secret `dev-only-autoforyou-secret` (for dev only), PKCE S256 is mandatory, direct grants are off. Redirect URIs: `http://localhost/api/v1/auth/oidc/callback/` and `http://localhost:8000/api/v1/auth/oidc/callback/`. Post-logout: `http://localhost/*`, `http://localhost:3000/*`. Keycloak rejects a foreign redirect (verified: 400).
- Docker network `sso-shared` (not external; it is created by the Users & Roles stack; Keycloak is available in it as `keycloak`). The Users & Roles stack must be started **before** the AUTOforYOU stack.
- In the realm `duplicateEmailsAllowed: false` and sign-in by email is allowed. People from AD come with `email_verified: true` (`trustEmail`). AD is read-only: passwords and disabling accounts are changed in AD.
- Test accounts, the password for all is `demo-password-123`: from AD `ad_alice` (`ad_alice@corp.example.test`), `ad_bob` (`ad_bob@corp.example.test`) and the disabled `ad_disabled`; own Keycloak accounts `demo_user` (`demo_user@example.com`) and `demo_admin` (`demo_admin@example.com`).
- A sample of the same logic in Django: `D:\Django-application-e2e\accounts\oidc.py` (`filter_users_by_claims`, `verified_email`). Read it for comparison, do not copy: there it is session auth via mozilla-django-oidc, here it is JWT.

## Context: AUTOforYOU
- `users.CustomUser`: `USERNAME_FIELD = 'email'`, email is unique. There are `role`, `is_banned`, `deleted_at`, `deletion_scheduled_at`, `session_version`, `is_email_verified`, `agreed_to_terms_at`.
- Sign-in: JWT in an httpOnly cookie. Issuing: `users/jwt.py: VersionedRefreshToken.for_user(user)`, the cookie is set by `users/cookies.py: set_auth_cookies(response, access, refresh)`, removed by `clear_auth_cookies`. There are no Django sessions for the API.
- `users/urls.py` is connected at `/api/v1/auth/`. There is already an `AuthConfigView` (`config/`): through it the frontend learns whether SSO is enabled.
- Frontend: Next.js, page `frontend/app/login/page.tsx`; the site is behind nginx at `http://localhost` (`/api/` is proxied to the backend).
- Tests do not go to the network (`core/test_runner.py`), factories are in `tests/factories.py`.
- **Cookie trap:** cookies do not distinguish ports. Users & Roles on `localhost:8000` and AUTOforYOU on `localhost` share `csrftoken`. In the manual check open Users & Roles at `http://127.0.0.1:8000`.
- Before starting: at the time of writing `autoforyou-backend-1` was in the state `Restarting`. Look at `docker compose logs backend` and fix it or describe the cause before checking SSO (this is outside the task, but without a live backend the check is impossible).

## Decisions (do not reconsider without the owner)
1. **No new OIDC library.** Two views on `requests` and PyJWT are enough: PyJWT is already installed together with SimpleJWT, and it has `PyJWKClient`. mozilla-django-oidc does not fit: it logs in to a Django session, while here it is a JWT cookie.
2. **Binding:** first by `sub` (new model `OidcIdentity(user OneToOne, sub unique)`), then by email, but **only when `email_verified is True`** (`iexact`, exactly one user).
3. **Privileged users are not bound automatically:** `is_staff`, `is_superuser`, `role` in (`broker`, `moderator`, `admin`). For them the management command `link_oidc_user <email>=<sub>` with `--replace`. Otherwise any Keycloak account with the admin's address would get their rights.
4. **SSO does not create new users** (`OIDC_CREATE_USERS=False` by default). If there is no account with this email: redirect to `/login?sso_error=no_account` with the text «Спочатку зареєструйтеся з цим email» (First register with this email). Reason: during registration the consents are recorded (`users/consents.py`, `agreed_to_terms_at`), and they must not be bypassed. Automatic creation with a consent screen is a separate task.
5. **Do not let in:** `is_active=False`, `is_banned`, `deleted_at` or `deletion_scheduled_at` not empty. The reason goes to the log, the user gets a general text.
6. Sign-in via SSO **does not change** `role` and groups. `is_email_verified` can be set to `True`: Keycloak has confirmed the address.
7. Flag `OIDC_ENABLED` (default `False`): without it there are no routes, no button, the behaviour is as before.

## Steps
1. **Branch.** `git switch -c feat/sso-keycloak` from the branch where development is going on (now `finish-site`, `main` is behind; if unclear, this is the only question for the owner). Do not touch others' uncommitted files (`.entire/`).
2. **Settings** (`core/settings.py`, zeroed in the block `if _TESTING:`): `OIDC_ENABLED`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, `OIDC_ISSUER` (= the browser realm URL, `iss` is checked against it), `OIDC_BROWSER_URL`, `OIDC_BACKEND_URL` (default = browser), `OIDC_REDIRECT_URI`, `OIDC_POST_LOGOUT_REDIRECT_URI`, `OIDC_CREATE_USERS`. Build the endpoints from two base URLs: `/protocol/openid-connect/auth|logout` from the browser, `/token|certs` from the backend. Discovery is not needed. Put all variables into `.env.example`, `.env.docker.example`, `.env.e2e.example` (you have the completeness test of the templates `core/tests_env_templates.py`).
3. **Model** `users.OidcIdentity` and a migration.
4. **`users/oidc.py`** (service layer, no HTTP views):
   - `build_auth_request(next_path)` returns the Keycloak URL and the data for the cookie: `state`, `nonce`, `code_verifier` (32 bytes each with `secrets.token_urlsafe`), `code_challenge` = base64url(SHA256), without `=`. Scope `openid email profile`.
   - `exchange_code(code, code_verifier)`: POST to the token endpoint (`grant_type=authorization_code`, `redirect_uri`, `client_id`, `client_secret`, `code_verifier`), timeout 5 s.
   - `verify_id_token(id_token, nonce)`: `jwt.decode` with the key from `PyJWKClient(certs_url)` (cached per process), `algorithms=['RS256']`, `audience=OIDC_CLIENT_ID`, `issuer=OIDC_ISSUER`, mandatory `exp`, `iat`, `sub`; `nonce` matches. Error → `OidcError`.
   - `find_user(claims)`: rules 2–5. Close the race of two first sign-ins with `transaction.atomic` + `IntegrityError` → refusal, as in the sample.
5. **Views** (`users/views.py` or `users/oidc_views.py`, routes `oidc/start/`, `oidc/callback/`, `oidc/logout/` in `users/urls.py` only when `OIDC_ENABLED`):
   - `start` (GET, `AllowAny`): `next` only a relative path of our own site (`url_has_allowed_host_and_scheme`, otherwise `/`). Put `state`, `nonce`, `code_verifier` and `next` into the signed httpOnly cookie `afy_oidc` (`django.core.signing.dumps`, a separate salt, `max_age` 600, `path=/api/v1/auth/oidc/`, `SameSite=Lax`, `Secure` as for the auth cookies). Response 302 to Keycloak.
   - `callback` (GET, `AllowAny`, throttling scope `login`): read the cookie (`signing.loads`, `max_age`), check `state` with `hmac.compare_digest`; if Keycloak sends `error` → refusal; exchange the code, verify the id_token, `find_user`. Success: `refresh = VersionedRefreshToken.for_user(user)`, `set_auth_cookies(response, refresh.access_token, refresh)`, delete `afy_oidc`, update `last_login`, 302 to `next`. Any refusal: delete `afy_oidc`, 302 to `/login?sso_error=<code>` without details. Keycloak tokens are never stored or logged.
   - `logout` (GET): `clear_auth_cookies` + 302 to the Keycloak logout with `client_id` and `post_logout_redirect_uri`, so that the Keycloak session also ends (single logout). `id_token_hint` is not required; Keycloak will then ask for confirmation. This is normal.
   - `AuthConfigView`: add `oidc_enabled` (bool) and `oidc_start_url`.
6. **nginx:** add `oidc/callback/` and `oidc/start/` to the location with the limit for `token|register` (`nginx/templates`), otherwise they will go to the general `/api/`.
7. **Command** `users/management/commands/link_oidc_user.py` (`email=sub`, `--replace`), for privileged users.
8. **Frontend** (`frontend/app/login/page.tsx`): the button «Увійти через SSO» is visible only if `config.oidc_enabled`. It is an ordinary link `<a href="/api/v1/auth/oidc/start/?next=...">`, not a fetch. Show the text according to `sso_error`. In the sign-out menu: if SSO is enabled, after the usual logout lead to `/api/v1/auth/oidc/logout/` (or a separate item «Вийти з SSO» (Sign out of SSO); choose the simpler one).
9. **Docker:** a new overlay `docker-compose.sso.yml` in AUTOforYOU: `backend` is connected to the external network `sso-shared` (and to its own default), env `OIDC_*` for dev: `OIDC_BROWSER_URL=http://localhost:8080/realms/myapp`, `OIDC_BACKEND_URL=http://keycloak:8080/realms/myapp`, `OIDC_ISSUER=http://localhost:8080/realms/myapp`, `OIDC_REDIRECT_URI=http://localhost/api/v1/auth/oidc/callback/`, `OIDC_CLIENT_ID=autoforyou`, the secret in `.env`, not in the yml. The main `docker-compose.yml` is not changed.
10. **Documentation:** a section «Вхід через SSO (Keycloak + AD)» (Sign-in via SSO (Keycloak + AD)) in the README (how to start both stacks, accounts, binding rules, the cookie trap), a line in `CLAUDE.md` and an entry in PROGRESS.md.

## Tests
Django (`users/tests_oidc.py`). No network: the RSA key is generated in the test, the id_token is signed with PyJWT, `requests.post` to the token endpoint and `PyJWKClient` are mocked. One expected code per assert; each test is checked by a mutation.
- `start`: 302 to `localhost:8080/.../auth`, in the URL `code_challenge_method=S256` and `client_id=autoforyou`; cookie `afy_oidc` httpOnly; `next=https://evil.example` becomes `/`.
- `callback` by a verified email: the existing user `ad_alice@corp.example.test` gets access/refresh cookies and a 302 to `next`; an `OidcIdentity` with `sub` is created; a repeated sign-in finds the user by `sub`, also after the email is changed in Keycloak.
- `email_verified` false or missing → refusal, no link is created.
- No user with this email → `sso_error=no_account`, the user is not created (with `OIDC_CREATE_USERS=False`).
- A privileged user (staff, superuser, broker, moderator, admin) is not bound by email; after `link_oidc_user` they can sign in.
- `is_banned`, `is_active=False`, `deleted_at`, `deletion_scheduled_at` → refusal.
- `sub` is already bound to another user → refusal; the user is already bound to another `sub` → refusal.
- Forgeries → refusal, cookies are not set: `state` does not match; no cookie; cookie older than 600 s; foreign `aud`; foreign `iss`; expired `exp`; `nonce` does not match; token signed with another key; `alg=none`/HS256.
- `error=access_denied` from Keycloak → refusal without calling the token endpoint.
- Role and `session_version` do not change after sign-in; the issued refresh contains `sv`.
- `OIDC_ENABLED=False`: routes return 404, `config` returns `oidc_enabled: false`.
- The 401 and 403 rules of the brief do not apply to the new endpoints (they are public), but show in a test that callback without a cookie issues nothing.

E2E (Playwright, `frontend/e2e`): one scenario `@sso` (and `test.skip` if `E2E_SSO` is not set): `/login` → «Увійти через SSO» → Keycloak form `ad_alice` / `demo-password-123` → the site, signed in as `ad_alice@corp.example.test`. Create the user in `e2e_seed` or with a fixture (the `@e2e.test` rule does not apply to it: the email must match AD; state this in a comment).

## Manual check (criterion of «done»)
1. The Users & Roles stack is running in AD mode (command above), then AUTOforYOU: `docker compose -f docker-compose.yml -f docker-compose.sso.yml up -d --build`. Backend healthy.
2. In AUTOforYOU there is an ordinary user `ad_alice@corp.example.test` with role `buyer` (registration or shell).
3. `http://localhost/login` → «Увійти через SSO» → Keycloak → `ad_alice` / `demo-password-123` → on the site signed in as `ad_alice@corp.example.test`, `/me` opens, the role is the same as before.
4. Single sign-on: in a new window sign in to `http://127.0.0.1:8000` as `ad_bob`; then in AUTOforYOU (with the user `ad_bob@corp.example.test`) press SSO: the form is not shown.
5. `ad_disabled` and a wrong password are not let in; an email without an account in AUTOforYOU gives the clear text `no_account`.
6. Sign-in by email on the Keycloak form (`ad_alice@corp.example.test` instead of `ad_alice`) also works.
7. The usual password sign-in, refresh and logout-all work as before; the full run of backend tests is green (via test-runner).

## Files
Change: `core/settings.py`, `users/urls.py`, `users/views.py` (`AuthConfigView`), `users/models.py`, `nginx/templates/*`, `frontend/app/login/page.tsx` (and the place of sign-out), `.env*` templates, `README.md`, `CLAUDE.md`.
Create: `users/oidc.py`, `users/migrations/00xx_oidcidentity.py`, `users/management/commands/link_oidc_user.py`, `users/tests_oidc.py`, `docker-compose.sso.yml`, the e2e scenario.
Do not touch: `D:\Django-application-e2e` (everything is ready there), `cars/`, the logic of the usual sign-in, blocking and captchas (1.5), `frontend/e2e/test-1.spec.ts`.
