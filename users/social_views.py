"""Routes of sign-in through Google and Telegram (9.68).

start and callback are browser navigations, as for Keycloak (users/oidc_views.py): answers are 302 and a
refusal carries only a code, the reason goes to the log. The cabinet and sign-up routes are called by fetch.
An account without a password confirms adding an address or deletion through the same callback (9.94).
A provider that is switched off answers 404.
"""

import hmac
import logging
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from django.core import signing
from django.db import IntegrityError, models, transaction
from django.http import Http404, HttpResponseRedirect
from django.middleware.csrf import rotate_token
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import permissions, serializers, status
from rest_framework.exceptions import Throttled
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from core.links import site_url
from integrations.captcha import require_captcha
from integrations.email import email_configured

from . import oidc, social
from .authentication import enforce_csrf, lock_authenticated_user
from .cookies import EXTERNAL_COOKIE_PATH, SIGNUP_COOKIE, clear_auth_cookies, drop_signup_cookie, set_auth_cookies
from .email_change import request_first_email, reserved_for_undo
from .emails import send_verification_email
from .jwt import issue_refresh
from .models import ExternalIdentity, IdentityProvider
from .oidc_views import safe_next
from .serializers import create_account, require_registration_consents
from .services import AccountDeletionError, schedule_account_deletion

logger = logging.getLogger(__name__)

FLOW_COOKIE = 'afy_ext'
FLOW_SALT = 'users.social.flow'
SIGNUP_SALT = 'users.social.signup'
COOKIE_MAX_AGE = 600
CABINET_PAGE = '/me/security'
SIGNUP_PAGES = {IdentityProvider.GOOGLE: '/register/google', IdentityProvider.TELEGRAM: '/register/telegram'}


class Purpose(models.TextChoices):
    """What the return from the provider does; kept in the signed flow cookie."""

    SIGN_IN = 'sign_in'
    CONNECT = 'connect'
    EMAIL = 'email'
    DELETE = 'delete'


REFUSAL_PAGES = {
    Purpose.SIGN_IN: '/login',
    Purpose.CONNECT: CABINET_PAGE,
    Purpose.EMAIL: f'{CABINET_PAGE}?action=email',
    Purpose.DELETE: '/me/data',
}

NO_PASSWORD_DETAIL = 'Спочатку задайте пароль: «Забули пароль?» на сторінці входу.'  # noqa: S105 - a message to the user, not a password
EMAIL_NOT_VERIFIED_DETAIL = 'Спочатку підтвердіть email за посиланням із листа.'
WRONG_PASSWORD_DETAIL = 'Невірний пароль.'  # noqa: S105 - a message to the user, not a password
ADD_EMAIL_FIRST_DETAIL = 'Спочатку додайте email у розділі «Безпека».'
TELEGRAM_UNAVAILABLE_DETAIL = 'Підтвердження через Telegram для цього акаунта недоступне.'
SIGNUP_EXPIRED_DETAIL = 'Час на реєстрацію минув. Почніть ще раз кнопкою «Увійти через {provider}».'
SIGNUP_TAKEN_DETAILS = {
    IdentityProvider.GOOGLE: (
        'Акаунт із цією адресою вже є. Увійдіть паролем і підключіть Google у кабінеті, розділ «Безпека».'
    ),
    IdentityProvider.TELEGRAM: (
        'Цей Telegram уже підключено до акаунта. Увійдіть кнопкою «Увійти через Telegram».'
    ),
}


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
    separator = '&' if '?' in page else '?'
    return _drop_flow_cookie(HttpResponseRedirect(f'{page}{separator}{query}'))


def begin_confirmation(request, provider, purpose, **extra):
    """Sends a signed-in person to the provider; the flow cookie ties the return to this account and session."""
    url, flow = social.build_auth_request(provider, CABINET_PAGE)
    response = Response({'redirect_url': url})
    _set_signed_cookie(
        response,
        FLOW_COOKIE,
        FLOW_SALT,
        {
            **flow,
            'provider': provider,
            'purpose': purpose,
            'user': request.user.pk,
            'sv': request.user.session_version,
            'sid': social.current_session_id(request),
            **extra,
        },
    )
    return response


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
            return _refuse(self.kwargs['provider'], 'throttled', self.refusal_page())
        return super().handle_exception(exc)

    def refusal_page(self):
        return REFUSAL_PAGES[Purpose.SIGN_IN]


@extend_schema(
    tags=['auth'], summary='Go to Google or Telegram to sign in', request=None, responses={302: None, 404: None}
)
class SocialStartView(_BrowserView):
    throttle_classes = [AnonRateThrottle]  # not the login scope: one sign-in would cost two attempts

    def get(self, request, provider):
        url, flow = social.build_auth_request(provider, safe_next(request.query_params.get('next')))
        response = HttpResponseRedirect(url)
        _set_signed_cookie(
            response, FLOW_COOKIE, FLOW_SALT, {**flow, 'provider': provider, 'purpose': Purpose.SIGN_IN}
        )
        return response


@extend_schema(
    tags=['auth'],
    summary='Return from Google or Telegram',
    description=(
        'Signs in, or finishes what was started from the cabinet: connecting, adding a first email, deleting '
        'the account. A refusal leads to ?auth_error=<code>.'
    ),
    request=None,
    responses={302: None, 404: None},
)
class SocialCallbackView(_BrowserView):
    throttle_classes = [ScopedRateThrottle, AnonRateThrottle]
    throttle_scope = 'login'

    def refusal_page(self):
        flow = _load_signed_cookie(self.request, FLOW_COOKIE, FLOW_SALT) or {}
        return REFUSAL_PAGES.get(flow.get('purpose'), REFUSAL_PAGES[Purpose.SIGN_IN])

    def get(self, request, provider):
        page = REFUSAL_PAGES[Purpose.SIGN_IN]
        try:
            flow = self._load_flow(request, provider)
            page = REFUSAL_PAGES[flow['purpose']]
            self._check_return(request)
            claims = social.claims_from_code(provider, request.query_params['code'], flow)
            if flow['purpose'] == Purpose.CONNECT:
                return self._connect(request, provider, flow, claims)
            if flow['purpose'] == Purpose.EMAIL:
                return self._add_email(flow, claims)
            if flow['purpose'] == Purpose.DELETE:
                return self._delete_account(flow, claims)
            return self._sign_in(request, provider, flow, claims)
        except oidc.OidcError as exc:
            logger.warning('%s %s refused: %s', provider, page, exc.reason)
            return _refuse(provider, exc.code, page)

    def _sign_in(self, request, provider, flow, claims):
        try:
            user = social.find_user(provider, claims)
        except oidc.OidcError as exc:
            if exc.code == 'no_account':
                return self._offer_signup(provider, claims, flow['next'])
            raise
        social.mark_signed_in(provider, user, claims)
        # With a deletion scheduled the only thing to do is to cancel it.
        target = '/me/data' if user.deletion_scheduled_at else flow['next']
        return _signed_in(user, request, _drop_flow_cookie(HttpResponseRedirect(target)))

    @staticmethod
    def _connect(request, provider, flow, claims):
        social.connect(flow, provider, claims, request)
        return _drop_flow_cookie(HttpResponseRedirect(f'{CABINET_PAGE}?{urlencode({"connected": provider})}'))

    @staticmethod
    def _add_email(flow, claims):
        if not (email_configured() and site_url()):
            raise oidc.OidcError('mail_unavailable', 'mail is not configured')

        def lock_owner():
            user = social.confirmed_owner(flow, claims)
            if user.email:
                raise oidc.OidcError('not_allowed', f'user {user.pk}: already has an address')
            return user

        if not request_first_email(lock_owner, flow['new_email']):
            raise oidc.OidcError('mail_unavailable', 'the letter was not queued')
        return _drop_flow_cookie(HttpResponseRedirect(f'{CABINET_PAGE}?email_requested=1'))

    @staticmethod
    def _delete_account(flow, claims):
        with transaction.atomic():
            user = social.confirmed_owner(flow, claims)
            try:
                schedule_account_deletion(user)
            except AccountDeletionError:
                raise oidc.OidcError('not_allowed', f'user {user.pk}: cannot be deleted') from None
        return clear_auth_cookies(_drop_flow_cookie(HttpResponseRedirect('/login?deletion=scheduled')))

    @staticmethod
    def _load_flow(request, provider):
        flow = _load_signed_cookie(request, FLOW_COOKIE, FLOW_SALT)
        if not isinstance(flow, dict) or flow.get('provider') != provider or flow.get('purpose') not in Purpose:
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
    def _offer_signup(provider, claims, next_path):
        """No account yet: nothing is created until the person accepts the terms on our page."""
        if provider == IdentityProvider.GOOGLE:
            email = oidc.verified_email(claims).lower()
            owned = social.google_owns_address(claims)
            name = claims.get('given_name')
        else:  # Telegram gives no address, whatever the token says
            email, owned = None, False
            name = claims.get('given_name') or claims.get('name')
        response = _drop_flow_cookie(HttpResponseRedirect(SIGNUP_PAGES[provider]))
        _set_signed_cookie(
            response,
            SIGNUP_COOKIE,
            SIGNUP_SALT,
            {
                'provider': provider,
                'sub': social.subject_of(provider, claims),
                'email': email,
                'owned': owned,
                'first_name': name[:150] if isinstance(name, str) else '',
                'next': next_path,
            },
        )
        return response


class SignupSerializer(serializers.Serializer):
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    agreed_to_terms = serializers.BooleanField()
    confirmed_age_18 = serializers.BooleanField()
    attribution = serializers.JSONField(required=False, allow_null=True)

    def validate(self, attrs):
        require_registration_consents(attrs)
        return attrs


class SignupView(APIView):
    """The page between a provider and a new account: the same consents and limits as registration."""

    provider = None  # set by as_view in urls.py
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    parser_classes = [JSONParser]

    def initial(self, request, *args, **kwargs):
        _require_enabled(self.provider)
        super().initial(request, *args, **kwargs)

    def get_throttles(self):
        if self.request.method == 'POST':
            self.throttle_scope = 'register'
            return [ScopedRateThrottle(), AnonRateThrottle()]
        return [AnonRateThrottle()]

    def _claims(self, request):
        claims = _load_signed_cookie(request, SIGNUP_COOKIE, SIGNUP_SALT)
        # Both providers share the cookie: one provider's proof is not accepted by the other's route.
        return claims if claims and claims.get('provider') == self.provider else None

    def _expired(self):
        detail = SIGNUP_EXPIRED_DETAIL.format(provider=IdentityProvider(self.provider).label)
        return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)

    @extend_schema(
        tags=['auth'],
        summary='What the provider told about the person signing up',
        responses={200: None, 400: None, 404: None, 429: None},
    )
    def get(self, request):
        claims = self._claims(request)
        if claims is None:
            return self._expired()
        response = Response({name: claims[name] for name in ('email', 'first_name', 'next')})
        response['Cache-Control'] = 'no-store'
        return response

    @extend_schema(
        tags=['auth'],
        summary='Create the account confirmed by the provider',
        request=SignupSerializer,
        responses={201: None, 400: None, 403: None, 404: None, 429: None},
    )
    def post(self, request):
        enforce_csrf(request)
        claims = self._claims(request)
        if claims is None:
            return self._expired()
        require_captcha(request, request.data, point='register')
        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = self._create(claims, data)
        if user is None:
            detail = SIGNUP_TAKEN_DETAILS[self.provider]
            return drop_signup_cookie(Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST))
        if user.email and not user.is_email_verified:
            send_verification_email(user)
        update_last_login(type(user), user)
        return _signed_in(user, request, Response({'next': claims['next']}, status=status.HTTP_201_CREATED))

    def _create(self, claims, data):
        """None if the address or the provider account already has one (a second submit, a parallel request)."""
        email = claims['email']
        # Never looked up without an address: `iexact=None` is IS NULL.
        if email is not None and (
            get_user_model().objects.filter(email__iexact=email).exists() or reserved_for_undo(email)
        ):
            return None
        try:
            with transaction.atomic():
                user = create_account(
                    email=email,
                    password=None,
                    first_name=data.get('first_name', claims['first_name']),
                    is_email_verified=claims['owned'] is True,
                    attribution=data.get('attribution'),
                )
                ExternalIdentity.objects.create(user=user, provider=self.provider, subject=claims['sub'])
        except IntegrityError:
            return None
        return user


class PasswordProofSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, max_length=128)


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
            detail = NO_PASSWORD_DETAIL if request.user.email else ADD_EMAIL_FIRST_DETAIL
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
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
            detail = EMAIL_NOT_VERIFIED_DETAIL if request.user.email else ADD_EMAIL_FIRST_DETAIL
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        refusal = self.password_refusal(request)
        if refusal is not None:
            return refusal
        return begin_confirmation(request, provider, Purpose.CONNECT)


@extend_schema(
    tags=['me'],
    summary='Delete an account without a password: confirm in Telegram',
    request=None,
    responses={
        200: inline_serializer('DeletionRedirect', {'redirect_url': serializers.CharField()}),
        400: None,
        401: None,
        429: None,
    },
)
class DeleteThroughTelegramView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser]
    throttle_classes = [ScopedRateThrottle, UserRateThrottle]
    throttle_scope = 'password_reset'  # as the deletion with a password

    def post(self, request):
        if not social.confirms_in_telegram(request.user):
            return Response({'detail': TELEGRAM_UNAVAILABLE_DETAIL}, status=status.HTTP_400_BAD_REQUEST)
        return begin_confirmation(request, IdentityProvider.TELEGRAM, Purpose.DELETE)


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
