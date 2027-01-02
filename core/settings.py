import os
import sys
from datetime import date, timedelta
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load .env from the project root (next to manage.py).
# encoding='utf-8' is explicit — avoids any system-locale surprises on Windows.
load_dotenv(BASE_DIR / '.env', encoding='utf-8', override=False)

# ─── Security ──────────────────────────────────────────────────────────────
# DEBUG=False by default; for local development add DEBUG=true to .env
DEBUG = os.environ.get('DEBUG', 'false').lower() in ('true', '1', 'yes')

# Test-runner flag: the only one, computed once (see the isolation block at the end of the file).
def _is_test_run(argv):
    """Test run - only `manage.py test` / `python -m django test` (argv[1] == 'test').

    `'test' in argv` triggered on `celery -Q test` or `--hostname test` and disabled the protections in
    production.
    """
    return list(argv[1:2]) == ['test']


_TESTING = _is_test_run(sys.argv)

# In production set: ALLOWED_HOSTS=yourdomain.com,www.yourdomain.com
_raw_hosts = os.environ.get('ALLOWED_HOSTS', '')
_explicit_hosts = [h.strip() for h in _raw_hosts.split(',') if h.strip()]
if _explicit_hosts:
    ALLOWED_HOSTS = _explicit_hosts
elif DEBUG:
    ALLOWED_HOSTS = ['localhost', '127.0.0.1', '0.0.0.0']  # noqa: S104 - an allowed Host header of development, nothing listens on it
elif _TESTING:
    ALLOWED_HOSTS = ['testserver', 'localhost', '127.0.0.1']
else:
    # 01-Q9: without ALLOWED_HOSTS production would answer 400 to every request - better not to start.
    raise ImproperlyConfigured('ALLOWED_HOSTS is not set. Set the site domain in .env: ALLOWED_HOSTS=domain,www.domain')

# ─── SECRET_KEY and DEBUG (task 7.2, 01-S10, 01-C8) ────────────────────────────
from core.secret_key import check_debug_hosts, resolve_secret_key  # noqa: E402

SECRET_KEY = resolve_secret_key(os.environ, debug=DEBUG, testing=_TESTING, base_dir=BASE_DIR)
check_debug_hosts(os.environ, debug=DEBUG, allowed_hosts=ALLOWED_HOSTS)

# ─── Applications ───────────────────────────────────────────────────────────
INSTALLED_APPS = [
    'core.admin_config.AutoforyouAdminConfig',  # django.contrib.admin with the project's admin site
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'storages',

    'users',
    'vehicles',
    'pricing',
    'listings',
    'local_listings',
    'shipments',
    'integrations',
    'payments',
    'cars',
    'telegram_bot',
    'instagram',
    'messaging',
    'notifications',
    'favorites',
    'saved_searches',
    'reports',
    'services',
    'deals',
    'site_settings',
    'leads',
    'feedback',
    'task_ledger',
    'metrics',
    'content',
    'landings',
    'audit',
    # A project, not an application: included only for management commands (monitoring_test, 7.6). No models.
    'core',

    'drf_spectacular',
    'django_celery_beat',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'core.middleware.NulByteQueryMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'core.middleware.ModuleFlagMiddleware',
    'core.middleware.C2CFlagMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'core.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        # django.contrib.admin precedes the apps, so APP_DIRS alone would not let the project override it.
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'core.wsgi.application'

# ─── Database ──────────────────────────────────────────────────────────────
# DATABASE_URL not set → SQLite (local development, works without configuration).
# DATABASE_URL set → PostgreSQL (or any other provider).
# Example for Postgres: DATABASE_URL=postgres://user:pass@localhost:5432/autoforyou
_DATABASE_URL = os.environ.get('DATABASE_URL', '')
if _DATABASE_URL:
    DATABASES = {'default': dj_database_url.parse(_DATABASE_URL, conn_max_age=600, conn_health_checks=True)}
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

AUTH_USER_MODEL = 'users.CustomUser'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'uk'
TIME_ZONE = 'Europe/Kyiv'
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ─── Cache ──────────────────────────────────────────────────────────────────
# REDIS_URL not set → LocMemCache (dev, in process memory, no Redis).
# REDIS_URL set → django-redis (prod / staging).
_REDIS_URL = os.environ.get('REDIS_URL', '')
# Without timeouts a hung Redis would hang every cache call, /healthz included. Short: a request reads the cache
# several times and waits this long for each read. Celery has its own connections and settings.
REDIS_CACHE_OPTIONS = {
    'CLIENT_CLASS': 'django_redis.client.DefaultClient',
    'SOCKET_CONNECT_TIMEOUT': 1,
    'SOCKET_TIMEOUT': 1,
}
CACHES = {
    'default': (
        {
            'BACKEND': 'django_redis.cache.RedisCache',
            'LOCATION': _REDIS_URL,
            'OPTIONS': REDIS_CACHE_OPTIONS,
            'KEY_PREFIX': 'aut',
        }
        if _REDIS_URL else
        {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}
    )
}

# ─── Media files and storage (task 7.2) ───────────────────────────────────────
# STORAGES instead of DEFAULT_FILE_STORAGE/STATICFILES_STORAGE removed in Django 5.1 (01-C1).
# Without S3 variables - local; S3_BUCKET_NAME + keys - media in S3/R2, static files stay local.
from core.storage_settings import build_storage_settings  # noqa: E402

globals().update(build_storage_settings(os.environ, BASE_DIR))

# ─── Safe image upload (task 1.10, core/uploads.py) ────────────────────────────
# The type is determined by content; the file is re-saved without EXIF/GPS under a uuid name.
UPLOAD_IMAGE_MAX_SIZE_MB = int(os.environ.get('UPLOAD_IMAGE_MAX_SIZE_MB', '8'))
# Protection against decompression bombs: width × height.
UPLOAD_IMAGE_MAX_PIXELS = int(os.environ.get('UPLOAD_IMAGE_MAX_PIXELS', '25000000'))
# Only JPEG, PNG, WEBP (the service does not re-save other formats and ignores them).
UPLOAD_IMAGE_ALLOWED_FORMATS = [
    f.strip().upper() for f in os.environ.get('UPLOAD_IMAGE_ALLOWED_FORMATS', 'JPEG,PNG,WEBP').split(',')
    if f.strip()
]
UPLOAD_IMAGE_JPEG_QUALITY = int(os.environ.get('UPLOAD_IMAGE_JPEG_QUALITY', '85'))
# Profile photo, pixels: the stored square, the small copy shown next to names, and the smallest accepted side.
# The frontend holds the same minimum (frontend/lib/avatar.ts).
AVATAR_SIDE = 512
AVATAR_THUMB_SIDE = 128
AVATAR_MIN_SIDE = 200
# Hosts from which upload_lot_photos may download lot photos (and redirects). Empty - transfer is off.
# `*.example.com` - any subdomain of example.com.
LOT_PHOTO_ALLOWED_HOSTS = [
    h.strip().lower() for h in os.environ.get('LOT_PHOTO_ALLOWED_HOSTS', '').split(',') if h.strip()
]
# Private files (tracking photos): outside MEDIA_ROOT, nginx does not serve them directly.
PRIVATE_MEDIA_ROOT = os.environ.get('PRIVATE_MEDIA_ROOT', '') or os.path.join(BASE_DIR, 'private_media')
# true - serve through nginx (X-Accel-Redirect to the internal location /protected-media/).
# Lifetime of a signed S3 link to a private file, in seconds.
PRIVATE_MEDIA_URL_EXPIRE = int(os.environ.get('PRIVATE_MEDIA_URL_EXPIRE', '300'))
PRIVATE_MEDIA_USE_X_ACCEL = os.environ.get('PRIVATE_MEDIA_USE_X_ACCEL', 'false').lower() in ('true', '1', 'yes')

# ─── CORS ─────────────────────────────────────────────────────────────────────
# It used to be CORS_ALLOW_ALL_ORIGINS = DEBUG. Because of DEBUG=true in .env the backend
# in Docker sent Access-Control-Allow-Origin to any site together with
# Allow-Credentials: true - so a foreign page could call the API on behalf of a logged-in user.
# A separate flag: enable it only deliberately.
CORS_ALLOW_ALL_ORIGINS = os.environ.get('CORS_ALLOW_ALL_ORIGINS', 'false').lower() in ('true', '1', 'yes')
_cors_env = os.environ.get('CORS_ALLOWED_ORIGINS', '')
CORS_ALLOWED_ORIGINS = (
    [o.strip() for o in _cors_env.split(',') if o.strip()]
    if _cors_env
    else ['http://localhost:3000', 'http://127.0.0.1:3000']
)
# Since task 1.3 the login lives in a cookie: "all origins" + credentials would let
# any site read the user's personal data. Open CORS - only without cookies.
CORS_ALLOW_CREDENTIALS = not CORS_ALLOW_ALL_ORIGINS
# Request headers allowed in preflight: the standard django-cors-headers set + Idempotency-Key (10.13).
from corsheaders.defaults import default_headers as _default_cors_headers  # noqa: E402

CORS_ALLOW_HEADERS = (*_default_cors_headers, 'idempotency-key')

# ─── CSRF (task 1.3) ──────────────────────────────────────────────────────────
# The JWT lives in an httpOnly cookie, so requests authenticated by cookie
# are checked for CSRF (users/authentication.py). The frontend reads csrftoken from the
# cookie (GET /api/v1/auth/csrf/) and sends it in the X-CSRFToken header.
_csrf_env = os.environ.get('CSRF_TRUSTED_ORIGINS', '')
CSRF_TRUSTED_ORIGINS = (
    [o.strip() for o in _csrf_env.split(',') if o.strip()]
    if _csrf_env
    else ['http://localhost:3000', 'http://127.0.0.1:3000']
)
CSRF_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_HTTPONLY = False   # the frontend must read the token and return it in the header

# ─── JWT in cookie (task 1.3) ────────────────────────────────────────────────
# A single place for the parameters - users/cookies.py.
AUTH_COOKIE_ACCESS_NAME = os.environ.get('AUTH_COOKIE_ACCESS_NAME', 'access')
AUTH_COOKIE_REFRESH_NAME = os.environ.get('AUTH_COOKIE_REFRESH_NAME', 'refresh')
# "Session exists" marker for the frontend (not httpOnly, no token; task 1.4). The name matches exactly
# frontend/lib/session-hint.ts.
AUTH_COOKIE_HINT_NAME = 'has_session'
# "Login via SSO" marker (SSO-1): after logout the frontend goes to the Keycloak logout. The name is as in
# session-hint.ts.
AUTH_COOKIE_SSO_HINT_NAME = 'afy_sso'
AUTH_COOKIE_SECURE = os.environ.get(
    'AUTH_COOKIE_SECURE', 'false' if DEBUG else 'true',
).lower() in ('true', '1', 'yes')
AUTH_COOKIE_SAMESITE = os.environ.get('AUTH_COOKIE_SAMESITE', 'Lax')
if AUTH_COOKIE_SAMESITE not in ('Lax', 'Strict'):
    # None would disable CSRF protection at the browser level (and cookies without Secure are dropped).
    raise ImproperlyConfigured('AUTH_COOKIE_SAMESITE: only Lax or Strict is allowed.')
AUTH_COOKIE_DOMAIN = os.environ.get('AUTH_COOKIE_DOMAIN', '') or None  # empty = host-only
# The refresh cookie is sent only to the auth endpoints (refresh and logout).
AUTH_COOKIE_REFRESH_PATH = '/api/v1/auth/'
# The transitional mode of task 1.3 (tokens also in the response body) is off since task 1.4:
# the frontend lives on the cookie only. Bearer clients get tokens otherwise
# (in tests - RefreshToken.for_user).
AUTH_TOKENS_IN_BODY = False

# ─── Rate Limiting (throttling) ───────────────────────────────────────────────
# Defaults are overridable via env. Expensive external APIs (Opendatabot, NHTSA) - 10/hour.
_THROTTLE_ANON = os.environ.get('THROTTLE_ANON_RATE', '60/hour')
_THROTTLE_USER = os.environ.get('THROTTLE_USER_RATE', '300/hour')
_THROTTLE_EXPENSIVE = os.environ.get('THROTTLE_EXPENSIVE_RATE', '10/hour')

# ─── Brute-force protection of login (task 1.5) ───────────────────────────────
# 12.4: shared secret of the Next.js server (SSR) for the backend; >= 32 chars or the exemption is off.
# Never log or expose it. Empty = no exemption.
INTERNAL_SSR_KEY = os.environ.get('INTERNAL_SSR_KEY', '').strip()
# How many proxies stand in front of Django: DRF takes the client IP from XFF from the end.
# 0 - dev without a proxy (REMOTE_ADDR); 1 - behind nginx from docker-compose, including Cloudflare/LB:
# nginx real_ip has already set the client IP, and XFF is overwritten (not appended). Do not set 2.
NUM_PROXIES_COUNT = int(os.environ.get('NUM_PROXIES', '0'))
LOGIN_MAX_FAILURES = int(os.environ.get('LOGIN_MAX_FAILURES', '5'))
LOGIN_FAILURE_WINDOW_MINUTES = int(os.environ.get('LOGIN_FAILURE_WINDOW_MINUTES', '15'))
LOGIN_LOCKOUT_MINUTES = int(os.environ.get('LOGIN_LOCKOUT_MINUTES', '15'))

# ─── Module flags (task 2.8) ───────────────────────────────────────────────
# Frozen until the corresponding tasks are unfrozen (2.9, 2.10, 2.11, 3.3). Read only via
# core.modules.module_enabled.
LOTS_ENABLED = os.environ.get('LOTS_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
B2B_ENABLED = os.environ.get('B2B_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
DEALERS_ENABLED = os.environ.get('DEALERS_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
SHIPMENTS_ENABLED = os.environ.get('SHIPMENTS_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
# 9.63: directory of masters. Enable once there are checked masters to show.
SERVICES_ENABLED = os.environ.get('SERVICES_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
# 9.70: feed of clients' requests to masters; works only together with SERVICES_ENABLED.
SERVICE_FEED_ENABLED = os.environ.get('SERVICE_FEED_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
# 9.74: photos a client adds to a request of the feed; works only together with SERVICE_FEED_ENABLED.
SERVICE_FEED_PHOTOS_ENABLED = os.environ.get('SERVICE_FEED_PHOTOS_ENABLED', 'false').strip().lower() in (
    'true', '1', 'yes')
# 9.74: before/after cards on a master's page; works only together with SERVICES_ENABLED.
SERVICE_WORKS_ENABLED = os.environ.get('SERVICE_WORKS_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
# 9.74: a simple booking calendar of a master; works only together with SERVICES_ENABLED.
SERVICE_BOOKING_ENABLED = os.environ.get('SERVICE_BOOKING_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
# 9.71: dialogs without an ad, from a master's or a seller's public page; needs the C2C section open.
DIRECT_MESSAGES_ENABLED = os.environ.get('DIRECT_MESSAGES_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
# 4.12: block «buy ready or import a similar one» on a private ad. Enable once the analog prices are filled in.
BUY_VS_IMPORT_ENABLED = os.environ.get('BUY_VS_IMPORT_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
# Task 3.2a: paid VIN reports and registries (carVertical, Opendatabot) are frozen; the NHTSA decoder is not
# closed by a flag.
VIN_REPORTS_ENABLED = os.environ.get('VIN_REPORTS_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
# 9.62: registrations of a car by the open MVS register (data.gov.ua): the block on an ad and the weekly import.
# 9.22: ads of a verified dealer follow a CSV file at the address the dealer gives.
DEALER_FEED_ENABLED = os.environ.get('DEALER_FEED_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
# 9.46: one public page is read at the request of its owner. Off until the lawyer has answered (task 9.46).
LINK_IMPORT_ENABLED = os.environ.get('LINK_IMPORT_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
MVS_REGISTRY_ENABLED = os.environ.get('MVS_REGISTRY_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
MVS_REGISTRY_MAX_ARCHIVE_MB = int(os.environ.get('MVS_REGISTRY_MAX_ARCHIVE_MB', '300'))
MVS_REGISTRY_MAX_UNPACKED_MB = int(os.environ.get('MVS_REGISTRY_MAX_UNPACKED_MB', '3000'))
MVS_REGISTRY_DOWNLOAD_SECONDS = int(os.environ.get('MVS_REGISTRY_DOWNLOAD_SECONDS', '900'))
# Q7: legacy cars (/api/calculate/, /api/list/). The cars/ code does not change; the routes are switched off
# by not including them.
LEGACY_CARS_API_ENABLED = os.environ.get('LEGACY_CARS_API_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')

# ─── C2C section «Оголошення по Україні» and payments (task 6.7) ──────────────
# Read only via core.c2c (c2c_enabled, c2c_public_posting_enabled, payments_enabled).
# C2C_ENABLED: the section is visible (false = 404 on all C2C routes; the frontend shows "Soon").
# C2C_PUBLIC_POSTING_ENABLED: posting is open to everyone (false = "seeding": staff enters the listings).
# PAYMENTS_ENABLED: creation of payments (promote, checkout); the LiqPay callback does not depend on it.
C2C_ENABLED = os.environ.get('C2C_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
C2C_PUBLIC_POSTING_ENABLED = os.environ.get('C2C_PUBLIC_POSTING_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
PAYMENTS_ENABLED = os.environ.get('PAYMENTS_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
# 9.36: flags of sections also look up the pauses set in the admin (core/switches.py). Off only in tests.
SECTION_PAUSES_ACTIVE = True

# ─── Email confirmation and anti-bot (task 1.6) ──────────────────────────────
_TRUE = ('true', '1', 'yes')
EMAIL_VERIFY_TTL_HOURS = int(os.environ.get('EMAIL_VERIFY_TTL_HOURS', '48'))
# Lifetime of the password reset link (seconds); it is read by Django's default_token_generator (task 1.7).
PASSWORD_RESET_TIMEOUT = int(os.environ.get('PASSWORD_RESET_TIMEOUT', '3600'))
# 9.15: how long the links of an email change work (minutes).
EMAIL_CHANGE_TTL_MINUTES = int(os.environ.get('EMAIL_CHANGE_TTL_MINUTES', '60'))
# 9.15: how long the previous address can undo a confirmed change and stays reserved (days).
EMAIL_CHANGE_UNDO_DAYS = int(os.environ.get('EMAIL_CHANGE_UNDO_DAYS', '7'))
# 9.15: from this day (UTC) a JWT without a session id is refused: it is in no list and cannot be ended
# one by one. Set it to the release date of 9.15 plus JWT_REFRESH_DAYS.
SID_REQUIRED_FROM = date.fromisoformat(os.environ.get('SID_REQUIRED_FROM') or '2027-01-15')
# false - restrictions before email confirmation are off (IsEmailVerified lets everyone through).
EMAIL_VERIFICATION_REQUIRED = os.environ.get('EMAIL_VERIFICATION_REQUIRED', 'true').lower() in _TRUE
# turnstile | honeypot | off. off is allowed only with DEBUG=True and in tests (system check).
# The honeypot always works (except off); Turnstile is added on top when a secret is set.
CAPTCHA_PROVIDER = os.environ.get('CAPTCHA_PROVIDER', 'honeypot').strip().lower()
TURNSTILE_SITE_KEY = os.environ.get('TURNSTILE_SITE_KEY', '')
TURNSTILE_SECRET_KEY = os.environ.get('TURNSTILE_SECRET_KEY', '')
# Lifetime of the one-time form_token (honeypot), seconds.
CAPTCHA_FORM_TOKEN_MAX_AGE = int(os.environ.get('CAPTCHA_FORM_TOKEN_MAX_AGE', '3600'))
# Minimum seconds between issuing the form and submitting it (honeypot mode without Turnstile).
CAPTCHA_MIN_FILL_SECONDS = int(os.environ.get('CAPTCHA_MIN_FILL_SECONDS', '3'))
# Login: CAPTCHA after N failures (Q2); CAPTCHA_ON_LOGIN=true - always require it.
CAPTCHA_LOGIN_AFTER_FAILURES = int(os.environ.get('CAPTCHA_LOGIN_AFTER_FAILURES', '3'))
CAPTCHA_ON_LOGIN = os.environ.get('CAPTCHA_ON_LOGIN', 'false').lower() in _TRUE
IS_TESTING = _TESTING
# 9.96: after the password the admin also asks for a one-time code sent to the account's email.
ADMIN_EMAIL_CODE_ENABLED = os.environ.get('ADMIN_EMAIL_CODE_ENABLED', 'false').strip().lower() in _TRUE

# ─── Login via SSO: Keycloak, AD accounts (task SSO-1) ──────────────────────
# Keycloak answers "who are you"; roles, bans and deletion stay here. false - no oidc/ routes (404), no
# button.
OIDC_ENABLED = os.environ.get('OIDC_ENABLED', 'false').strip().lower() in _TRUE
OIDC_CLIENT_ID = os.environ.get('OIDC_CLIENT_ID', '')
OIDC_CLIENT_SECRET = os.environ.get('OIDC_CLIENT_SECRET', '')
# The realm URL the browser sees (auth, logout), and the one the backend sees (token, certs).
OIDC_BROWSER_URL = os.environ.get('OIDC_BROWSER_URL', '').rstrip('/')
OIDC_BACKEND_URL = os.environ.get('OIDC_BACKEND_URL', '').rstrip('/') or OIDC_BROWSER_URL
# The iss of id_token is checked against it. With Keycloak KC_HOSTNAME this is the browser realm URL.
OIDC_ISSUER = os.environ.get('OIDC_ISSUER', '').rstrip('/') or OIDC_BROWSER_URL
OIDC_REDIRECT_URI = os.environ.get('OIDC_REDIRECT_URI', '')
OIDC_POST_LOGOUT_REDIRECT_URI = os.environ.get('OIDC_POST_LOGOUT_REDIRECT_URI', '')
# false: no account with this email - refusal (consents are written only at registration).
OIDC_CREATE_USERS = os.environ.get('OIDC_CREATE_USERS', 'false').strip().lower() in _TRUE
if OIDC_CREATE_USERS:
    raise ImproperlyConfigured('OIDC_CREATE_USERS=true is not implemented: a consent screen is needed (separate task).')
if OIDC_ENABLED:
    _oidc_missing = [name for name in ('OIDC_CLIENT_ID', 'OIDC_CLIENT_SECRET', 'OIDC_BROWSER_URL', 'OIDC_REDIRECT_URI')
                     if not globals()[name]]
    if _oidc_missing:
        raise ImproperlyConfigured(f'OIDC_ENABLED=true, but not set: {", ".join(_oidc_missing)}')

# ─── Sign-in through Google and Telegram (9.68) ──────────────────────────────
# Off by default: the routes answer 404 and the site shows no button.
# The redirect address is SITE_URL + /api/v1/auth/external/<google|telegram>/callback/.
GOOGLE_LOGIN_ENABLED = os.environ.get('GOOGLE_LOGIN_ENABLED', 'false').strip().lower() in _TRUE
GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '')
GOOGLE_CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET', '')
TELEGRAM_LOGIN_ENABLED = os.environ.get('TELEGRAM_LOGIN_ENABLED', 'false').strip().lower() in _TRUE
# Client ID and Secret from @BotFather (bot -> Login Widget); not the bot token.
TELEGRAM_LOGIN_CLIENT_ID = os.environ.get('TELEGRAM_LOGIN_CLIENT_ID', '')
TELEGRAM_LOGIN_CLIENT_SECRET = os.environ.get('TELEGRAM_LOGIN_CLIENT_SECRET', '')
for _flag_name, _required in (
    ('GOOGLE_LOGIN_ENABLED', ('GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET')),
    ('TELEGRAM_LOGIN_ENABLED', ('TELEGRAM_LOGIN_CLIENT_ID', 'TELEGRAM_LOGIN_CLIENT_SECRET')),
):
    _missing = [name for name in _required if not globals()[name]]
    if globals()[_flag_name] and _missing:
        raise ImproperlyConfigured(f'{_flag_name}=true, but not set: {", ".join(_missing)}')

# ─── DRF ──────────────────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        # Bearer header, then the httpOnly access cookie (with CSRF check).
        'users.authentication.CookieJWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_RENDERER_CLASSES': (
        'rest_framework.renderers.JSONRenderer',
    ),
    'DEFAULT_THROTTLE_CLASSES': [
        # 12.4: same classes as DRF's, but a request with the internal SSR key skips the shared per-IP counters.
        'core.throttles.InternalSsrAnonRateThrottle',
        'core.throttles.InternalSsrUserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': _THROTTLE_ANON,
        'user': _THROTTLE_USER,
        'expensive': _THROTTLE_EXPENSIVE,
        # What pages ask for by themselves (core.throttles.PageDataMixin): reference lists, unread counters, polling.
        'page_data': os.environ.get('THROTTLE_PAGE_DATA_RATE', '120/min'),
        # 9.61: NHTSA recalls load on every listing page (answers are cached for a day), so not in `expensive`.
        'recalls': os.environ.get('THROTTLE_RECALLS_RATE', '120/hour'),
        # 9.86: a page asks up to three times while a worker looks the model up.
        'safety_rating': os.environ.get('THROTTLE_SAFETY_RATING_RATE', '300/hour'),
        # 9.62: loads with every ad page, like recalls.
        'mvs_registry': os.environ.get('THROTTLE_MVS_REGISTRY_RATE', '120/hour'),
        'mvs_registry_operations': os.environ.get('THROTTLE_MVS_REGISTRY_OPERATIONS_RATE', '30/hour'),
        'lot_import': os.environ.get('THROTTLE_LOT_IMPORT_RATE', '60/hour'),
        'messages': os.environ.get('THROTTLE_MESSAGES_RATE', '30/hour'),
        # Replies in an existing dialog (4.7, 06-S6): a separate limit from starting dialogs.
        'messages_reply': os.environ.get('THROTTLE_MESSAGES_REPLY_RATE', '120/hour'),
        'message_photos': os.environ.get('THROTTLE_MESSAGE_PHOTOS_RATE', '30/hour'),
        'message_photos_day': os.environ.get('THROTTLE_MESSAGE_PHOTOS_DAY_RATE', '60/day'),
        'message_photo_views': os.environ.get('THROTTLE_MESSAGE_PHOTO_VIEWS_RATE', '1200/hour'),
        # 9.14: blocking and unblocking in a dialog, apart from the message limits.
        'blocks': os.environ.get('THROTTLE_BLOCKS_RATE', '30/hour'),
        'contact': os.environ.get('THROTTLE_CONTACT_RATE', '20/hour'),
        # 9.63: requests to masters per account (with the captcha, like leads).
        'service_request': os.environ.get('THROTTLE_SERVICE_REQUEST_RATE', '5/hour'),
        # 9.70: answers of a master to requests of the feed, per account.
        'service_offer': os.environ.get('THROTTLE_SERVICE_OFFER_RATE', '30/hour'),
        # 9.74: times a client proposes to masters, per account.
        'service_booking': os.environ.get('THROTTLE_SERVICE_BOOKING_RATE', '20/hour'),
        # 4.5a (05-S6): daily limit on phone reveals per account, in addition to the hourly one.
        'contact_daily': os.environ.get('THROTTLE_CONTACT_DAILY_RATE', '60/day'),
        # 4.5a (F3.2, N-33): phone reveals to a guest per day; key - HMAC of the IP (local_listings/throttles.py).
        'contact_guest': os.environ.get('THROTTLE_CONTACT_GUEST_DAILY_RATE', '10/day'),
        # 4.13 (B8): complaints about an account per hour - so the moderation queue cannot be clogged.
        'reports': os.environ.get('THROTTLE_REPORTS_RATE', '10/hour'),
        # 9.26: complaints about a person, apart from complaints about ads.
        'user_reports': os.environ.get('THROTTLE_USER_REPORTS_RATE', '5/hour'),
        # 8.5 (B7.2): new listings per account (staff is not limited). VERIFY the values with the owner.
        'listing_create': os.environ.get('THROTTLE_LISTING_CREATE_RATE', '5/hour'),
        'listing_create_daily': os.environ.get('THROTTLE_LISTING_CREATE_DAILY_RATE', '20/day'),
        # 9.22: checking and importing a CSV file of a verified dealer
        'listing_import': os.environ.get('THROTTLE_LISTING_IMPORT_RATE', '20/hour'),
        # 9.22: «Оновити зараз» (update now); every run is a request to a server of the dealer's choice
        'listing_feed_run': os.environ.get('THROTTLE_LISTING_FEED_RUN_RATE', '6/hour'),
        # 9.46: every reading of a link, and every photo of it, is a request to an address the dealer named
        'link_import': os.environ.get('THROTTLE_LINK_IMPORT_RATE', '30/hour'),
        'link_import_photo': os.environ.get('THROTTLE_LINK_IMPORT_PHOTO_RATE', '300/hour'),
        # 9.19: for partner and package dealers instead of the two submission rates and of `uploads`
        'listing_create_dealer': os.environ.get('THROTTLE_LISTING_CREATE_DEALER_RATE', '400/day'),
        'uploads_dealer': os.environ.get('THROTTLE_UPLOADS_DEALER_RATE', '300/hour'),
        # 8.2: search of localities (autocomplete, guest and logged-in user; per IP/user).
        'city_search': os.environ.get('THROTTLE_CITY_SEARCH_RATE', '120/min'),
        'listing_view': os.environ.get('THROTTLE_LISTING_VIEW_RATE', '60/min'),
        # Photo upload (task 1.10): every request means decoding and re-saving the pictures.
        'uploads': os.environ.get('THROTTLE_UPLOADS_RATE', '150/hour'),
        'login': os.environ.get('THROTTLE_LOGIN_RATE', '10/min'),
        # 15: mobile operators put many subscribers behind one address (CGNAT), and refused attempts count too.
        'lead': os.environ.get('THROTTLE_LEAD_RATE', '15/hour'),
        # 9.37: messages from the contact form, on IP (account when signed in).
        'feedback': os.environ.get('THROTTLE_FEEDBACK_RATE', '5/hour'),
        # 10.14: «надіслати собі розрахунок» (send the calculation to yourself), per IP;
        # a recipient also has THROTTLE_PASSWORD_RESET_EMAIL_RATE.
        'calculation_email': os.environ.get('THROTTLE_CALCULATION_EMAIL_RATE', '5/hour'),
        'lead_export': os.environ.get('THROTTLE_LEAD_EXPORT_RATE', '10/hour'),
        # 9.23: notes, reminders and hand-overs in the broker cabinet, per account.
        'lead_crm': os.environ.get('THROTTLE_LEAD_CRM_RATE', '200/hour'),
        'register': os.environ.get('THROTTLE_REGISTER_RATE', '5/hour'),
        'refresh': os.environ.get('THROTTLE_REFRESH_RATE', '30/min'),
        'verify_resend': os.environ.get('THROTTLE_VERIFY_RESEND_RATE', '3/hour'),
        'password_reset': os.environ.get('THROTTLE_PASSWORD_RESET_RATE', '5/hour'),
        # 9.15: links from the letters of an email change (confirm, cancel, undo), on IP even when signed in.
        'email_link': os.environ.get('THROTTLE_EMAIL_LINK_RATE', '30/hour'),
        # D4 (1.17): reset / «вже є акаунт» emails per address (key - HMAC of the address, users/throttles.py).
        'password_reset_email': os.environ.get('THROTTLE_PASSWORD_RESET_EMAIL_RATE', '3/hour'),
        # Export "My data" (1.8): a heavy request over all the user's tables.
        'data_export': os.environ.get('THROTTLE_DATA_EXPORT_RATE', '5/day'),
        # Frontend error reports (7.6), per IP: keeps monitoring from being flooded with junk.
        'client_errors': os.environ.get('THROTTLE_CLIENT_ERRORS_RATE', '20/hour'),
        # Calculator (2.6, 02-S2): every calculation writes a Calculation.
        'calculator': os.environ.get('THROTTLE_CALCULATOR_RATE', '30/hour'),
        # 9.24: viewing a shared calculation, on IP; its own counter, so it does not eat the `anon` one.
        'shared_calculation': os.environ.get('THROTTLE_SHARED_CALCULATION_RATE', '60/min'),
        # 4.12: import estimate on a private ad; a cache miss writes a Calculation.
        'import_estimate': os.environ.get('THROTTLE_IMPORT_ESTIMATE_RATE', '120/hour'),
        # Client counters (8.7): a public endpoint without personal data, per IP.
        # Form config with a one-time token: every page with a form asks for it, so not in `anon` (13.15).
        'auth_config': os.environ.get('THROTTLE_AUTH_CONFIG_RATE', '60/min'),
        'metrics_event': os.environ.get('THROTTLE_METRICS_EVENT_RATE', '60/min'),
        # Issuing a Telegram binding link (5.4): every call writes a token to the DB.
        'telegram_link': os.environ.get('THROTTLE_TELEGRAM_LINK_RATE', '10/hour'),
        # Unsubscribe by one link (4.9): a public endpoint without login, per IP.
        'unsubscribe': os.environ.get('THROTTLE_UNSUBSCRIBE_RATE', '30/hour'),
        # 5.6: Meta downloads the ad photo by a signed link, on IP.
        'instagram_photo': os.environ.get('THROTTLE_INSTAGRAM_PHOTO_RATE', '120/hour'),
    },
    'NUM_PROXIES': NUM_PROXIES_COUNT,
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}

# 9.58: one flag for the e2e stack instead of a set of THROTTLE_*_RATE; works only with E2E_SEED_ALLOWED=true.
# E2E_RELAX_THROTTLES_REQUESTED is needed by launch_check: in production the flag must not be on even "idle".
from core.throttle_relax import relax_rates, relax_requested  # noqa: E402

E2E_RELAX_THROTTLES_REQUESTED = relax_requested(os.environ)
REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'], E2E_RELAX_THROTTLES = relax_rates(
    REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'], os.environ)

# 01-S15: schema and Swagger/Redoc in production only for the admin role; API_DOCS_PUBLIC=true opens them to
# everyone.
API_DOCS_PUBLIC = os.environ.get('API_DOCS_PUBLIC', 'false').lower() in ('true', '1', 'yes')
SPECTACULAR_SETTINGS = {
    'SERVE_PERMISSIONS': (
        ['rest_framework.permissions.AllowAny'] if API_DOCS_PUBLIC else ['users.permissions.IsAdminRole']
    ),
    'ENUM_NAME_OVERRIDES': {
        # Master profiles and dealer pages (9.21) have the same moderation statuses: one component, the old name.
        'MyProfileStatusEnum': 'services.models.ProStatus',
        'VehicleFuelTypeEnum': ['petrol', 'diesel', 'electric', 'hybrid'],
        'LocalListingFuelTypeEnum': ['petrol', 'diesel', 'electric', 'hybrid', 'gas'],
        'CustomsExciseFuelTypeEnum': ['petrol', 'diesel', 'electric', 'hybrid', 'phev'],
        'VehicleSourceAuctionEnum': ['copart', 'iaai', 'other'],
        'CarStatusEnum': ['IN_USA', 'IN_TRANSIT', 'IN_UKRAINE'],
        'ListingStatusEnum': ['in_transit', 'in_stock', 'sold'],
        'ListingChannelEnum': ['retail', 'wholesale'],
        # Dotted path: TextChoices have labels, and a hash of the value list with them would not match.
        'LeadStatusEnum': 'leads.models.LeadStatus',
        'LeadSourceEnum': 'leads.models.LeadSource',
        'SourceEnum': ['manual', 'apify'],
        'ListingCurrencyEnum': ['USD', 'UAH', 'EUR'],
        'ShipmentStatusEnum': [
            'at_us_warehouse', 'loading', 'in_ocean',
            'at_eu_port', 'on_truck_to_ua', 'cleared', 'delivered',
        ],
        'LocalListingStatusEnum': [
            'draft', 'active', 'pending', 'rejected', 'expired', 'sold', 'hidden',
        ],
        'DealStatusEnum': ['proposed', 'confirmed', 'cancelled'],
        'PromotionTariffTypeEnum': ['renew', 'bump', 'top'],
        'ReportStatusEnum': ['new', 'reviewed', 'dismissed'],
        'PaymentStatusEnum': ['pending', 'completed', 'failed', 'reversed'],
        'DealerApplicationStatusEnum': ['pending', 'approved', 'rejected'],
        'NotificationTypeEnum': [
            'new_message', 'listing_approved', 'listing_rejected', 'listing_expiring',
            'saved_search_match', 'deal_proposed', 'deal_confirmed', 'deal_cancelled',
            'review_received',
        ],
        'UserRoleEnum': ['buyer', 'dealer', 'broker', 'moderator', 'admin'],
    },
    'ENUM_GENERATE_CHOICE_DESCRIPTION': False,
    'TITLE': 'AUTOforYOU API',
    'DESCRIPTION': (
        'Marketplace for car resellers: import of damaged cars from US auctions (Copart/IAAI), a calculator of the '
        'full price in Ukraine, a catalogue of ads.\n\n'
        '**Authentication**: `POST /api/v1/auth/token/` sets the httpOnly cookies `access` and `refresh`. '
        'In a browser: the `access` cookie and the `X-CSRFToken` header for unsafe methods '
        '(the token is in the `csrftoken` cookie, set by `GET /api/v1/auth/csrf/`). '
        'For API clients: the `Authorization: Bearer <access>` header, no CSRF.\n\n'
        '⚠ **Test tariffs**: every calculation is a demonstration until the real rates are entered.'
    ),
    'VERSION': '2.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
    'TAGS': [
        {'name': 'auth', 'description': 'Registration and JWT authentication'},
        {'name': 'me', 'description': 'Account (saved calculations, partners, containers)'},
        {'name': 'vehicles', 'description': 'Vehicle catalogue and VIN reports'},
        {'name': 'pricing', 'description': 'Full import cost calculator and tariffs'},
        {'name': 'listings', 'description': 'Marketplace listings'},
        {'name': 'shipments', 'description': 'Container logistics'},
        {'name': 'b2b', 'description': 'B2B wholesale board (verified dealers only)'},
        {'name': 'payments', 'description': 'LiqPay payments (checkout and webhook)'},
        {'name': 'lots', 'description': 'Import of auction lots (admin only)'},
        {'name': 'local', 'description': 'C2C: ads of private sellers in Ukraine'},
        {'name': 'legacy', 'description': 'Deprecated endpoints'},
    ],
}

# ─── LiqPay payment gateway ───────────────────────────────────────────────────
LIQPAY_PUBLIC_KEY = os.environ.get('LIQPAY_PUBLIC_KEY', '')
LIQPAY_PRIVATE_KEY = os.environ.get('LIQPAY_PRIVATE_KEY', '')
# 1.15 (F6): default false. The callback status "sandbox" counts as a payment only with LIQPAY_SANDBOX=true,
# so a forgotten variable in production does not open a payment with a test card. Set true explicitly for test
# keys.
LIQPAY_SANDBOX = os.environ.get('LIQPAY_SANDBOX', 'false').strip().lower() in ('true', '1', 'yes')
# 4.1: fiscalization extension point (PRRO). Only 'off' exists today; see payments/fiscal.py.
FISCAL_MODE = os.environ.get('FISCAL_MODE', 'off').strip().lower() or 'off'
# 1.15 (F2): the old common checkout (amount and purpose from the client) is closed; enable only after
# server-side prices.
PAYMENTS_LEGACY_CHECKOUT_ENABLED = os.environ.get(
    'PAYMENTS_LEGACY_CHECKOUT_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')

# ─── Auction fees ────────────────────────────────────────────────────────
AUCTION_DEFAULT_MEMBER_TYPE = os.environ.get('AUCTION_DEFAULT_MEMBER_TYPE', 'broker')
# Anonymous calculations older than N days are deleted by pricing.tasks.purge_anonymous_calculations (2.6,
# 02-S2).
ANON_CALCULATION_TTL_DAYS = int(os.environ.get('ANON_CALCULATION_TTL_DAYS', '30'))

# ─── Anti-spam ────────────────────────────────────────────────────────────────
# 'soft' = flag listings for review, warn in message response (default)
# 'hard' = block listing creation, refuse to send message
# 'off'  = detection disabled
ANTISPAM_MODE = os.environ.get('ANTISPAM_MODE', 'soft').strip().lower()

# ─── Seller ratings ───────────────────────────────────────────────────────
# Number of confirmed deals needed for the «Перевірений продавець» badge
SELLER_BADGE_THRESHOLD = int(os.environ.get('SELLER_BADGE_THRESHOLD', '3'))

# ─── C2C: local listings ─────────────────────────────────────────────────────
# Maximum number of active listings per account.
LOCAL_LISTING_MAX_ACTIVE = int(os.environ.get('LOCAL_LISTING_MAX_ACTIVE', '10'))
# Photos: maximum number per listing and file size
LOCAL_LISTING_MAX_PHOTOS = int(os.environ.get('LOCAL_LISTING_MAX_PHOTOS', '15'))
# Empty - the general UPLOAD_IMAGE_MAX_SIZE_MB (task 1.10).
LOCAL_LISTING_PHOTO_MAX_SIZE_MB = int(os.environ.get('LOCAL_LISTING_PHOTO_MAX_SIZE_MB', '') or 0) or None
# 9.22: limits of one CSV file of a verified dealer
LOCAL_LISTING_CSV_MAX_SIZE_MB = int(os.environ.get('LOCAL_LISTING_CSV_MAX_SIZE_MB', '1'))
LOCAL_LISTING_CSV_MAX_ROWS = int(os.environ.get('LOCAL_LISTING_CSV_MAX_ROWS', '200'))
# Unsubmitted drafts one owner may keep; 0 = no limit.
LOCAL_LISTING_MAX_DRAFTS = int(os.environ.get('LOCAL_LISTING_MAX_DRAFTS', '300'))
# 9.22: limits of the file at a dealer's address, and how many failures in a row pause it.
DEALER_FEED_MAX_SIZE_MB = int(os.environ.get('DEALER_FEED_MAX_SIZE_MB', '2'))
DEALER_FEED_MAX_ROWS = int(os.environ.get('DEALER_FEED_MAX_ROWS', '500'))
DEALER_FEED_MAX_FAILURES = max(1, int(os.environ.get('DEALER_FEED_MAX_FAILURES', '3')))
# 9.19: drafts taken by one «submit all ready» request.
LOCAL_LISTING_SUBMIT_BATCH = max(1, int(os.environ.get('LOCAL_LISTING_SUBMIT_BATCH', '50')))
# 4.3a: lifetime from moderator approval and free extension period (one value, owner's decision: 60).
LOCAL_LISTING_EXPIRY_DAYS = int(os.environ.get('LOCAL_LISTING_EXPIRY_DAYS', '60'))
# How many times it can be extended for free (0 - no limit).
LISTING_FREE_RENEWALS = int(os.environ.get('LISTING_FREE_RENEWALS', '0'))
# Default values for site settings (the admin «Налаштування сайту» overrides them):
# how many days before the end to remind, whether to remind on the last day, how many days after a sale to set
# noindex.
LOCAL_LISTING_EXPIRY_WARN_DAYS = int(os.environ.get('LOCAL_LISTING_EXPIRY_WARN_DAYS', '3'))
LISTING_EXPIRY_REMIND_ON_DAY = os.environ.get('LISTING_EXPIRY_REMIND_ON_DAY', 'true').strip().lower() in ('true', '1', 'yes')
LOCAL_LISTING_SOLD_NOINDEX_DAYS = int(os.environ.get('LOCAL_LISTING_SOLD_NOINDEX_DAYS', '90'))
# 9.7: how long after a price cut an ad keeps the "price reduced" badge; 0 turns the badge off.
LOCAL_LISTING_PRICE_DROP_DAYS = int(os.environ.get('LOCAL_LISTING_PRICE_DROP_DAYS', '14'))
# Smallest cut, in percent of the lowest earlier public price, that earns the badge; 0 - any cut.
LOCAL_LISTING_PRICE_DROP_MIN_PERCENT = int(os.environ.get('LOCAL_LISTING_PRICE_DROP_MIN_PERCENT', '3'))
# How many of the latest public prices the ad page gets.
LOCAL_LISTING_PRICE_HISTORY_ROWS = int(os.environ.get('LOCAL_LISTING_PRICE_HISTORY_ROWS', '10'))
# 8.5 (B5.1): description length; a post in the channel (5.2) - up to 4096 characters together with the title
# and link.
# 8.8: listing views from these user agents (lower-case substrings) are not counted.
LISTING_VIEW_BOT_UA_PATTERNS = ('bot', 'crawler', 'spider', 'headless', 'preview', 'curl', 'python-requests')
# 10.35: notice about the tax on a sale (the 183 days rule) in the listing form. The wording is the lawyer's;
# nothing is shown while it is empty.
LOCAL_LISTING_SALE_NOTICE = os.environ.get('LOCAL_LISTING_SALE_NOTICE', '').strip()
# 4.11: show the whole VIN publicly. Off - only the last 6 characters (against cloned listings).
LISTING_SHOW_VIN = os.environ.get('LISTING_SHOW_VIN', 'false').strip().lower() == 'true'
# 8.3: a sanity bound for the mileage in a listing, km.
LOCAL_LISTING_MILEAGE_MAX = int(os.environ.get('LOCAL_LISTING_MILEAGE_MAX', '2000000'))  # VERIFY
LOCAL_LISTING_DESCRIPTION_MAX = int(os.environ.get('LOCAL_LISTING_DESCRIPTION_MAX', '3000'))  # VERIFY
# 8.4: minimum photos for approval (0 - no minimum), maximum side of photos and thumbnails, px.
# 10.30: after how many days to delete photos of rejected and sold listings
LOCAL_LISTING_PHOTO_PURGE_DAYS = int(os.environ.get('LOCAL_LISTING_PHOTO_PURGE_DAYS', '30'))
LOCAL_LISTING_MIN_PHOTOS = int(os.environ.get('LOCAL_LISTING_MIN_PHOTOS', '1'))
LOCAL_LISTING_PHOTO_MAX_SIDE = int(os.environ.get('LOCAL_LISTING_PHOTO_MAX_SIDE', '1920'))
LOCAL_LISTING_THUMB_MAX_SIDE = int(os.environ.get('LOCAL_LISTING_THUMB_MAX_SIDE', '480'))
# 9.14: photos of one chat message; size, formats and sides are those of the ad photos.
MESSAGE_MAX_PHOTOS = int(os.environ.get('MESSAGE_MAX_PHOTOS', '5'))
# All photos of one message together; keep it below NGINX_MAX_BODY_SIZE (20 MB), or nginx answers 413 itself.
MESSAGE_PHOTOS_MAX_TOTAL_MB = int(os.environ.get('MESSAGE_PHOTOS_MAX_TOTAL_MB', '18'))
# Localities (8.2): path to the KATOTTG register CSV (empty - import on start is skipped),
# minimum characters and maximum search suggestions (the frontend takes them from /local/config/).
KATOTTG_FILE = os.environ.get('KATOTTG_FILE', '').strip()
CITY_SEARCH_MIN_CHARS = int(os.environ.get('CITY_SEARCH_MIN_CHARS', '2'))
CITY_SEARCH_LIMIT = int(os.environ.get('CITY_SEARCH_LIMIT', '20'))

# 8.1: make/model catalogue. The file is the owner's data (none is shipped); empty - nothing is imported.
VEHICLE_CATALOG_FILE = os.environ.get('VEHICLE_CATALOG_FILE', '')
LOCAL_MAKES_CACHE_SECONDS = int(os.environ.get('LOCAL_MAKES_CACHE_SECONDS', '300'))
# 9.9: a make / model / city page with fewer active ads is shown, but with noindex and outside the sitemap.
LOCAL_HUB_MIN_ADS = 3
# 4.10: a listing is posted only with a phone confirmed via Telegram (staff is not blocked).
PHONE_VERIFICATION_REQUIRED = os.environ.get('PHONE_VERIFICATION_REQUIRED', 'true').strip().lower() in ('true', '1', 'yes')
# 4.10: SMS phone confirmation - a "Growth" stage; for now any call of SmsVerifier -> NotConfigured.
SMS_VERIFY_ENABLED = os.environ.get('SMS_VERIFY_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
# Length of the complaint comment (4.13, B8).
REPORT_COMMENT_MAX_LENGTH = int(os.environ.get('REPORT_COMMENT_MAX_LENGTH', '1000'))
# 9.26: from this many different people the moderator sees a mark next to the complaint; nothing happens by itself.
USER_REPORT_ATTENTION_THRESHOLD = max(2, int(os.environ.get('USER_REPORT_ATTENTION_THRESHOLD', '3') or 3))

# 9.26: stricter limits for a new account (users/new_account.py), per rolling 24 hours. 0 switches a limit off,
# NEW_ACCOUNT_DAYS=0 switches all of them off. An approved ad or a confirmed deal lifts them earlier.
NEW_ACCOUNT_DAYS = max(0, int(os.environ.get('NEW_ACCOUNT_DAYS', '7') or 7))
NEW_ACCOUNT_DIALOGS_PER_DAY = max(0, int(os.environ.get('NEW_ACCOUNT_DIALOGS_PER_DAY', '15') or 15))
NEW_ACCOUNT_SAME_TEXT_RECIPIENTS = max(0, int(os.environ.get('NEW_ACCOUNT_SAME_TEXT_RECIPIENTS', '10') or 10))
NEW_ACCOUNT_ADS_PER_DAY = max(0, int(os.environ.get('NEW_ACCOUNT_ADS_PER_DAY', '3') or 3))
# 9.71: direct dialogs a user starts per rolling 24 hours (lower for a new account) and the messages the first
# writer may send before an answer. 0 switches a limit off.
DIRECT_DIALOGS_PER_DAY = max(0, int(os.environ.get('DIRECT_DIALOGS_PER_DAY', '20') or 20))
NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY = max(0, int(os.environ.get('NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY', '5') or 5))
DIRECT_UNANSWERED_MESSAGES = max(0, int(os.environ.get('DIRECT_UNANSWERED_MESSAGES', '3') or 3))
if E2E_RELAX_THROTTLES:  # 9.26: the whole Playwright run writes and posts from a few accounts made minutes ago
    NEW_ACCOUNT_DAYS = 0

# Reveal log (4.5a, 05-S6, N-33). A guest's IP is stored only as an HMAC with this salt;
# empty salt - the guest gets 503 without the number, launch_check complains. Not SECRET_KEY: its rotation
# must not break the log.
PHONE_LOG_IP_SALT = os.environ.get('PHONE_LOG_IP_SALT', '').strip()
# How many different listings per day for one user / IP hash is a signal for moderators.
CONTACT_VIEW_ALERT_THRESHOLD = int(os.environ.get('CONTACT_VIEW_ALERT_THRESHOLD', '30'))
# How many days the reveal log is kept (cleanup - local_listings.tasks.cleanup_contact_views).
CONTACT_VIEW_RETENTION_DAYS = int(os.environ.get('CONTACT_VIEW_RETENTION_DAYS', '90'))
# 9.70: feed of requests. The client is warned this many hours before a request closes; the text of a closed
# request is erased after the retention period; a master gets at most this many "new request" notices a day.
SERVICE_FEED_WARN_HOURS = int(os.environ.get('SERVICE_FEED_WARN_HOURS', '6'))
SERVICE_FEED_RETENTION_DAYS = int(os.environ.get('SERVICE_FEED_RETENTION_DAYS', '90'))
SERVICE_FEED_MASTER_DAILY_NOTICES = int(os.environ.get('SERVICE_FEED_MASTER_DAILY_NOTICES', '5'))
# Published requests per account a day, closed ones included; 0 switches the limit off.
SERVICE_FEED_REQUESTS_PER_DAY = max(0, int(os.environ.get('SERVICE_FEED_REQUESTS_PER_DAY', '5')))
# 9.74: past slots of the booking calendar and their bookings are deleted after this many days.
SERVICE_BOOKING_RETENTION_DAYS = int(os.environ.get('SERVICE_BOOKING_RETENTION_DAYS', '90'))
# 9.74: proposals of one client to one master in 24 hours.
SERVICE_BOOKING_DAILY_LIMIT = int(os.environ.get('SERVICE_BOOKING_DAILY_LIMIT', '5'))
# 4.5b: no more than one Telegram summary to moderators per N minutes (0 - each event separately).
MODERATION_DIGEST_MINUTES = int(os.environ.get('MODERATION_DIGEST_MINUTES', '15'))

# ─── External APIs ──────────────────────────────────────────────────────────
# Opendatabot - registries of cars in Ukraine. Without a key → demo=True, does not crash.
OPENDATABOT_API_KEY = os.environ.get('OPENDATABOT_API_KEY', '')

# Apify - auction lot scraper. Without a token → demo=True, does not crash.
# Seller of lots imported by CLI or a lot source without its own seller (3.3).
LOTS_IMPORT_SELLER_EMAIL = os.environ.get('LOTS_IMPORT_SELLER_EMAIL', '').strip()
CARVERTICAL_API_KEY = os.environ.get('CARVERTICAL_API_KEY', '')
# Partner link of carVertical (issued by the partner programme). Empty - the link is not shown on the site.
CARVERTICAL_PARTNER_URL = os.environ.get('CARVERTICAL_PARTNER_URL', '').strip()

# Web analytics (task 3.5). IDs are public; empty or wrong format = the provider is off.
# GA4 and PostHog (EU cloud) load only after consent, Cloudflare Web Analytics works without cookies.
GA4_MEASUREMENT_ID = os.environ.get('GA4_MEASUREMENT_ID', '').strip()
CLOUDFLARE_ANALYTICS_TOKEN = os.environ.get('CLOUDFLARE_ANALYTICS_TOKEN', '').strip()
POSTHOG_PROJECT_KEY = os.environ.get('POSTHOG_PROJECT_KEY', '').strip()

# Provider modes (task 3.1): auto | real | demo | off. auto: key is set and not a placeholder -> real,
# otherwise off ("not configured"). An invalid value -> error in manage.py check (integrations.E001).
NBU_MODE = os.environ.get('NBU_MODE', '').strip().lower() or 'auto'
VIN_DECODE_MODE = os.environ.get('VIN_DECODE_MODE', '').strip().lower() or 'auto'
NHTSA_RECALLS_MODE = os.environ.get('NHTSA_RECALLS_MODE', '').strip().lower() or 'auto'
NHTSA_SAFETY_MODE = os.environ.get('NHTSA_SAFETY_MODE', '').strip().lower() or 'auto'
# VIN report and Opendatabot are frozen (3.2a): off by default.
VIN_REPORT_MODE = os.environ.get('VIN_REPORT_MODE', '').strip().lower() or 'off'
OPENDATABOT_MODE = os.environ.get('OPENDATABOT_MODE', '').strip().lower() or 'off'
LOTS_MODE = os.environ.get('LOTS_MODE', '').strip().lower() or 'auto'
LIQPAY_MODE = os.environ.get('LIQPAY_MODE', '').strip().lower() or 'auto'
EMAIL_MODE = os.environ.get('EMAIL_MODE', '').strip().lower() or 'auto'
TELEGRAM_MODE = os.environ.get('TELEGRAM_MODE', '').strip().lower() or 'auto'
# Common timeout of HTTP calls to providers, seconds (03-C9).
try:
    INTEGRATIONS_HTTP_TIMEOUT = int(os.environ.get('INTEGRATIONS_HTTP_TIMEOUT', '') or 10)
except ValueError:
    INTEGRATIONS_HTTP_TIMEOUT = 10
if INTEGRATIONS_HTTP_TIMEOUT <= 0:
    INTEGRATIONS_HTTP_TIMEOUT = 10

# ─── Email ────────────────────────────────────────────────────────────────────
# Dev: console output. Production: set an SMTP provider via env EMAIL_BACKEND=...smtp...
EMAIL_BACKEND = os.environ.get(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend',
)
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'localhost')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '25'))
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'false').lower() in ('true', '1', 'yes')
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
# No default domain (01-C3): an empty address = mail "not configured" (integrations/email.py).
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', '').strip()


def _positive_int_env(name, default):
    try:
        value = int(os.environ.get(name, '') or default)
    except ValueError:
        return default
    return value if value > 0 else default


# SMTP connection timeout, seconds: a hung server does not hold the worker (N-28).
EMAIL_TIMEOUT = _positive_int_env('EMAIL_TIMEOUT', 10)
# Retries of the Celery email-sending tasks (A3): pauses 60, 120, 240, ... up to EMAIL_RETRY_BACKOFF_MAX s, at
# most
# EMAIL_MAX_RETRIES times - a one-minute SMTP failure must not lose a password reset email.
EMAIL_RETRY_BACKOFF = _positive_int_env('EMAIL_RETRY_BACKOFF', 60)
EMAIL_RETRY_BACKOFF_MAX = _positive_int_env('EMAIL_RETRY_BACKOFF_MAX', 900)
EMAIL_MAX_RETRIES = _positive_int_env('EMAIL_MAX_RETRIES', 6)
# How many of the latest OutboxMessage records to keep (demo modes of email and Telegram).
DEMO_OUTBOX_KEEP = _positive_int_env('DEMO_OUTBOX_KEEP', 200)
# 9.96: how long a passed admin code holds in one session, then a new one is asked for.
ADMIN_EMAIL_CODE_SESSION_HOURS = _positive_int_env('ADMIN_EMAIL_CODE_SESSION_HOURS', 12)

# ─── NBU exchange rate (task 3.4a) ───────────────────────────────────────────────
# Base URL of the NBU API without query; the provider adds the valcode/date/json parameters.
# An empty variable (`NBU_API_URL=`) = the default value (A10).
NBU_API_URL = (
    os.environ.get('NBU_API_URL') or 'https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange'
).strip() or 'https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange'
# A rate older than this number of days (relative to the calculation date) gives a warning in the calculator
# response.
EXCHANGE_RATE_MAX_AGE_DAYS = _positive_int_env('EXCHANGE_RATE_MAX_AGE_DAYS', 3)

# Weekly comparison of the auction fees with an independent calculator (9.51); a difference goes to FAILED_TASK_ALERT_*.
FEE_CHECK_ENABLED = os.environ.get('FEE_CHECK_ENABLED', 'true').strip().lower() in ('true', '1', 'yes')
FEE_CHECK_API_URL = 'https://api.auctionfeescalculator.com'

# ─── JWT ──────────────────────────────────────────────────────────────────────
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=int(os.environ.get('JWT_ACCESS_MINUTES', '15'))),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=int(os.environ.get('JWT_REFRESH_DAYS', '7'))),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,   # revokes the old refresh on rotation
    'AUTH_HEADER_TYPES': ('Bearer',),
    'UPDATE_LAST_LOGIN': True,          # the admin shows the real last_login (01-Q7)
}
# A refresh token just replaced by a new one is accepted once more: the browser keeps the old cookie when the
# answer is lost (reload, dropped connection, restart of the server). 0 — never.
REFRESH_REUSE_GRACE_SECONDS = int(os.environ.get('REFRESH_REUSE_GRACE_SECONDS', '120'))

# ─── Celery ───────────────────────────────────────────────────────────────────
# No REDIS_URL or CELERY_EAGER=true → tasks run synchronously (eager).
# 01-C13: eager is enabled by a separate flag, not by DEBUG.
CELERY_EAGER = os.environ.get('CELERY_EAGER', 'false').lower() in ('true', '1', 'yes')
if _REDIS_URL and not CELERY_EAGER:
    CELERY_BROKER_URL = _REDIS_URL
    CELERY_RESULT_BACKEND = _REDIS_URL
    CELERY_TASK_ALWAYS_EAGER = False
else:
    CELERY_BROKER_URL = 'memory://'
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True

# Celery does not capture the root logger: otherwise task logs would bypass the personal-data filter of
# LOGGING (7.2).
CELERY_WORKER_HIJACK_ROOT_LOGGER = False
# Retries of tasks with the base class core.tasks.ResilientTask and the log of failed tasks (8.9).
# Without the CELERY_ prefix: Celery reads settings with namespace='CELERY', and CELERY_TASK_ACKS_LATE would
# become
# the global task_acks_late for all tasks (duplicate Telegram messages and emails if a worker crashes).
RESILIENT_TASK_MAX_RETRIES = int(os.environ.get('RESILIENT_TASK_MAX_RETRIES', '3'))
# true: the message is acknowledged after execution - if the worker crashes the task is not lost (a repeat is
# possible).
RESILIENT_TASK_ACKS_LATE = os.environ.get('RESILIENT_TASK_ACKS_LATE', 'true').lower() in ('true', '1', 'yes')
FAILED_TASK_RETENTION_DAYS = int(os.environ.get('FAILED_TASK_RETENTION_DAYS', '90'))
# Messages in one batch of a conversation (4.7, 06-Q6): the last N; earlier ones via ?before=<id>.
MESSAGES_PAGE_SIZE = max(1, int(os.environ.get('MESSAGES_PAGE_SIZE', '50') or 50))
# Saved searches (4.4): listings in one notification (the rest as one "and N more"), searches per user,
# maximum size of the filter JSON (bytes), text about the mailing frequency for the UI (GET
# /saved-searches/config/).
SAVED_SEARCH_MAX_ITEMS = max(1, int(os.environ.get('SAVED_SEARCH_MAX_ITEMS', '10') or 10))
SAVED_SEARCH_MAX_PER_USER = max(1, int(os.environ.get('SAVED_SEARCH_MAX_PER_USER', '20') or 20))
SAVED_SEARCH_MAX_FILTERS_BYTES = max(2, int(os.environ.get('SAVED_SEARCH_MAX_FILTERS_BYTES', '2000') or 2000))
SAVED_SEARCH_SCHEDULE_TEXT = os.environ.get('SAVED_SEARCH_SCHEDULE_TEXT', 'Раз на день')
# Subscriptions for import lots (11.10): how often new lots are matched, alert messages per user per 24 hours.
LOT_ALERTS_INTERVAL_MINUTES = _positive_int_env('LOT_ALERTS_INTERVAL_MINUTES', 10)
LOT_ALERTS_MAX_PER_DAY = _positive_int_env('LOT_ALERTS_MAX_PER_DAY', 3)
# E-mails about matches to one user in 24 hours, all searches together.
SAVED_SEARCH_EMAILS_MAX_PER_DAY = _positive_int_env('SAVED_SEARCH_EMAILS_MAX_PER_DAY', 5)
# Telegram messages with lot alerts per worker (Celery rate_limit format).
LOT_ALERTS_RATE_LIMIT = os.environ.get('LOT_ALERTS_RATE_LIMIT', '').strip() or '20/s'
# Retention period of the audit log (1.13), days. 0 = no limit (until the lawyer's decision, Q3.6).
AUDIT_LOG_RETENTION_DAYS = max(0, int(os.environ.get('AUDIT_LOG_RETENTION_DAYS', '0') or 0))
# Retention of users' data (10.27), days. 0 = keep forever until the owner sets the period.
NOTIFICATION_RETENTION_DAYS = max(0, int(os.environ.get('NOTIFICATION_RETENTION_DAYS', '0') or 0))
USER_CALCULATION_RETENTION_DAYS = max(0, int(os.environ.get('USER_CALCULATION_RETENTION_DAYS', '0') or 0))
LOT_ALERT_RETENTION_DAYS = max(0, int(os.environ.get('LOT_ALERT_RETENTION_DAYS', '0') or 0))
FEEDBACK_RETENTION_DAYS = max(0, int(os.environ.get('FEEDBACK_RETENTION_DAYS', '0') or 0))
# The admin's journal of sent notifications (9.20): a technical record, not the user's data to keep.
DELIVERY_LOG_RETENTION_DAYS = 90
# Argument strings longer than this (or with spaces - texts) are written only as <str:length>.
FAILED_TASK_ARG_MAX_LEN = int(os.environ.get('FAILED_TASK_ARG_MAX_LEN', '64'))
CELERY_TIMEZONE = 'Europe/Kyiv'
# Nobody reads task results: do not store them in Redis. Failures are kept by task_ledger.
CELERY_TASK_IGNORE_RESULT = True
CELERY_BEAT_SCHEDULER = 'django_celery_beat.schedulers:DatabaseScheduler'

# Schedule of background tasks
from celery.schedules import crontab as _crontab  # noqa: E402

# Address of the external watchdog service (9.55), empty - off
CELERY_HEARTBEAT_URL = os.environ.get('CELERY_HEARTBEAT_URL', '').strip()

# Alert about the growth of failed tasks (9.55): window, threshold, pause between identical alerts. Empty
# channels - no alert.
# The alert contains only the counter and task names (no error texts, arguments or personal data).
FAILED_TASK_ALERT_WINDOW_MINUTES = _positive_int_env('FAILED_TASK_ALERT_WINDOW_MINUTES', 60)
FAILED_TASK_ALERT_THRESHOLD = _positive_int_env('FAILED_TASK_ALERT_THRESHOLD', 5)
FAILED_TASK_ALERT_COOLDOWN_MINUTES = _positive_int_env('FAILED_TASK_ALERT_COOLDOWN_MINUTES', 360)
FAILED_TASK_ALERT_CHAT_ID = os.environ.get('FAILED_TASK_ALERT_CHAT_ID', '').strip()
FAILED_TASK_ALERT_EMAIL = os.environ.get('FAILED_TASK_ALERT_EMAIL', '').strip()
# Contact form (9.37): at most one «new message» notification per this many minutes, to the same channels.
FEEDBACK_ALERT_INTERVAL_MINUTES = _positive_int_env('FEEDBACK_ALERT_INTERVAL_MINUTES', 10)

# Alert about a full disk (10.20): path, threshold in percent, pause. Channels - the same as
# FAILED_TASK_ALERT_*.
DISK_ALERT_PATH = os.environ.get('DISK_ALERT_PATH', '/').strip() or '/'
DISK_ALERT_THRESHOLD_PERCENT = _positive_int_env('DISK_ALERT_THRESHOLD_PERCENT', 85)
DISK_ALERT_COOLDOWN_MINUTES = _positive_int_env('DISK_ALERT_COOLDOWN_MINUTES', 360)

# Internal watchdog (9.34): backup age, Celery queue length, beat stamp read by /healthz. Channels: FAILED_TASK_ALERT_*.
BACKUP_STATUS_FILE = os.environ.get('BACKUP_STATUS_FILE', '').strip() or '/backup_status/last_success'
WATCHDOG_BACKUP_MAX_AGE_HOURS = _positive_int_env('WATCHDOG_BACKUP_MAX_AGE_HOURS', 26)
WATCHDOG_QUEUE_MAX_LENGTH = _positive_int_env('WATCHDOG_QUEUE_MAX_LENGTH', 100)
WATCHDOG_BEAT_MAX_AGE_MINUTES = _positive_int_env('WATCHDOG_BEAT_MAX_AGE_MINUTES', 15)
WATCHDOG_MAX_DELAY_SECONDS = _positive_int_env('WATCHDOG_MAX_DELAY_SECONDS', 300)
WATCHDOG_REMIND_HOURS = _positive_int_env('WATCHDOG_REMIND_HOURS', 24)

# Time limits of Celery tasks, seconds: a hung task does not hold the worker (soft - an exception inside the
# task, hard - a kill).
CELERY_TASK_SOFT_TIME_LIMIT = _positive_int_env('CELERY_TASK_SOFT_TIME_LIMIT', 120)
CELERY_TASK_TIME_LIMIT = _positive_int_env('CELERY_TASK_TIME_LIMIT', 180)

CELERY_BEAT_SCHEDULE = {
    # Open MVS register (9.62): does nothing while MVS_REGISTRY_ENABLED=false.
    'mvs-registry-import': {
        'task': 'integrations.tasks.import_mvs_registry_task',
        'schedule': _crontab(day_of_week=1, hour=2, minute=15),
    },
    # Instagram autoposting (5.6): the source of truth, `QuerySet.update()` sends no signals. Idle while off.
    'instagram-reconcile': {
        'task': 'instagram.tasks.reconcile',
        'schedule': _crontab(minute='*/10'),
        'options': {'expire_seconds': 540},
    },
    # Price drop notices (9.20) that the run queued at the drop did not finish
    'price-drop-notices': {
        'task': 'favorites.tasks.send_price_drop_notices',
        'schedule': _crontab(minute='*/10'),
        'options': {'expire_seconds': 540},
    },
    # "Celery is alive" signal to the watchdog; expire_seconds (not expires: DatabaseScheduler discards it): when
    # the worker
    # is dead, pings do not pile up and do not give a false green (9.55)
    'celery-heartbeat': {
        'task': 'core.tasks.send_celery_heartbeat',
        'schedule': _crontab(minute='*/5'),
        'options': {'expire_seconds': 240},
    },
    # Growth of failed tasks (FailedTask): an alert to the owner when the threshold is exceeded within the window
    # (9.55)
    'failed-task-alert': {
        'task': 'core.tasks.alert_failed_task_growth',
        'schedule': _crontab(minute='*/10'),
        'options': {'expire_seconds': 540},
    },
    # Disk filling: an alert to the owner when the threshold is exceeded (10.20)
    'disk-usage-alert': {
        'task': 'core.tasks.alert_disk_usage',
        'schedule': _crontab(minute='*/30'),
        'options': {'expire_seconds': 1500},
    },
    # Internal watchdog (9.34). No expiry: a run that waited for hours must still report that delay.
    'watchdog': {
        'task': 'core.tasks.run_watchdog',
        'schedule': _crontab(minute='*/10'),
    },
    # Funnel report to the owner: Monday 09:00 Kyiv time (9.50). expires: after downtime an outdated one is not
    # sent
    'weekly-funnel-report': {
        'task': 'metrics.tasks.send_weekly_funnel_report',
        'schedule': _crontab(day_of_week=1, hour=9, minute=0),
        'options': {'expire_seconds': 86400},
    },
    # Cleanup of old anonymous calculations (2.6, 02-S2)
    'purge-anonymous-calculations-daily': {
        'task': 'pricing.tasks.purge_anonymous_calculations',
        'schedule': _crontab(hour=3, minute=45),
    },
    # Users' calculations and notifications older than the retention period (10.27); 0 days deletes nothing
    'purge-user-calculations-daily': {
        'task': 'pricing.tasks.purge_user_calculations',
        'schedule': _crontab(hour=3, minute=55),
    },
    # Messages held back by the quiet hours of their recipients (9.20)
    'send-deferred-messages': {
        'task': 'notifications.tasks.send_deferred_messages',
        'schedule': _crontab(minute='*/5'),
        'options': {'expire_seconds': 280},
    },
    'purge-notifications-daily': {
        'task': 'notifications.tasks.purge_old_notifications',
        'schedule': _crontab(hour=4, minute=0),
    },
    # NBU rate: every day at 09:00 Kyiv time
    'fetch-nbu-rates-daily': {
        'task': 'pricing.tasks.fetch_nbu_rates_task',
        'schedule': _crontab(hour=9, minute=0),
    },
    # Auction fees against an independent calculator (9.51): on Mondays, when the owner can act on the message
    'check-auction-fees-weekly': {
        'task': 'pricing.tasks.check_auction_fees',
        'schedule': _crontab(hour=8, minute=10, day_of_week='mon'),
        'options': {'expire_seconds': 86400},
    },
    # price_usd of UAH/EUR ads at the current rate, after the NBU fetch (10.27)
    'recount-listing-price-usd-daily': {
        'task': 'local_listings.tasks.recount_price_usd',
        'schedule': _crontab(hour=9, minute=30),
    },
    # Ads left to a moderator despite the complaint threshold: hidden once the paid protection ends (9.4)
    'hide-unprotected-reported-listings': {
        'task': 'reports.tasks.hide_unprotected_listings',
        'schedule': _crontab(minute='*/15'),
        'options': {'expire_seconds': 840},
    },
    # Channel posts whose worker died would show «sending» forever
    'release-stuck-channel-posts': {
        'task': 'telegram_bot.tasks.release_stuck_channel_posts',
        'schedule': _crontab(minute='*/15'),
        'options': {'expire_seconds': 840},
    },
    # Daily digest of lots (9.44): the task itself checks the time set in the admin and also retries
    'send-telegram-daily-digest': {
        'task': 'telegram_bot.tasks.send_daily_digest',
        'schedule': _crontab(minute='*/5'),
        'options': {'expire_seconds': 240},
    },
    # Saved searches: daily at 10:00 - check for new listings and send alerts
    'check-saved-searches-daily': {
        'task': 'saved_searches.tasks.check_saved_searches',
        'schedule': _crontab(hour=10, minute=0),
    },
    # Saved searches that write at once: ads of the private catalog (9.20)
    'check-instant-saved-searches': {
        'task': 'saved_searches.tasks.check_instant_saved_searches',
        'schedule': float(LOT_ALERTS_INTERVAL_MINUTES * 60),
        'options': {'expire_seconds': LOT_ALERTS_INTERVAL_MINUTES * 60},
    },
    # Lot searches that write once a day (9.20)
    'match-daily-lot-alerts': {
        'task': 'saved_searches.tasks.match_daily_lot_alerts',
        'schedule': _crontab(hour=10, minute=5),
    },
    # Warning about a listing expiring (3 days before), once
    'warn-expiring-listings-daily': {
        'task': 'local_listings.tasks.warn_expiring_listings',
        'schedule': _crontab(hour=9, minute=15),
    },
    # The last-day reminder of terms that end before the morning run; nobody is written to at night.
    # expire_seconds: after midnight «tomorrow» would be another day.
    'warn-early-expiring-listings-evening': {
        'task': 'local_listings.tasks.warn_expiring_listings',
        'schedule': _crontab(hour=19, minute=0),
        'kwargs': {'evening': True},
        'options': {'expire_seconds': 14400},
    },
    # 9.22: takes the feeds whose daily time has come, a few at a time; nothing while DEALER_FEED_ENABLED=false
    'dealer-feeds-due': {
        'task': 'local_listings.tasks.start_due_dealer_feeds',
        'schedule': _crontab(minute='3-59/10'),
        'options': {'expire_seconds': 540},
    },
    # 9.19: a dealer's package ends in three days / has ended
    'dealer-plan-notices-daily': {
        'task': 'local_listings.tasks.notify_dealer_plan_ends',
        'schedule': _crontab(hour=9, minute=10),
    },
    # Automatic removal of expired listings
    'cleanup-contact-views-daily': {
        'task': 'local_listings.tasks.cleanup_contact_views',
        'schedule': _crontab(hour=4, minute=30),
        'options': {'expire_seconds': 86400},
    },
    'cleanup-pro-contact-views-daily': {
        'task': 'services.tasks.cleanup_pro_contact_views',
        'schedule': _crontab(hour=4, minute=35),
        'options': {'expire_seconds': 86400},
    },
    'maintain-open-requests': {
        'task': 'services.tasks.maintain_open_requests',
        'schedule': _crontab(minute='*/15'),
        'options': {'expire_seconds': 840},
    },
    # The key keeps its old name: DatabaseScheduler would leave the row of a renamed entry running
    'expire-listings-daily': {
        'task': 'local_listings.tasks.expire_listings',
        'schedule': _crontab(minute='7-59/15'),
        'options': {'expire_seconds': 840},
    },
    # Deletion of photos of rejected/sold listings older than N days (10.30)
    'purge-closed-listing-photos-daily': {
        'task': 'local_listings.tasks.purge_closed_listing_photos',
        'schedule': _crontab(hour=3, minute=50),
    },
    # Cleanup of expired JWTs in the blacklist and Django sessions (01-Q1)
    'flush-expired-tokens-daily': {
        'task': 'users.tasks.flush_expired_tokens',
        'schedule': _crontab(hour=3, minute=30),
    },
    # Profile photo files left behind by a failed removal (9.95)
    'purge-orphan-avatars-daily': {
        'task': 'users.tasks.purge_orphan_avatars',
        'schedule': _crontab(hour=4, minute=20),
    },
    # Temporary blocks whose term is over (9.5)
    'lift-expired-bans-hourly': {
        'task': 'users.tasks.lift_expired_bans',
        'schedule': _crontab(minute=5),
        'options': {'expire_seconds': 3000},
    },
    # Depersonalisation of accounts after the cancellation period (1.8, Q3)
    'anonymize-due-accounts-daily': {
        'task': 'users.tasks.anonymize_due_accounts',
        'schedule': _crontab(hour=3, minute=45),
    },
    # Cleanup of the failed-tasks log older than FAILED_TASK_RETENTION_DAYS (8.9)
    'purge-failed-tasks-daily': {
        'task': 'task_ledger.tasks.purge_failed_tasks',
        'schedule': _crontab(hour=4, minute=10),
    },
    # Cleanup of the audit log older than AUDIT_LOG_RETENTION_DAYS (1.13); at 0 it deletes nothing
    'purge-audit-log-daily': {
        'task': 'audit.tasks.purge_audit_log',
        'schedule': _crontab(hour=4, minute=20),
    },
    # Lot sources (11.4): does nothing while LOTS_ENABLED=false, LOTS_MODE=off or no source is switched on.
    'collect-lots-daily': {
        'task': 'integrations.tasks.schedule_lot_sync',
        'schedule': _crontab(hour=6, minute=0),
        'args': ('collect',),
        'options': {'expire_seconds': 3600},
    },
    # Actuality of stored lots (11.7): a source that answers nothing never marks them as gone.
    'check-lots-daily': {
        'task': 'integrations.tasks.schedule_lot_sync',
        'schedule': _crontab(hour=6, minute=30),
        'args': ('check',),
        'options': {'expire_seconds': 3600},
    },
    # Deletes lot alert rows older than LOT_ALERT_RETENTION_DAYS; does nothing at 0.
    'purge-lot-alerts-daily': {
        'task': 'saved_searches.tasks.purge_old_lot_alerts',
        'schedule': _crontab(hour=4, minute=25),
    },
    # Deletes contact form messages older than FEEDBACK_RETENTION_DAYS (9.37); does nothing at 0.
    'purge-feedback-daily': {
        'task': 'feedback.tasks.purge_old_messages',
        'schedule': _crontab(hour=4, minute=30),
    },
    # Contact form messages that the rate limit or a failed delivery left unannounced (9.37).
    'announce-feedback': {
        'task': 'feedback.tasks.announce_waiting',
        'schedule': _crontab(minute='*'),
        'options': {'expire_seconds': 55},
    },
    # Orders whose LiqPay callback was lost (9.17): does nothing without LiqPay keys.
    'check-pending-payments': {
        'task': 'payments.tasks.check_pending',
        'schedule': _crontab(minute='7-59/30'),
        'options': {'expire_seconds': 1500},
    },
    # Paid orders whose service is still off: the owner hears about them every day until they are settled.
    'remind-not-applied-payments': {
        'task': 'payments.tasks.remind_not_applied',
        'schedule': _crontab(hour=9, minute=5),
    },
    # Subscriptions for import lots (11.10): does nothing while LOTS_ENABLED=false.
    'match-lot-alerts': {
        'task': 'saved_searches.tasks.match_lot_alerts',
        'schedule': float(LOT_ALERTS_INTERVAL_MINUTES * 60),
        'options': {'expire_seconds': LOT_ALERTS_INTERVAL_MINUTES * 60},
    },
    # Resending the lead log to the group with the partner (2.15), the age threshold is in the admin
    'resend-lead-journal': {
        'task': 'leads.tasks.resend_journal',
        'schedule': _crontab(minute='*/5'),
    },
    # Resending unsent leads to the broker (Telegram + email) and a warning to the admins (2.12)
    'resend-undelivered-leads': {
        'task': 'leads.tasks.resend_undelivered_leads',
        'schedule': float(_positive_int_env('LEAD_NOTIFY_RETRY_MINUTES', 10) * 60),
    },
    # "Call" reminders of the broker cabinet (9.23)
    'send-lead-reminders': {
        'task': 'leads.tasks.send_lead_reminders',
        'schedule': _crontab(minute='*'),
        'options': {'expire_seconds': 55},
    },
    # Leads without a broker answer for longer than the thresholds: an alert to the owner once an hour (10.6)
    'alert-unanswered-leads': {
        'task': 'leads.tasks.alert_unanswered_leads',
        'schedule': _crontab(minute=5),
        'options': {'expire_seconds': 3300},
    },
}

# ─── Telegram bot ─────────────────────────────────────────────────────────────
# Without TELEGRAM_BOT_TOKEN the bot does not start; run_bot exits with a clear message.
# The site and all APIs work as usual - only the bot needs the token.
TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()

# In tests the token is always empty.
# Publishing a lot to the channel (telegram_bot.tasks.publish_to_channel), and in tests
# CELERY_TASK_ALWAYS_EAGER=True - the task runs synchronously and with the real
# token it goes to api.telegram.org. The listings run took 22.5 s instead of
# 4.5 s, and these were real authenticated requests to the live bot.
# (zeroing - in the test isolation block at the end of the file)
TELEGRAM_BOT_USERNAME = os.environ.get('TELEGRAM_BOT_USERNAME', '')
TELEGRAM_CHANNEL_ID = os.environ.get('TELEGRAM_CHANNEL_ID', '')      # @channel or -100xxx
TELEGRAM_LOCAL_CHANNEL_ID = os.environ.get('TELEGRAM_LOCAL_CHANNEL_ID', '')  # C2C ads (5.3); empty -> main channel
TELEGRAM_B2B_CHANNEL_ID = os.environ.get('TELEGRAM_B2B_CHANNEL_ID', '')  # without it wholesale / urgent buyout are not published
# Task 5.2: Celery rate limit of channel posts (replaces time.sleep) and retries on network errors.
TELEGRAM_CHANNEL_RATE_LIMIT = os.environ.get('TELEGRAM_CHANNEL_RATE_LIMIT', '').strip() or '20/m'
TELEGRAM_CHANNEL_MAX_RETRIES = _positive_int_env('TELEGRAM_CHANNEL_MAX_RETRIES', 5)
TELEGRAM_WEBHOOK_SECRET = os.environ.get('TELEGRAM_WEBHOOK_SECRET', '').strip()   # for prod webhook; strip: view and setWebhook see one value
# How the bot receives updates (5.1): polling (default) or webhook (needs HTTPS, task 7.1).
# Not to be confused with TELEGRAM_MODE=real|demo (sending adapter, 3.4).
TELEGRAM_UPDATES_MODE = os.environ.get('TELEGRAM_UPDATES_MODE', '').strip().lower() or 'polling'
# How many seconds to remember update_id for deduplicating webhook repeats.
TELEGRAM_UPDATE_DEDUP_TTL = _positive_int_env('TELEGRAM_UPDATE_DEDUP_TTL', 86400)
# Fallback chat_id of the broker / broker group (the main one is set in the admin, task 2.2)
TELEGRAM_BROKER_CHAT_ID = os.environ.get('TELEGRAM_BROKER_CHAT_ID', '')
# Lead log to the group with the partner (2.15): only AFY-ID, car, budget, city, time; no personal data.
LEAD_JOURNAL_CHAT_ID = os.environ.get('LEAD_JOURNAL_CHAT_ID', '')
# Delivery reliability of a lead to the broker (2.12): fallback email (main one in the admin), resend period
# and limit.
BROKER_NOTIFY_EMAIL = os.environ.get('BROKER_NOTIFY_EMAIL', '')
# Weekly funnel report to the owner (9.50): an empty value turns the channel off.
FUNNEL_REPORT_CHAT_ID = os.environ.get('FUNNEL_REPORT_CHAT_ID', '').strip()
FUNNEL_REPORT_EMAIL = os.environ.get('FUNNEL_REPORT_EMAIL', '').strip()
LEAD_NOTIFY_RETRY_MINUTES = _positive_int_env('LEAD_NOTIFY_RETRY_MINUTES', 10)
LEAD_NOTIFY_MAX_ATTEMPTS = _positive_int_env('LEAD_NOTIFY_MAX_ATTEMPTS', 5)
# 9.42: requests one Telegram id may create a day with `/prigon`.
LEAD_TELEGRAM_DAILY_LIMIT = _positive_int_env('LEAD_TELEGRAM_DAILY_LIMIT', 3)
# Leads without a broker answer (10.6): thresholds in hours and a pause between identical alerts (channels
# FAILED_TASK_ALERT_*).
LEAD_UNANSWERED_WARN_HOURS = _positive_int_env('LEAD_UNANSWERED_WARN_HOURS', 2)
LEAD_UNANSWERED_CRITICAL_HOURS = _positive_int_env('LEAD_UNANSWERED_CRITICAL_HOURS', 24)
LEAD_UNANSWERED_ALERT_COOLDOWN_MINUTES = _positive_int_env('LEAD_UNANSWERED_ALERT_COOLDOWN_MINUTES', 360)
# Repeat lead with the same phone (10.13): window in minutes; 0 turns off the phone check (the key always
# works).
try:
    LEAD_DUPLICATE_WINDOW_MINUTES = max(0, int(os.environ.get('LEAD_DUPLICATE_WINDOW_MINUTES', '') or 60))
except ValueError:
    LEAD_DUPLICATE_WINDOW_MINUTES = 60

# ─── Instagram autoposting of private ads (task 5.6) ───────────────────────────
# auto: real only with both keys, otherwise off. Publishing also needs the admin switch and `consent_from`.
INSTAGRAM_MODE = os.environ.get('INSTAGRAM_MODE', '').strip().lower() or 'auto'
# Long-lived Facebook User token (about 60 days, replaced by hand). Sent only in the Authorization header.
INSTAGRAM_ACCESS_TOKEN = os.environ.get('INSTAGRAM_ACCESS_TOKEN', '').strip()
IG_USER_ID = os.environ.get('IG_USER_ID', '').strip()
INSTAGRAM_API_VERSION = os.environ.get('INSTAGRAM_API_VERSION', '').strip() or 'v27.0'
# Meta documents both 100 and 50 posts per 24 hours; stay well below.
INSTAGRAM_DAILY_LIMIT = _positive_int_env('INSTAGRAM_DAILY_LIMIT', 20)
INSTAGRAM_REPOST_COOLDOWN_HOURS = _positive_int_env('INSTAGRAM_REPOST_COOLDOWN_HOURS', 24)
# Lifetime of the signed photo link, seconds.
INSTAGRAM_PHOTO_URL_TTL = _positive_int_env('INSTAGRAM_PHOTO_URL_TTL', 3600)

# Site URL - used in Telegram posts (links to listings)
SITE_URL = os.environ.get('SITE_URL', '') or 'http://localhost'
# 4.9: validity of the unsubscribe link in days; 0 = unlimited (a link from an old email must keep working).
UNSUBSCRIBE_TOKEN_MAX_AGE_DAYS = max(0, int(os.environ.get('UNSUBSCRIBE_TOKEN_MAX_AGE_DAYS', '0') or 0))

# ─── Security headers (production only) ─────────────────────────────
# In dev (DEBUG=True) and in the test runner we do not enable them - tests run over HTTP.
# The logic is in core/security_settings.py (task 7.1): TLS_MODE, HSTS_*, an explicit
# SECURE_SSL_REDIRECT overrides the mode. A stand without TLS (CI, e2e) - TLS_MODE=off.
from core.security_settings import build_security_settings, csrf_origins_from_site  # noqa: E402

_security = build_security_settings(os.environ, debug=DEBUG, testing=_TESTING, auth_cookie_secure=AUTH_COOKIE_SECURE)
globals().update(_security)
# Deliberately silenced checks (CI runs check --deploy --fail-level WARNING):
# - security.W005/W021: HSTS includeSubDomains and preload are off by default until the owner decides
#   (audit 01-S18: preload is almost irreversible for the domain). They are enabled by the flags
#   HSTS_INCLUDE_SUBDOMAINS / HSTS_PRELOAD in .env.
# - drf_spectacular.W001/W002: quality of the OpenAPI schema (enum name collisions, APIView without
#   serializer_class), not security.
#   The CI step "OpenAPI schema is up to date" guards the schema; the spectacular command prints them itself.
SILENCED_SYSTEM_CHECKS = [
    *_security.get('SILENCED_SYSTEM_CHECKS', []),
    'security.W005',
    'security.W021',
    'drf_spectacular.W001',
    'drf_spectacular.W002',
]
# CSRF_TRUSTED_ORIGINS is not set explicitly - it is built from DOMAIN/SITE_URL (needed for /admin/ over https
# behind a proxy).
if not DEBUG and not _TESTING and not os.environ.get('CSRF_TRUSTED_ORIGINS', '').strip():
    CSRF_TRUSTED_ORIGINS = csrf_origins_from_site(
        os.environ.get('DOMAIN', ''), SITE_URL, os.environ.get('TLS_MODE', '')) or CSRF_TRUSTED_ORIGINS


# ─── Test isolation from the outside world (task 0.2) ───────────────────────
# The test result must not depend on the local .env.
# RULE: any new key of an external provider (carVertical and others of stage 3,
# Turnstile etc.) must be added here. Tests that need a key set it
# via override_settings, rather than taking it from the environment.
TEST_RUNNER = 'core.test_runner.IsolatedDiscoverRunner'

if _TESTING:
    # Fast hasher: PBKDF2 makes every test user creation slow; hashing tests use override_settings.
    PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
    # Modules are enabled; some tests switch them off via override_settings (task 2.8).
    LOTS_ENABLED = True
    B2B_ENABLED = True
    DEALERS_ENABLED = True
    SHIPMENTS_ENABLED = True
    VIN_REPORTS_ENABLED = True
    SERVICES_ENABLED = True
    SERVICE_FEED_ENABLED = True
    SERVICE_FEED_PHOTOS_ENABLED = True
    SERVICE_WORKS_ENABLED = True
    SERVICE_BOOKING_ENABLED = True
    DIRECT_MESSAGES_ENABLED = True
    DIRECT_DIALOGS_PER_DAY, NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY, DIRECT_UNANSWERED_MESSAGES = 20, 5, 3
    NEW_ACCOUNT_DAYS, NEW_ACCOUNT_DIALOGS_PER_DAY = 7, 15
    NEW_ACCOUNT_SAME_TEXT_RECIPIENTS, NEW_ACCOUNT_ADS_PER_DAY = 10, 3
    BUY_VS_IMPORT_ENABLED = True
    MVS_REGISTRY_ENABLED = True
    DEALER_FEED_ENABLED = True
    LINK_IMPORT_ENABLED = True
    # Test helpers build tokens without a session id; the refusal has its own tests with override_settings.
    SID_REQUIRED_FROM = date.max
    # 6.7: old C2C and payment tests run with all flags fully open; closed modes - via override_settings.
    C2C_ENABLED = True
    C2C_PUBLIC_POSTING_ENABLED = True
    PAYMENTS_ENABLED = True
    # Otherwise counts of queries depend on when the cached pauses expire; core/tests_switches.py turns it on.
    SECTION_PAUSES_ACTIVE = False
    INTERNAL_SSR_KEY = ''
    ADMIN_EMAIL_CODE_ENABLED = False  # the tests of the admin sign in with a password only
    CARVERTICAL_PARTNER_URL = ''
    CELERY_HEARTBEAT_URL = ''
    FAILED_TASK_ALERT_CHAT_ID = ''
    FAILED_TASK_ALERT_EMAIL = ''
    GA4_MEASUREMENT_ID = ''
    CLOUDFLARE_ANALYTICS_TOKEN = ''
    POSTHOG_PROJECT_KEY = ''
    LEGACY_CARS_API_ENABLED = False
    OPENDATABOT_API_KEY = ''
    LOTS_IMPORT_SELLER_EMAIL = ''
    CARVERTICAL_API_KEY = ''
    NBU_MODE = VIN_DECODE_MODE = VIN_REPORT_MODE = OPENDATABOT_MODE = 'auto'
    LOTS_MODE = LIQPAY_MODE = TELEGRAM_MODE = NHTSA_RECALLS_MODE = NHTSA_SAFETY_MODE = 'auto'
    # Mail in tests: locmem backend + explicit real (auto with a non-SMTP backend = "not configured").
    EMAIL_MODE = 'real'
    DEFAULT_FROM_EMAIL = 'noreply@afy-mail.test'
    EMAIL_TIMEOUT = 10
    EMAIL_RETRY_BACKOFF, EMAIL_RETRY_BACKOFF_MAX, EMAIL_MAX_RETRIES = 60, 900, 6
    DEMO_OUTBOX_KEEP = 200
    ADMIN_EMAIL_CODE_SESSION_HOURS = 12
    NBU_API_URL = 'https://nbu.example.test/exchange'
    FEE_CHECK_ENABLED = True
    FEE_CHECK_API_URL = 'https://fees.example.test'
    EXCHANGE_RATE_MAX_AGE_DAYS = 3
    INTEGRATIONS_HTTP_TIMEOUT = 10
    LIQPAY_PUBLIC_KEY = ''
    GOOGLE_LOGIN_ENABLED = TELEGRAM_LOGIN_ENABLED = False
    GOOGLE_CLIENT_ID = GOOGLE_CLIENT_SECRET = ''
    TELEGRAM_LOGIN_CLIENT_ID = TELEGRAM_LOGIN_CLIENT_SECRET = ''
    LIQPAY_PRIVATE_KEY = ''
    LIQPAY_SANDBOX = False  # 1.15: tests do not depend on .env; sandbox scenarios - via override_settings
    PAYMENTS_LEGACY_CHECKOUT_ENABLED = False
    INSTAGRAM_MODE = 'auto'  # no keys below: off
    INSTAGRAM_ACCESS_TOKEN = ''
    IG_USER_ID = ''
    INSTAGRAM_API_VERSION = 'v27.0'
    INSTAGRAM_DAILY_LIMIT = 20
    INSTAGRAM_REPOST_COOLDOWN_HOURS = 24
    INSTAGRAM_PHOTO_URL_TTL = 3600
    TELEGRAM_BOT_TOKEN = ''
    TELEGRAM_BOT_USERNAME = ''
    TELEGRAM_LOCAL_CHANNEL_ID = ''  # tests choose channels with override_settings
    TELEGRAM_UPDATES_MODE = 'polling'
    TELEGRAM_UPDATE_DEDUP_TTL = 86400
    TELEGRAM_BROKER_CHAT_ID = ''
    LEAD_JOURNAL_CHAT_ID = ''
    BROKER_NOTIFY_EMAIL = ''
    FUNNEL_REPORT_CHAT_ID = ''
    FUNNEL_REPORT_EMAIL = ''
    LEAD_NOTIFY_RETRY_MINUTES = 10
    LEAD_NOTIFY_MAX_ATTEMPTS = 5
    LEAD_TELEGRAM_DAILY_LIMIT = 3
    LOT_PHOTO_ALLOWED_HOSTS = []
    PRIVATE_MEDIA_USE_X_ACCEL = False
    TURNSTILE_SITE_KEY = ''
    TURNSTILE_SECRET_KEY = ''
    # 8.4: earlier tests approve and clean up listings without photos; the minimum-photo rule is in
    # local_listings/tests_photos.py.
    LOCAL_LISTING_MIN_PHOTOS = 0
    # 4.10: earlier tests post listings by users without a confirmed phone;
    # the rule is checked by local_listings/tests_phone_required.py with override_settings.
    PHONE_VERIFICATION_REQUIRED = False
    # SSO-1: tests enable SSO via override_settings; the network is mocked.
    OIDC_ENABLED = False
    OIDC_CLIENT_ID = 'autoforyou'
    OIDC_CLIENT_SECRET = 'test-oidc-secret'  # noqa: S105 - a stub of the test run only
    OIDC_BROWSER_URL = 'http://kc-browser.test/realms/myapp'
    OIDC_BACKEND_URL = 'http://kc-backend.test/realms/myapp'
    OIDC_ISSUER = 'http://kc-browser.test/realms/myapp'
    OIDC_REDIRECT_URI = 'http://testserver/api/v1/auth/oidc/callback/'
    OIDC_POST_LOGOUT_REDIRECT_URI = 'http://testserver/'
    OIDC_CREATE_USERS = False
    CAPTCHA_PROVIDER = 'off'
    CAPTCHA_ON_LOGIN = False
    EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    EMAIL_HOST_USER = ''
    EMAIL_HOST_PASSWORD = ''
    # Cache and Celery must not connect to Redis, even if REDIS_URL is set.
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
    CELERY_BROKER_URL = 'memory://'
    CELERY_RESULT_BACKEND = 'cache+memory://'
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True

# ─── Logs (task 7.2, 12-S8, 01-S14) ───────────────────────────────────────────
# stdout, the personal data filter on all handlers (core/logging_filters.py). django.request - path without
# query.
# httpx/httpcore at WARNING: at INFO they write full request URLs (including apikey=).
# In tests WARNING by default: INFO logs of services would clutter the run output (assertLogs sets the level
# itself).
LOG_LEVEL = os.environ.get('LOG_LEVEL', '').upper() or ('WARNING' if _TESTING else 'INFO')
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'pii': {'()': 'core.logging_filters.PiiScrubFilter'},
        'request_path': {'()': 'core.logging_filters.RequestPathFilter'},
    },
    'formatters': {
        'default': {'format': '%(asctime)s %(levelname)s %(name)s: %(message)s'},
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'stream': 'ext://sys.stdout',
            'formatter': 'default',
            'filters': ['request_path', 'pii'],
        },
    },
    'root': {'handlers': ['console'], 'level': LOG_LEVEL},
    'loggers': {
        'django': {'handlers': ['console'], 'level': LOG_LEVEL, 'propagate': False},
        'django.request': {'handlers': ['console'], 'level': 'ERROR', 'propagate': False},
        'httpx': {'level': 'WARNING'},
        'httpcore': {'level': 'WARNING'},
    },
}

# Private files (tracking photos) with a public CDN domain: a separate bucket without a public domain.
PRIVATE_S3_BUCKET_NAME = os.environ.get('PRIVATE_S3_BUCKET_NAME', '')
if globals().get('USE_S3') and globals().get('AWS_S3_CUSTOM_DOMAIN'):
    if not PRIVATE_S3_BUCKET_NAME and not _TESTING:
        import logging as _logging
        _logging.getLogger('core.settings').warning(
            'S3_CUSTOM_DOMAIN serves the whole bucket publicly, and the private tracking photos are in the same '
            'bucket (private/). Set PRIVATE_S3_BUCKET_NAME (a bucket without a public domain) or close '
            '/private/* with a CDN rule.')

if not DEBUG and not _TESTING and SITE_URL.startswith(('http://localhost', 'http://127.0.0.1')):
    import logging as _logging
    _logging.getLogger('core.settings').warning(
        'SITE_URL points to localhost with DEBUG=false: links in emails will lead to localhost. '
        'Set SITE_URL=https://domain in .env.')
