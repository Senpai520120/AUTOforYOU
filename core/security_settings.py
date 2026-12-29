"""Security headers and HTTPS settings for Django (task 7.1, 12-S2, 01-S18).

A pure function without access to os.environ and django.conf: settings.py passes it the environment,
tests pass a dict. The TLS_MODE is the same as in nginx (nginx/docker-entrypoint.d).
"""
from collections.abc import Mapping

from django.core.exceptions import ImproperlyConfigured

TLS_MODES = ('off', 'selfsigned', 'letsencrypt', 'external')
DEFAULT_HSTS_MAX_AGE = 31_536_000

_TRUE = ('true', '1', 'yes')


def _flag(env: Mapping, name: str, default: bool) -> bool:
    raw = env.get(name)
    if raw is None or not str(raw).strip():
        return default
    return str(raw).strip().lower() in _TRUE


def _hsts_max_age(env: Mapping) -> int:
    raw = str(env.get('HSTS_MAX_AGE', '')).strip()
    if not raw:
        return DEFAULT_HSTS_MAX_AGE
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f'HSTS_MAX_AGE должен быть целым числом, получено {raw!r}') from exc
    if value < 0:
        raise ValueError('HSTS_MAX_AGE не может быть отрицательным')
    return value


def build_security_settings(
    env: Mapping,
    *,  # pragma: no mutate (`*` -> `/` is equivalent: flags are always passed by name)
    debug: bool = False,
    testing: bool = False,
    auth_cookie_secure: bool = True,
) -> dict:
    """Security header settings by environment.

    In dev and in the test runner it returns an empty dict: everything there goes over HTTP.
    An empty TLS_MODE = the previous behaviour (redirect on unless explicitly turned off);
    with DEBUG=false and no TLS_MODE nothing is disabled silently.
    An explicit SECURE_SSL_REDIRECT in the environment overrides the mode (CI compatibility).
    HSTS preload and includeSubDomains - only by flags, disabled by default (01-S18).
    """
    if debug or testing:
        return {}

    mode = str(env.get('TLS_MODE', '')).strip().lower()
    if mode and mode not in TLS_MODES:
        raise ValueError(f'TLS_MODE={mode!r} не поддерживается, допустимо: {", ".join(TLS_MODES)}')

    # selfsigned/letsencrypt modes: the HTTP->HTTPS redirect is done by nginx, external: by the load balancer.
    # Django does NOT redirect in them: SSR Next goes to http://backend:8000 without X-Forwarded-Proto and
    # would get a 301 to https://backend:8000 (pages would have no data). An empty mode = the previous
    # behaviour (old .env without TLS_MODE): the redirect is on unless explicitly turned off.
    redirect_default = not mode
    ssl_redirect = _flag(env, 'SECURE_SSL_REDIRECT', redirect_default)
    tls_front = mode in ('selfsigned', 'letsencrypt', 'external')
    # HSTS in Django duplicates nginx (which hides the upstream header and sets its own): it is needed for
    # check --deploy and for direct access to the backend over https.
    hsts_seconds = _hsts_max_age(env) if (tls_front or (not mode and ssl_redirect)) else 0

    if (tls_front or ssl_redirect) and not auth_cookie_secure:
        # A flag of a stand without TLS (.env.e2e) must not get to production with HTTPS.
        raise ImproperlyConfigured('AUTH_COOKIE_SECURE=false допустим только при TLS_MODE=off.')

    return {
        'SECURE_SSL_REDIRECT': ssl_redirect,
        'SECURE_HSTS_SECONDS': hsts_seconds,
        'SECURE_HSTS_INCLUDE_SUBDOMAINS': _flag(env, 'HSTS_INCLUDE_SUBDOMAINS', False),
        'SECURE_HSTS_PRELOAD': _flag(env, 'HSTS_PRELOAD', False),
        'SESSION_COOKIE_SECURE': True,
        'CSRF_COOKIE_SECURE': auth_cookie_secure,
        'SECURE_PROXY_SSL_HEADER': ('HTTP_X_FORWARDED_PROTO', 'https'),
        'X_FRAME_OPTIONS': 'DENY',
        'SECURE_CONTENT_TYPE_NOSNIFF': True,
        'SECURE_REFERRER_POLICY': 'strict-origin-when-cross-origin',
        # The redirect is done by nginx / the load balancer: check --deploy must not require it in Django.
        'SILENCED_SYSTEM_CHECKS': ['security.W008'] if (tls_front and not ssl_redirect) else [],
    }


def csrf_origins_from_site(domain: str, site_url: str, tls_mode: str) -> list[str]:
    """CSRF_TRUSTED_ORIGINS from DOMAIN/SITE_URL if the list is not set explicitly.

    Scheme: https for all modes except off (there http). An empty DOMAIN - take the host from SITE_URL.
    """
    from urllib.parse import urlsplit

    domain = (domain or '').strip()
    scheme = 'http' if (tls_mode or '').strip().lower() == 'off' else 'https'
    if not domain:
        parts = urlsplit(site_url or '')
        if not parts.hostname or parts.hostname == 'localhost':
            return []
        return [f'{parts.scheme}://{parts.netloc}']
    return [f'{scheme}://{domain}']
