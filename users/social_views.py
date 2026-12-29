"""Routes of sign-in through Google and Telegram (9.68).

start and callback are browser navigations, as for Keycloak (users/oidc_views.py): answers are 302 and a
refusal carries only a code, the reason goes to the log. The cabinet and sign-up routes are called by fetch.
A provider that is switched off answers 404.
"""

import hmac
import logging
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from django.core import signing
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponseRedirect
from django.middleware.csrf import rotate_token
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import permissions, serializers, status
from rest_framework.exceptions import Throttled
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from integrations.captcha import require_captcha

from . import oidc, social
from .authentication import enforce_csrf, lock_authenticated_user
from .cookies import EXTERNAL_COOKIE_PATH, SIGNUP_COOKIE, drop_signup_cookie, set_auth_cookies
from .email_change import reserved_for_undo
from .emails import send_verification_email
from .jwt import issue_refresh
from .models import ExternalIdentity, IdentityProvider
from .oidc_views import safe_next
from .serializers import create_account, require_registration_consents

logger = logging.getLogger(__name__)

FLOW_COOKIE = 'afy_ext'
FLOW_SALT = 'users.social.flow'
SIGNUP_SALT = 'users.social.signup'
COOKIE_MAX_AGE = 600
CABINET_PAGE = '/me/security'
SIGNUP_PAGE = '/register/google'

NO_PASSWORD_DETAIL = 'Спочатку задайте пароль: «Забули пароль?» на сторінці входу.'  # noqa: S105 - a message to the user, not a password
EMAIL_NOT_VERIFIED_DETAIL = 'Спочатку підтвердіть email за посиланням із листа.'
WRONG_PASSWORD_DETAIL = 'Невірний пароль.'  # noqa: S105 - a message to the user, not a password
SIGNUP_EXPIRED_DETAIL = 'Час на реєстрацію минув. Почніть ще раз кнопкою «Увійти через Google».'
EMAIL_TAKEN_DETAIL = 'Акаунт із цією адресою вже є. Увійдіть паролем і підключіть Google у кабінеті, розділ «Безпека».'


def _set_signed_cookie(response, name, salt, value):
    # Lax, not AUTH_COOKIE_SAMESITE: the return from the provider is a cross-site navigation.
    response.set_cookie(
        name,
        signing.dumps(value, salt=salt),
        max_age=COOKIE_MAX_AGE,
        path=EXTERNAL_COOKIE_PATH,
        secure=settings.AUTH_COOKIE_SECURE,
        httponly=True,
        samesite='Lax',
    )


def _load_signed_cookie(request, name, salt):
    raw = request.COOKIES.get(name)
    if not raw:
        return None
    try:
        return signing.loads(raw, salt=salt, max_age=COOKIE_MAX_AGE)
    except signing.BadSignature:  # and SignatureExpired
        return None


def _drop_flow_cookie(response):
    response.delete_cookie(FLOW_COOKIE, path=EXTERNAL_COOKIE_PATH, samesite='Lax')
    return response


def _refuse(provider, code, page='/login'):
    query = urlencode({'auth_error': code, 'provider': provider})
    return _drop_flow_cookie(HttpResponseRedirect(f'{page}?{query}'))


def _require_enabled(provider):
    if not social.is_enabled(provider):
        raise Http404


def _signed_in(user, request, response):
    refresh = issue_refresh(user, request)
    rotate_token(request)  # a new csrftoken for the new session, as at password sign-in
    return set_auth_cookies(response, refresh.access_token, refresh)


class _BrowserView(APIView):
    """A navigation of the browser: no DRF authentication, its CSRF check does not belong here."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def initial(self, request, *args, **kwargs):
        _require_enabled(kwargs['provider'])
        super().initial(request, *args, **kwargs)

    def handle_exception(self, exc):
        if isinstance(exc, Throttled):
            return _refuse(self.kwargs['provider'], 'throttled')
        return super().handle_exception(exc)


@extend_schema(
    tags=['auth'], summary='Go to Google or Telegram to sign in', request=None, responses={302: None, 404: None}
)
class SocialStartView(_BrowserView):
    throttle_classes = [AnonRateThrottle]  # not the login scope: one sign-in would cost two attempts

    def get(self, request, provider):
        url, flow = social.build_auth_request(provider, safe_next(request.query_params.get('next')))
        response = HttpResponseRedirect(url)
        _set_signed_cookie(response, FLOW_COOKIE, FLOW_SALT, {**flow, 'provider': provider})
        return response


@extend_schema(
    tags=['auth'],
    summary='Return from Google or Telegram',
    description='Signs in, or finishes connecting from the cabinet. A refusal leads to ?auth_error=<code>.',
    request=None,
    responses={302: None, 404: None},
)
class SocialCallbackView(_BrowserView):
    throttle_classes = [ScopedRateThrottle, AnonRateThrottle]
    throttle_scope = 'login'

    def get(self, request, provider):
        page = '/login'
        try:
            flow = self._load_flow(request, provider)
            connecting = 'user' in flow
            if connecting:
                page = CABINET_PAGE
            self._check_return(request)
            claims = social.claims_from_code(provider, request.query_params['code'], flow)
            if connecting:
                social.connect(flow, provider, claims, request)
                return _drop_flow_cookie(
                    HttpResponseRedirect(f'{CABINET_PAGE}?{urlencode({"connected": provider})}'),
                )
            try:
                user = social.find_user(provider, claims)
            except oidc.OidcError as exc:
                if provider == IdentityProvider.GOOGLE and exc.code == 'no_account':
                    return self._offer_signup(claims, flow['next'])
                raise
        except oidc.OidcError as exc:
            logger.warning('%s sign-in refused: %s', provider, exc.reason)
            return _refuse(provider, exc.code, page)
        social.mark_signed_in(provider, user, claims)
        response = _drop_flow_cookie(HttpResponseRedirect(flow['next']))
        return _signed_in(user, request, response)

    @staticmethod
    def _load_flow(request, provider):
        flow = _load_signed_cookie(request, FLOW_COOKIE, FLOW_SALT)
        if not isinstance(flow, dict) or flow.get('provider') != provider:
            raise oidc.OidcError('failed', 'no, bad or expired flow cookie')
        state = request.query_params.get('state', '')
        if not hmac.compare_digest(str(flow.get('state', '')).encode(), state.encode()):
            raise oidc.OidcError('failed', 'state mismatch')
        return flow

    @staticmethod
    def _check_return(request):
        error = request.query_params.get('error')
        if error:
            raise oidc.OidcError('cancelled' if error == 'access_denied' else 'failed', 'the provider refused')
        if not request.query_params.get('code'):
            raise oidc.OidcError('failed', 'no code')

    @staticmethod
    def _offer_signup(claims, next_path):
        """No account yet: nothing is created until the person accepts the terms on our page."""
        given_name = claims.get('given_name')
        response = _drop_flow_cookie(HttpResponseRedirect(SIGNUP_PAGE))
        _set_signed_cookie(
            response,
            SIGNUP_COOKIE,
            SIGNUP_SALT,
            {
                'sub': claims['sub'],
                'email': oidc.verified_email(claims).lower(),
                'owned': social.google_owns_address(claims),
                'first_name': given_name[:150] if isinstance(given_name, str) else '',
                'next': next_path,
            },
        )
        return response


class GoogleSignupSerializer(serializers.Serializer):
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    agreed_to_terms = serializers.BooleanField()
    confirmed_age_18 = serializers.BooleanField()
    attribution = serializers.JSONField(required=False, allow_null=True)

    def validate(self, attrs):
        require_registration_consents(attrs)
        return attrs


class GoogleSignupView(APIView):
    """The page between Google and a new account: the same consents and limits as registration."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    parser_classes = [JSONParser]

    def initial(self, request, *args, **kwargs):
        _require_enabled(IdentityProvider.GOOGLE)
        super().initial(request, *args, **kwargs)

    def get_throttles(self):
        if self.request.method == 'POST':
            self.throttle_scope = 'register'
            return [ScopedRateThrottle(), AnonRateThrottle()]
        return [AnonRateThrottle()]

    @staticmethod
    def _claims(request):
        return _load_signed_cookie(request, SIGNUP_COOKIE, SIGNUP_SALT)

    @extend_schema(
        tags=['auth'],
        summary='What Google told about the person signing up',
        responses={200: None, 400: None, 404: None, 429: None},
    )
    def get(self, request):
        claims = self._claims(request)
        if claims is None:
            return Response({'detail': SIGNUP_EXPIRED_DETAIL}, status=status.HTTP_400_BAD_REQUEST)
        response = Response({name: claims[name] for name in ('email', 'first_name', 'next')})
        response['Cache-Control'] = 'no-store'
        return response

    @extend_schema(
        tags=['auth'],
        summary='Create the account confirmed by Google',
        request=GoogleSignupSerializer,
        responses={201: None, 400: None, 403: None, 404: None, 429: None},
    )
    def post(self, request):
        enforce_csrf(request)
        claims = self._claims(request)
        if claims is None:
            return Response({'detail': SIGNUP_EXPIRED_DETAIL}, status=status.HTTP_400_BAD_REQUEST)
        require_captcha(request, request.data, point='register')
        serializer = GoogleSignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = self._create(claims, data)
        if user is None:
            return drop_signup_cookie(Response({'detail': EMAIL_TAKEN_DETAIL}, status=status.HTTP_400_BAD_REQUEST))
        if not user.is_email_verified:
            send_verification_email(user)
        update_last_login(type(user), user)
        return _signed_in(user, request, Response({'next': claims['next']}, status=status.HTTP_201_CREATED))

    @staticmethod
    def _create(claims, data):
        """None if the address or this Google account already has one (a second submit, a parallel request)."""
        email = claims['email']
        if get_user_model().objects.filter(email__iexact=email).exists() or reserved_for_undo(email):
            return None
        try:
            with transaction.atomic():
                user = create_account(
                    email=email,
                    password=None,
                    first_name=data.get('first_name', claims['first_name']),
                    is_email_verified=claims.get('owned') is True,
                    attribution=data.get('attribution'),
                )
                ExternalIdentity.objects.create(user=user, provider=IdentityProvider.GOOGLE, subject=claims['sub'])
        except IntegrityError:
            return None
        return user


class PasswordProofSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, max_length=128, trim_whitespace=False)


class _CabinetView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser]
    throttle_classes = [ScopedRateThrottle, UserRateThrottle]
    throttle_scope = 'password_reset'  # guessing the password with a stolen session

    def initial(self, request, *args, **kwargs):
        _require_enabled(kwargs['provider'])
        super().initial(request, *args, **kwargs)

    def password_refusal(self, request):
        """As for an email change: a new or removed way to sign in needs the password."""
        if not request.user.has_usable_password():
            return Response({'detail': NO_PASSWORD_DETAIL}, status=status.HTTP_400_BAD_REQUEST)
        serializer = PasswordProofSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not request.user.check_password(serializer.validated_data['password']):
            return Response({'password': [WRONG_PASSWORD_DETAIL]}, status=status.HTTP_400_BAD_REQUEST)
        return None


@extend_schema(
    tags=['me'],
    summary='Connected ways to sign in',
    responses={200: None, 401: None, 404: None},
)
class IdentityListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        methods = social.connected_methods(request.user)
        if not methods:
            raise Http404
        return Response({'has_password': request.user.has_usable_password(), 'methods': methods})


@extend_schema(
    tags=['me'],
    summary='Start connecting Google or Telegram',
    request=PasswordProofSerializer,
    responses={
        200: inline_serializer('ConnectRedirect', {'redirect_url': serializers.CharField()}),
        400: None,
        401: None,
        404: None,
        429: None,
    },
)
class ConnectView(_CabinetView):
    def post(self, request, provider):
        if not request.user.is_email_verified:
            return Response({'detail': EMAIL_NOT_VERIFIED_DETAIL}, status=status.HTTP_400_BAD_REQUEST)
        refusal = self.password_refusal(request)
        if refusal is not None:
            return refusal
        url, flow = social.build_auth_request(provider, CABINET_PAGE)
        response = Response({'redirect_url': url})
        _set_signed_cookie(
            response,
            FLOW_COOKIE,
            FLOW_SALT,
            {
                **flow,
                'provider': provider,
                'user': request.user.pk,
                'sv': request.user.session_version,
                'sid': social.current_session_id(request),
            },
        )
        return response


@extend_schema(
    tags=['me'],
    summary='Disconnect Google or Telegram',
    request=PasswordProofSerializer,
    responses={204: None, 400: None, 401: None, 404: None, 429: None},
)
class DisconnectView(_CabinetView):
    def post(self, request, provider):
        refusal = self.password_refusal(request)
        if refusal is not None:
            return refusal
        with transaction.atomic():
            user = lock_authenticated_user(request.user)
            if not social.disconnect(user, provider, request):
                raise Http404
        return Response(status=status.HTTP_204_NO_CONTENT)
