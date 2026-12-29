"""The single place for auth cookie parameters (task 1.3).

access goes to the whole site (Path=/), refresh — only to the auth endpoints (refresh and logout),
so it does not show up in every request. Consequence for 1.4: the Next proxy.ts does not see the refresh
cookie.

The session mark `has_session=1` (task 1.4) — not httpOnly and without a token: the front end uses it
to understand whether it makes sense to call profile/refresh. Without it a guest would make two extra requests
on every page load under the anonymous limit.
"""
from django.conf import settings


def _common():
    return {
        'secure': settings.AUTH_COOKIE_SECURE,
        'httponly': True,
        'samesite': settings.AUTH_COOKIE_SAMESITE,
        'domain': settings.AUTH_COOKIE_DOMAIN,
    }


def _lifetime_seconds(key):
    return int(settings.SIMPLE_JWT[key].total_seconds())


# 9.68: Google's claims waiting for the consents of a new account.
SIGNUP_COOKIE = 'afy_signup'
EXTERNAL_COOKIE_PATH = '/api/v1/auth/external/'


def drop_signup_cookie(response):
    response.delete_cookie(SIGNUP_COOKIE, path=EXTERNAL_COOKIE_PATH, samesite='Lax')
    return response


def set_auth_cookies(response, access, refresh=None):
    response.set_cookie(
        settings.AUTH_COOKIE_ACCESS_NAME, str(access),
        max_age=_lifetime_seconds('ACCESS_TOKEN_LIFETIME'), path='/', **_common(),
    )
    if refresh is not None:
        response.set_cookie(
            settings.AUTH_COOKIE_REFRESH_NAME, str(refresh),
            max_age=_lifetime_seconds('REFRESH_TOKEN_LIFETIME'),
            path=settings.AUTH_COOKIE_REFRESH_PATH, **_common(),
        )
        response.set_cookie(
            settings.AUTH_COOKIE_HINT_NAME, '1',
            max_age=_lifetime_seconds('REFRESH_TOKEN_LIFETIME'), path='/',
            **{**_common(), 'httponly': False},
        )
    # Someone is signed in: a sign-up left unfinished in this browser is over.
    return drop_signup_cookie(response)


def clear_auth_cookies(response):
    # delete_cookie sets Max-Age=0; path and domain must match set_cookie.
    common = _common()
    response.delete_cookie(
        settings.AUTH_COOKIE_ACCESS_NAME, path='/',
        domain=common['domain'], samesite=common['samesite'],
    )
    response.delete_cookie(
        settings.AUTH_COOKIE_REFRESH_NAME, path=settings.AUTH_COOKIE_REFRESH_PATH,
        domain=common['domain'], samesite=common['samesite'],
    )
    response.delete_cookie(
        settings.AUTH_COOKIE_HINT_NAME, path='/',
        domain=common['domain'], samesite=common['samesite'],
    )
    response.delete_cookie(
        settings.AUTH_COOKIE_SSO_HINT_NAME, path='/',
        domain=common['domain'], samesite=common['samesite'],
    )
    # A sign-up left unfinished must not outlive the session it was started next to.
    return drop_signup_cookie(response)


def set_sso_hint_cookie(response):
    """SSO-1 mark: the login was via Keycloak. No token, not httpOnly — the front end reads it on logout."""
    response.set_cookie(
        settings.AUTH_COOKIE_SSO_HINT_NAME, '1',
        max_age=_lifetime_seconds('REFRESH_TOKEN_LIFETIME'), path='/',
        **{**_common(), 'httponly': False},
    )
    return response
