"""Login routes via Keycloak (SSO-1): start -> Keycloak -> callback, and logout.

start and callback are browser redirects, not fetch: the responses are 302, errors are 302 to
/login?sso_error=<code>
without details (the reason goes to the log). logout is a POST with CSRF, answers JSON with the Keycloak
logout address. With OIDC_ENABLED=false all routes return 404.
"""
import hmac
import logging
import re
from urllib.parse import urlencode

from django.conf import settings
from django.core import signing
from django.http import Http404, HttpResponseRedirect
from django.middleware.csrf import rotate_token
from django.utils.http import url_has_allowed_host_and_scheme
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers
from rest_framework.exceptions import Throttled
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from . import oidc
from .authentication import enforce_csrf
from .cookies import clear_auth_cookies, set_auth_cookies, set_sso_hint_cookie
from .jwt import issue_refresh
from .sessions import end_session_of

logger = logging.getLogger(__name__)

FLOW_COOKIE = 'afy_oidc'
FLOW_COOKIE_PATH = '/api/v1/auth/oidc/'
FLOW_COOKIE_SALT = 'users.oidc.flow'
FLOW_MAX_AGE = 600
LOGIN_PAGE = '/login'


def safe_next(value):
    """Only a relative path of its own site, otherwise '/'."""
    if (
        isinstance(value, str) and value.startswith('/') and len(value) <= 500
        and url_has_allowed_host_and_scheme(value, allowed_hosts=set())
    ):
        return value
    return '/'


def _refuse(code):
    response = HttpResponseRedirect(f'{LOGIN_PAGE}?{urlencode({"sso_error": code})}')
    response.delete_cookie(FLOW_COOKIE, path=FLOW_COOKIE_PATH, samesite='Lax')
    return response


class _OidcView(APIView):
    # Public browser redirects: without DRF authentication (its CSRF check does not fit here).
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def initial(self, request, *args, **kwargs):
        if not settings.OIDC_ENABLED:
            raise Http404
        super().initial(request, *args, **kwargs)

    def handle_exception(self, exc):
        # This is a browser redirect: instead of a JSON 429 — a login page with a clear text.
        if isinstance(exc, Throttled):
            return _refuse('throttled')
        return super().handle_exception(exc)


class OidcLogoutSerializer(serializers.Serializer):
    redirect_url = serializers.CharField()


@extend_schema(tags=['auth'], summary='SSO: go to Keycloak login', request=None, responses={302: None, 404: None})
class OidcStartView(_OidcView):
    # The limit also applies without nginx (dev, direct access to the backend). Not the login scope: otherwise one
    # login spends two attempts.
    throttle_classes = [AnonRateThrottle]

    def get(self, request):
        url, flow = oidc.build_auth_request(safe_next(request.query_params.get('next')))
        response = HttpResponseRedirect(url)
        # Lax, not AUTH_COOKIE_SAMESITE: the return from Keycloak is a cross-site navigation, a Strict cookie will not
        # be sent.
        response.set_cookie(
            FLOW_COOKIE, signing.dumps(flow, salt=FLOW_COOKIE_SALT),
            max_age=FLOW_MAX_AGE, path=FLOW_COOKIE_PATH,
            secure=settings.AUTH_COOKIE_SECURE, httponly=True, samesite='Lax',
        )
        return response


@extend_schema(
    tags=['auth'], summary='SSO: return from Keycloak',
    description='Sets the httpOnly cookies access/refresh and leads to next; on refusal — to /login?sso_error=<code>.',
    request=None, responses={302: None, 404: None},
)
class OidcCallbackView(_OidcView):
    throttle_classes = [ScopedRateThrottle, AnonRateThrottle]
    throttle_scope = 'login'

    def get(self, request):
        try:
            flow = self._load_flow(request)
            claims = oidc.verify_id_token(
                oidc.exchange_code(request.query_params.get('code', ''), flow['code_verifier']),
                flow['nonce'],
            )
            user = oidc.find_user(claims)
        except oidc.OidcError as exc:
            logger.warning('SSO sign-in refused: %s', exc.reason)
            return _refuse(exc.code)
        oidc.mark_signed_in(user, claims)
        refresh = issue_refresh(user, request)
        rotate_token(request)  # a new csrftoken for the new session, as with a password login
        response = HttpResponseRedirect(flow['next'])
        response.delete_cookie(FLOW_COOKIE, path=FLOW_COOKIE_PATH, samesite='Lax')
        set_sso_hint_cookie(response)
        return set_auth_cookies(response, refresh.access_token, refresh)

    @staticmethod
    def _load_flow(request):
        error = request.query_params.get('error')
        if error:
            # The user pressed "Cancel" or Keycloak refused: we do not go to the token endpoint.
            code = 'cancelled' if error == 'access_denied' else 'failed'
            raise oidc.OidcError(code, f'Keycloak error: {re.sub(r"[^a-z_]", "", error)[:50]}')
        raw = request.COOKIES.get(FLOW_COOKIE)
        if not raw:
            raise oidc.OidcError('failed', 'no flow cookie')
        try:
            flow = signing.loads(raw, salt=FLOW_COOKIE_SALT, max_age=FLOW_MAX_AGE)
        except signing.BadSignature:  # and SignatureExpired
            raise oidc.OidcError('failed', 'bad or expired flow cookie') from None
        state = request.query_params.get('state', '')
        if not isinstance(flow, dict) or not hmac.compare_digest(str(flow.get('state', '')).encode(), state.encode()):
            raise oidc.OidcError('failed', 'state mismatch')
        if not request.query_params.get('code'):
            raise oidc.OidcError('failed', 'no code')
        return flow


@extend_schema(
    tags=['auth'], summary='SSO: log out of Keycloak too',
    description='Revokes the refresh, deletes cookies, returns `redirect_url` (Keycloak logout URL). Needs X-CSRFToken.',
    request=None, responses={200: OidcLogoutSerializer, 403: None, 404: None},
)
class OidcLogoutView(_OidcView):
    """POST with CSRF, called by fetch: a GET could be fired by any third-party link or image (10.26)."""
    parser_classes = [JSONParser]

    def handle_exception(self, exc):
        return APIView.handle_exception(self, exc)  # called by fetch: a plain 429, not a redirect to /login

    def post(self, request):
        enforce_csrf(request)
        # Usually the refresh was already revoked by POST token/logout/; if that did not arrive — we revoke it here.
        raw = request.COOKIES.get(settings.AUTH_COOKIE_REFRESH_NAME)
        if raw:
            try:
                token = RefreshToken(raw)
                end_session_of(token)
                token.blacklist()
            except TokenError:
                pass  # expired or already in the blacklist
        response = Response({'redirect_url': oidc.keycloak_logout_url()})
        return clear_auth_cookies(response)
