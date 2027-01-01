import json
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ObjectDoesNotExist
from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.middleware.csrf import rotate_token
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema, extend_schema_view, inline_serializer
from rest_framework import generics, permissions, status
from rest_framework import serializers as drf_serializers
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, BaseThrottle, ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from core.admin_code import email_is_second_factor
from core.links import site_url
from core.throttles import PageDataMixin
from core.uploads import ImageUploadError
from integrations.base import MODE_DEMO
from integrations.captcha import captcha_public_config, require_captcha
from integrations.email import EMAIL_UNAVAILABLE_DETAIL, EmailProvider, email_configured
from telegram_bot.models import unlink_telegram

from . import avatars, lockout, social
from .authentication import enforce_csrf, lock_authenticated_user
from .cookies import clear_auth_cookies, set_auth_cookies
from .email_change import (
    NoticeNotQueued,
    cancel_email_change,
    confirm_email_change,
    expires_at,
    pending_change,
    request_email_change,
    reserved_for_undo,
    undo_email_change,
)
from .emails import send_already_registered_email, send_verification_email
from .export import build_user_export
from .jwt import (
    TokenObtainPairSerializer,
    TokenRefreshSerializer,
    VersionedRefreshToken,
    issue_refresh,
)
from .models import CustomUser, DealerApplication, EmailChangeRequest, IdentityProvider, TrustedShop, UserSession
from .permissions import IsEmailVerified
from .serializers import (
    AccountDeleteSerializer,
    DealerApplicationCreateSerializer,
    DealerApplicationSerializer,
    EmailChangeSerializer,
    EmailChangeTokenSerializer,
    NewEmailSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    RegisterSerializer,
    TrustedShopSerializer,
    UserProfileSerializer,
)
from .services import (
    AccountDeletionError,
    DuplicatePendingError,
    apply_for_dealer,
    cancel_account_deletion,
    revoke_all_sessions,
    schedule_account_deletion,
)
from .sessions import SESSION_ID_CLAIM, active_sessions, end_session_of
from .social_views import Purpose, begin_confirmation
from .tasks import send_password_reset_email_task
from .throttles import EmailLinkThrottle, consume_email_slot
from .tokens import email_verification_token

logger = logging.getLogger(__name__)


def _refresh_from_request(request):
    """refresh from the body (Bearer clients, transitional front end) or from the httpOnly cookie.

    The body takes precedence: the browser does not substitute it itself, so no CSRF is needed.
    The browser sends the cookie itself — then CSRF is checked (step 5 of task 1.3).
    """
    body = request.data.get('refresh') if hasattr(request.data, 'get') else None
    if body:
        return body
    cookie = request.COOKIES.get(settings.AUTH_COOKIE_REFRESH_NAME)
    if cookie:
        enforce_csrf(request)
    return cookie


def _token_body(data):
    if settings.AUTH_TOKENS_IN_BODY:
        return {'ok': True, **data}
    return {'ok': True}


@extend_schema(
    tags=['auth'],
    summary='Get JWT (login)',
    description=(
        'Sets the httpOnly cookies `access` and `refresh`. No tokens in the body '
        '(AUTH_TOKENS_IN_BODY=False since task 1.4). Accepts only JSON.'
    ),
)
class CookieTokenObtainView(TokenObtainPairView):
    # Login CSRF: a guest has no CSRF token yet, and SameSite=Lax does not stop the browser
    # from ACCEPTING Set-Cookie after a cross-site HTML form. JSON only: a foreign
    # site will not send it without a CORS preflight, and the preflight is cut off by the CORS whitelist.
    serializer_class = TokenObtainPairSerializer
    parser_classes = [JSONParser]
    # Scoped limit by IP on top of the general anon/user (values — THROTTLE_LOGIN_RATE).
    throttle_classes = [ScopedRateThrottle, AnonRateThrottle, UserRateThrottle]
    throttle_scope = 'login'

    def post(self, request, *args, **kwargs):
        email = request.data.get('email') if hasattr(request.data, 'get') else None
        email = email if isinstance(email, str) else ''
        # Order of checks: throttle → lock → captcha → take an attempt → password.
        retry_after, count = None, 0
        if email:
            retry_after = lockout.is_locked(email)
        if not retry_after:
            # Captcha: always with CAPTCHA_ON_LOGIN, otherwise after N failures per account (counter 1.5).
            failures = lockout.failure_count(email) if email else 0
            if settings.CAPTCHA_ON_LOGIN or failures >= settings.CAPTCHA_LOGIN_AFTER_FAILURES:
                require_captcha(request, request.data, point='login', extra={'captcha_required': True})
            if email:
                count, retry_after = lockout.reserve_attempt(email, BaseThrottle().get_ident(request))
        if retry_after:
            response = Response(
                {'detail': 'Забагато спроб. Спробуйте пізніше.', 'retry_after': retry_after},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
            response['Retry-After'] = str(retry_after)
            return response
        serializer = self.get_serializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except AuthenticationFailed as exc:
            # The same for an existing and a non-existing email; the attempt is already taken.
            return Response(
                {
                    'detail': exc.detail,
                    # account_blocked (1.13) — only with the correct password; otherwise the general no_active_account.
                    'code': exc.get_codes(),
                    'captcha_required': count >= settings.CAPTCHA_LOGIN_AFTER_FAILURES,
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )
        except TokenError as exc:
            raise InvalidToken(exc.args[0]) from exc
        if email:
            lockout.reset(email)
        data = serializer.validated_data
        rotate_token(request)  # a new csrftoken for the new session, as django.contrib.auth.login
        response = Response(_token_body(data), status=status.HTTP_200_OK)
        return set_auth_cookies(response, data['access'], data['refresh'])


@extend_schema(
    tags=['auth'],
    summary='Refresh the access token',
    description=(
        'refresh — from the body or from the cookie (then the X-CSRFToken header is needed). '
        'The old refresh goes to the blacklist, new tokens are set in the cookie.'
    ),
)
class CookieTokenRefreshView(TokenRefreshView):
    serializer_class = TokenRefreshSerializer
    parser_classes = [JSONParser]
    throttle_classes = [ScopedRateThrottle, AnonRateThrottle, UserRateThrottle]
    throttle_scope = 'refresh'

    def post(self, request, *args, **kwargs):
        refresh = _refresh_from_request(request)
        serializer = self.get_serializer(data={'refresh': refresh or ''})
        try:
            serializer.is_valid(raise_exception=True)
        except (TokenError, ValidationError, AuthenticationFailed, ObjectDoesNotExist):
            # ObjectDoesNotExist: SimpleJWT 5.5 looks up the user via .get() — a deleted one gives 500.
            response = Response(
                {'detail': 'Сесія завершилась. Увійдіть знову.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )
            return clear_auth_cookies(response)
        data = serializer.validated_data
        response = Response(_token_body(data), status=status.HTTP_200_OK)
        return set_auth_cookies(response, data['access'], data.get('refresh'))


@extend_schema(
    tags=['auth'],
    summary='Log out (revoke the refresh token)',
    description=(
        'refresh — from the body or from the cookie. Works even with an expired access. If the user '
        'is authenticated, the refresh must belong to them. Cookies are deleted in any case.'
    ),
    request=None,
    responses={200: None, 400: None},
)
class LogoutView(APIView):
    permission_classes = [permissions.AllowAny]
    parser_classes = [JSONParser]  # otherwise a cross-site form wipes the victim's cookie

    def post(self, request):
        refresh = _refresh_from_request(request)
        if not refresh:
            response = Response({'detail': 'Сесію вже завершено.'}, status=status.HTTP_400_BAD_REQUEST)
            return clear_auth_cookies(response)
        try:
            token = RefreshToken(refresh)
        except TokenError:
            response = Response({'detail': 'Сесію вже завершено.'}, status=status.HTTP_400_BAD_REQUEST)
            return clear_auth_cookies(response)
        # 01-S13: a stranger's refresh is not revoked.
        if request.user.is_authenticated and str(token.get('user_id')) != str(request.user.pk):
            response = Response({'detail': 'Невірний токен сесії.'}, status=status.HTTP_400_BAD_REQUEST)
            return clear_auth_cookies(response)
        end_session_of(token)
        try:
            token.blacklist()
        except TokenError:
            pass  # already in the blacklist — the result is the same
        return clear_auth_cookies(Response({'ok': True}))


@extend_schema(
    tags=['auth'],
    summary='Issue a CSRF cookie',
    description='Sets the `csrftoken` cookie (not httpOnly). The front end sends its value in the `X-CSRFToken` header.',
    request=None,
    responses={204: None},
)
@method_decorator(ensure_csrf_cookie, name='get')
class CsrfView(PageDataMixin, APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=['auth'], summary='Register a new user')
class RegisterView(generics.CreateAPIView):
    queryset = CustomUser.objects.all()
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle, AnonRateThrottle, UserRateThrottle]
    throttle_scope = 'register'

    def create(self, request, *args, **kwargs):
        require_captcha(request, request.data, point='register')
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        # 01-S11: for a busy email we answer the same as for a new one; the owner gets a separate email.
        # The password hash is computed for a busy email too: the response does not reveal the account's existence by
        # time.
        existing = CustomUser.objects.filter(email__iexact=data['email']).first()
        # An address its previous owner can still take back is answered like a taken one, with no letter.
        reserved = existing is None and reserved_for_undo(data['email'])
        if existing is None and not reserved:
            try:
                with transaction.atomic():
                    user = serializer.save()
            except IntegrityError:  # race of two registrations of one email: we answer as for a busy one
                existing = CustomUser.objects.filter(email__iexact=data['email']).first()
            else:
                send_verification_email(user)
        if existing is not None or reserved:
            make_password(data['password'])
            # D4: a limit on emails per address, the same response
            if existing is not None and consume_email_slot(data['email'], 'exists'):
                send_already_registered_email(existing)
        body = {key: data.get(key, '') for key in ('email', 'first_name', 'last_name', 'phone')}
        # A8: "mail is not configured" is a property of the server, the same for a new and a busy email (the account
        # is not revealed).
        body['email_sent'] = bool(
            email_configured() and site_url() and EmailProvider().mode != MODE_DEMO
        )
        return Response(body, status=status.HTTP_201_CREATED)


@extend_schema(
    tags=['auth'],
    summary='Confirm the email via the link from the email',
    request={'application/json': {'type': 'object', 'properties': {
        'uid': {'type': 'string'}, 'token': {'type': 'string'}}, 'required': ['uid', 'token']}},
    responses={200: None, 400: None},
)
class VerifyEmailView(APIView):
    permission_classes = [permissions.AllowAny]
    # Part of registration: DRF's own classes, so it stays closed when the cache is down (the defaults open).
    throttle_classes = [AnonRateThrottle, UserRateThrottle]
    authentication_classes = []  # without a cookie session: no CSRF needed, the link opens from anywhere
    parser_classes = [JSONParser]

    def post(self, request):
        invalid = Response(
            {'detail': 'Посилання недійсне або термін його дії минув.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
        uid = request.data.get('uid') if hasattr(request.data, 'get') else None
        token = request.data.get('token') if hasattr(request.data, 'get') else None
        if not isinstance(uid, str) or not isinstance(token, str):
            return invalid
        try:
            user = get_user_model().objects.get(pk=force_str(urlsafe_base64_decode(uid)))
        except (TypeError, ValueError, OverflowError, ObjectDoesNotExist):
            return invalid
        if not email_verification_token.check_token(user, token):
            return invalid
        user.is_email_verified = True
        user.save(update_fields=['is_email_verified'])
        return Response({'ok': True})


@extend_schema(
    tags=['auth'],
    summary='Send the confirmation email again',
    request=None,
    responses={200: None, 429: None, 503: None},
)
class ResendVerificationView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'verify_resend'

    def post(self, request):
        if not request.user.is_email_verified:
            if not email_configured():
                return Response(
                    {'detail': EMAIL_UNAVAILABLE_DETAIL, 'configured': False},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            send_verification_email(request.user)
        return Response({'ok': True})


RESET_REQUESTED_DETAIL = 'Якщо акаунт із такою адресою існує, ми надіслали на неї лист із посиланням.'


@extend_schema(
    tags=['auth'],
    summary='Request a password reset',
    description=(
        'Always 200 with one text, whether an account exists or not. Order: throttle password_reset -> '
        'honeypot -> captcha (400 captcha_failed) -> only then the user search and the email.'
    ),
    request=PasswordResetRequestSerializer,
    responses={200: None, 400: None, 429: None, 503: None},
)
class PasswordResetRequestView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []  # a guest; a stranger's cookie session must not require CSRF
    parser_classes = [JSONParser]
    throttle_classes = [ScopedRateThrottle, AnonRateThrottle]
    throttle_scope = 'password_reset'

    def post(self, request):
        require_captcha(request, request.data, point='password_reset')
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # The mail state is common for all addresses, so the response does not reveal whether an account exists.
        if not email_configured():
            return Response(
                {'detail': EMAIL_UNAVAILABLE_DETAIL, 'configured': False},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        # D4 (1.17): a limit on emails per address. Over the limit — the same response without an email (not 429:
        # otherwise the response code shows that someone already wrote to the address). The slot is taken also for
        # others' addresses.
        if not consume_email_slot(serializer.validated_data['email']):
            return Response({'detail': RESET_REQUESTED_DETAIL})
        # Always the same action; the user search is in the task, not in the request.
        try:
            send_password_reset_email_task.delay(serializer.validated_data['email'])
        except Exception as exc:  # broker unavailable: the same response to the client, to the log — without email
            logger.error('Failed to queue the password_reset email: %s', type(exc).__name__)
        return Response({'detail': RESET_REQUESTED_DETAIL})


@extend_schema(
    tags=['auth'],
    summary='Set a new password via the link from the email',
    request=PasswordResetConfirmSerializer,
    responses={200: None, 400: None, 429: None},
)
class PasswordResetConfirmView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    parser_classes = [JSONParser]
    throttle_classes = [ScopedRateThrottle, AnonRateThrottle]
    throttle_scope = 'password_reset'  # no captcha: the token from the email is a secret and one-time

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            # Checked again under the lock: an undo of an email change may have run since the validation.
            user = get_user_model().objects.select_for_update().get(pk=serializer.validated_data['user'].pk)
            if not default_token_generator.check_token(user, serializer.validated_data['token']):
                raise ValidationError({'detail': [serializer.INVALID_LINK]})
            user.set_password(serializer.validated_data['new_password'])
            user.save(update_fields=['password'])  # revocation of sessions — in CustomUser.save (D1, exactly one shift)
            # Whoever got in before the reset must not keep a way in that needs no password, nor the chat
            # that receives the account's messages and confirmed its phone.
            chat_unlinked = unlink_telegram(user.pk)
            social.disconnect_all(
                user, reason=social.RemovalReason.PASSWORD_RESET, actor=user, request=request,
                chat_unlinked=chat_unlinked,
            )
        lockout.reset(user.email)  # the owner confirmed the mail: the login lock is lifted
        return clear_auth_cookies(Response({'ok': True, 'telegram_unlinked': chat_unlinked}))


@extend_schema(
    tags=['auth'],
    summary='Change the password (revokes all sessions, a new cookie pair for the current device)',
    request=PasswordChangeSerializer,
    responses={200: None, 400: None, 401: None, 429: None},
)
class PasswordChangeView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'password_reset'  # brute force of the old password with a stolen session

    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            user = lock_authenticated_user(request.user)
            if not user.check_password(serializer.validated_data['old_password']):
                raise ValidationError({'old_password': [serializer.WRONG_OLD_PASSWORD]})
            user.set_password(serializer.validated_data['new_password'])
            user.save(update_fields=['password'])  # revocation of sessions — in CustomUser.save (D1, exactly one shift)
            if serializer.validated_data['disconnect_sign_in_methods']:
                social.disconnect_all(
                    user, reason=social.RemovalReason.PASSWORD_CHANGE, actor=user, request=request,
                )
        refresh = issue_refresh(user, request)
        response = Response(_token_body({'access': str(refresh.access_token), 'refresh': str(refresh)}))
        return set_auth_cookies(response, refresh.access_token, refresh)


STAFF_EMAIL_CHANGE_DETAIL = (
    'На адресу працівника приходить код входу в керування, тому її змінює лише адміністратор в адмінці.'
)
EMAIL_CHANGE_REQUESTED_DETAIL = (
    'Ми надіслали лист на нову адресу. Email зміниться лише після підтвердження за посиланням із нього. '
    'Якщо листа немає за кілька хвилин, перевірте «Спам» і правильність адреси. '
    'Можливо, ця адреса вже використовується: тоді вкажіть іншу.'
)
NO_PASSWORD_DETAIL = 'Спочатку задайте пароль: «Забули пароль?» на сторінці входу.'  # noqa: S105 - a message to the user, not a password
# The reset by letter proves the owner of the address: an open session alone must not delete the account.
NO_PASSWORD_DELETE_DETAIL = (
    'Щоб видалити акаунт, спочатку задайте пароль: вийдіть і натисніть «Забули пароль?» на сторінці входу. '  # noqa: S105 - a message to the user
    'Після цього вхід через Google і Telegram буде відключено, а всі пристрої виведено з акаунта. '
    'Увійдіть із новим паролем і повторіть видалення.'
)
# An account without an address (9.94) cannot reset a password.
NO_WAY_TO_ADD_EMAIL_DETAIL = 'Додати email зараз неможливо. Зверніться до підтримки.'
TELEGRAM_DELETE_DETAIL = 'Щоб видалити акаунт без email, підтвердіть видалення в Telegram.'
EMAIL_CHANGE_INVALID_LINK = 'Посилання недійсне або термін його дії минув.'


class EmailChangeView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser]

    def get_throttles(self):
        # Guessing the password with a stolen session: same limit as a password change.
        if self.request.method == 'POST':
            self.throttle_scope = 'password_reset'
            return [ScopedRateThrottle()]
        return super().get_throttles()

    @extend_schema(tags=['auth'], summary='Pending email change', responses={200: None, 401: None})
    def get(self, request):
        change = pending_change(request.user)
        return Response({
            'pending': None if change is None else
            {'new_email': change.new_email, 'expires_at': expires_at(change).isoformat()},
            'has_password': request.user.has_usable_password(),
        })

    @extend_schema(
        tags=['auth'], summary='Request an email change (double confirmation)',
        # Documentation only: which of the two serializers validates depends on the account.
        request=inline_serializer('EmailChangePost', {
            'new_email': drf_serializers.EmailField(),
            'password': drf_serializers.CharField(
                required=False,
                help_text='Required when the account has a password. Without one, send only `new_email`.'),
        }),
        responses={
            200: inline_serializer('EmailChangeStarted', {
                'detail': drf_serializers.CharField(
                    required=False, help_text='With a password: the letter has been requested.'),
                'redirect_url': drf_serializers.URLField(
                    required=False, help_text='Without a password: confirm in Telegram at this address.'),
            }),
            400: None, 401: None, 429: None, 503: None,
        },
    )
    def post(self, request):
        if email_is_second_factor(request.user):
            return Response({'detail': STAFF_EMAIL_CHANGE_DETAIL}, status=status.HTTP_400_BAD_REQUEST)
        # Without a password a first address is confirmed in Telegram (9.94): an open session alone must not add one.
        by_telegram = not request.user.has_usable_password()
        if by_telegram:
            if request.user.email:
                return Response({'detail': NO_PASSWORD_DETAIL}, status=status.HTTP_400_BAD_REQUEST)
            if not social.confirms_in_telegram(request.user):
                return Response({'detail': NO_WAY_TO_ADD_EMAIL_DETAIL}, status=status.HTTP_400_BAD_REQUEST)
        serializer_class = NewEmailSerializer if by_telegram else EmailChangeSerializer
        serializer = serializer_class(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        if not (email_configured() and site_url()):
            return Response(
                {'detail': EMAIL_UNAVAILABLE_DETAIL, 'configured': False},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        new_email = serializer.validated_data['new_email']
        if by_telegram:
            return begin_confirmation(request, IdentityProvider.TELEGRAM, Purpose.EMAIL, new_email=new_email)
        # Letters per address are limited; over the limit the answer is the same and nothing changes.
        password = serializer.validated_data['password']
        if consume_email_slot(new_email, 'change') and not request_email_change(request.user, new_email, password):
            return Response({'detail': EMAIL_UNAVAILABLE_DETAIL}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({'detail': EMAIL_CHANGE_REQUESTED_DETAIL})

    @extend_schema(tags=['auth'], summary='Drop my pending email change', responses={204: None, 401: None})
    def delete(self, request):
        EmailChangeRequest.objects.filter(user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class _EmailChangeLinkView(APIView):
    """A link from a letter. POST only: mail scanners open links with GET."""
    permission_classes = [permissions.AllowAny]
    parser_classes = [JSONParser]
    throttle_classes = [EmailLinkThrottle]

    def _token(self, request):
        serializer = EmailChangeTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data['token']

    def _invalid(self):
        return Response({'detail': EMAIL_CHANGE_INVALID_LINK}, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(
    tags=['auth'], summary='Confirm the new email', request=EmailChangeTokenSerializer,
    responses={200: None, 400: None, 429: None, 503: None},
)
class EmailChangeConfirmView(_EmailChangeLinkView):
    def post(self, request):
        try:
            confirmed = confirm_email_change(self._token(request), request=request)
        except NoticeNotQueued:
            return Response({'detail': EMAIL_UNAVAILABLE_DETAIL}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        if confirmed is None:
            return self._invalid()
        user, password_reset_required = confirmed
        # All sessions have just ended. The one that opened the link gets a new one, if it is this user's,
        # unless this was a return to a previous address: then everyone starts from a new password.
        own_device = request.user.is_authenticated and request.user.pk == user.pk
        signed_in = own_device and not password_reset_required
        response = Response({'ok': True, 'signed_in': signed_in, 'password_reset_required': password_reset_required})
        if signed_in:
            refresh = issue_refresh(user, request)
            set_auth_cookies(response, refresh.access_token, refresh)
        elif own_device:
            clear_auth_cookies(response)
        return response


@extend_schema(
    tags=['auth'], summary='Cancel the email change from the old address', request=EmailChangeTokenSerializer,
    responses={200: None, 400: None, 429: None},
)
class EmailChangeCancelView(_EmailChangeLinkView):
    def post(self, request):
        if not cancel_email_change(self._token(request)):
            return self._invalid()
        return Response({'ok': True})


@extend_schema(
    tags=['auth'], summary='Undo the email change from the previous address', request=EmailChangeTokenSerializer,
    responses={200: None, 400: None, 429: None},
)
class EmailChangeUndoView(_EmailChangeLinkView):
    def post(self, request):
        user = undo_email_change(self._token(request), request=request)
        if user is None:
            return self._invalid()
        lockout.reset(user.email)  # the owner of the address: failed attempts must not keep them out
        response = Response({'ok': True})
        signed_in = request.user.is_authenticated and request.user.pk == user.pk
        return clear_auth_cookies(response) if signed_in else response


@extend_schema(
    tags=['auth'],
    summary='Log out on all devices',
    request=None,
    responses={200: None, 401: None},
)
class LogoutAllView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request):
        revoke_all_sessions(request.user)
        return clear_auth_cookies(Response({'ok': True}))


def _current_sid(request):
    return request.auth.get(SESSION_ID_CLAIM) if request.auth is not None else None


@extend_schema(tags=['auth'], summary='My signed-in devices', responses={200: None, 401: None})
class SessionListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        current = _current_sid(request)
        return Response([
            {
                'id': session.pk, 'device': session.device, 'last_seen_at': session.last_seen_at,
                'current': session.sid == current,
            }
            for session in active_sessions(request.user)
        ])


@extend_schema(tags=['auth'], summary='End one of my sessions', responses={204: None, 401: None, 404: None})
class SessionDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, pk):
        session = get_object_or_404(UserSession, pk=pk, user=request.user)
        current = session.sid == _current_sid(request)
        session.delete()
        response = Response(status=status.HTTP_204_NO_CONTENT)
        return clear_auth_cookies(response) if current else response


def _holds_refresh_of_this_session(request):
    """True if the request also carries the refresh token of the session its access token belongs to.

    A new refresh is issued in exchange, so an access token alone (minutes to live) must not be enough.
    """
    sid = _current_sid(request)
    raw = _refresh_from_request(request)
    if sid is None or not raw:
        return False
    try:
        token = VersionedRefreshToken(raw)
    except TokenError:
        return False
    return str(token.get('user_id')) == str(request.user.pk) and token.get(SESSION_ID_CLAIM) == sid


SESSION_NOT_PROVEN_DETAIL = 'Не вдалося підтвердити сесію. Увійдіть знову.'


@extend_schema(
    tags=['auth'], summary='End all my other sessions',
    description='Needs the refresh token of this session too (cookie, or `refresh` in the body).',
    request=None, responses={200: None, 401: None, 403: None},
)
class EndOtherSessionsView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request):
        if not _holds_refresh_of_this_session(request):
            return Response({'detail': SESSION_NOT_PROVEN_DETAIL}, status=status.HTTP_403_FORBIDDEN)
        # Everything is revoked, tokens issued before sessions were tracked too; this device gets new ones.
        with transaction.atomic():
            lock_authenticated_user(request.user)
            revoke_all_sessions(request.user)
        refresh = issue_refresh(request.user, request)
        response = Response(_token_body({'access': str(refresh.access_token), 'refresh': str(refresh)}))
        return set_auth_cookies(response, refresh.access_token, refresh)


def _external_start_url(provider):
    return reverse('auth-external-start', args=[provider]) if social.is_enabled(provider) else None


@extend_schema(
    tags=['auth'],
    summary='Public configuration of login and registration',
    description='Captcha (provider, public key, thresholds) and the flag for mandatory email confirmation. No secrets.',
    responses={200: None},
)
class AuthConfigView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'auth_config'

    def get(self, request):
        response = Response({
            'captcha': captcha_public_config(request),
            'email_verification_required': settings.EMAIL_VERIFICATION_REQUIRED,
            # SSO-1: the button «Увійти через SSO» is an ordinary link to start (not fetch).
            'oidc_enabled': settings.OIDC_ENABLED,
            'oidc_start_url': reverse('auth-oidc-start') if settings.OIDC_ENABLED else None,
            'oidc_logout_url': reverse('auth-oidc-logout') if settings.OIDC_ENABLED else None,
            # 9.68: plain links too; null while the provider is off.
            'google_login_url': _external_start_url('google'),
            'telegram_login_url': _external_start_url('telegram'),
        })
        response['Cache-Control'] = 'no-store'
        return response


@extend_schema_view(
    get=extend_schema(tags=['auth'], summary='Get the profile of the current user'),
    put=extend_schema(tags=['auth'], summary='Update the profile'),
    patch=extend_schema(tags=['auth'], summary='Partially update the profile'),
    delete=extend_schema(
        tags=['auth'],
        summary='Request account deletion (password confirmation)',
        description=(
            'Schedules the account for deletion with a cancellation period (SiteSettings.account_deletion_grace_days): '
            'listings are removed, all sessions are revoked, cookies are deleted. After the period expires, '
            'the data is anonymized by the anonymize_due_accounts task. Cancel - cancel-deletion/.'
        ),
        request=AccountDeleteSerializer,
        responses={202: inline_serializer('AccountDeletionScheduled', {
            'deletion_scheduled_for': drf_serializers.DateTimeField()}), 400: None, 401: None, 429: None},
    ),
)
class ProfileView(PageDataMixin, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = UserProfileSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user

    def get_throttles(self):
        # Password brute force with a stolen session: DELETE under the password_reset limit, as the password change.
        if self.request.method == 'DELETE':
            self.throttle_scope = 'password_reset'
            return [ScopedRateThrottle(), *super().get_throttles()]
        return super().get_throttles()

    def destroy(self, request, *args, **kwargs):
        if not request.user.has_usable_password():
            detail = NO_PASSWORD_DELETE_DETAIL if request.user.email else TELEGRAM_DELETE_DETAIL
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        serializer = AccountDeleteSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                lock_authenticated_user(request.user)
                due = schedule_account_deletion(request.user)
        except AccountDeletionError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        response = Response({'deletion_scheduled_for': due.isoformat()}, status=status.HTTP_202_ACCEPTED)
        return clear_auth_cookies(response)


@extend_schema_view(
    post=extend_schema(
        tags=['me'], summary='Upload or replace my profile photo',
        request={'multipart/form-data': {'type': 'object', 'properties': {
            'image': {'type': 'string', 'format': 'binary'}}}},
        responses={200: UserProfileSerializer, 400: None, 401: None, 429: None},
    ),
    delete=extend_schema(
        tags=['me'], summary='Remove my profile photo', request=None,
        responses={200: UserProfileSerializer, 401: None},
    ),
)
class AvatarView(APIView):
    """Only one's own photo: the account is taken from the session, never from the address."""
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser]

    def get_throttles(self):
        # An upload is decoded and re-encoded, so it spends the photo limit; removal does not.
        if self.request.method == 'POST':
            self.throttle_scope = 'uploads'
            return [UserRateThrottle(), ScopedRateThrottle()]
        return super().get_throttles()

    def post(self, request):
        upload = request.FILES.get('image')
        if upload is None:
            raise ValidationError({'detail': 'Файл не передано (поле image).'})
        try:
            avatars.set_avatar(request.user, upload)
        except ImageUploadError as error:
            raise ValidationError({'detail': str(error)})
        return self._profile(request)

    def delete(self, request):
        avatars.remove_avatar(request.user)
        return self._profile(request)

    def _profile(self, request):
        return Response(UserProfileSerializer(request.user, context={'request': request}).data)


@extend_schema(
    tags=['auth'],
    summary='Cancel the account deletion (during the cancellation period)',
    description='The removed listings stay removed: the owner publishes them again themselves.',
    request=None,
    responses={200: UserProfileSerializer, 401: None},
)
class CancelDeletionView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request):
        cancel_account_deletion(request.user)
        return Response(UserProfileSerializer(request.user, context={'request': request}).data)


@extend_schema(
    tags=['me'],
    summary='Export of all my data (JSON file)',
    description='Only the data of the user themself; counterparties — by display name. Limit data_export.',
    responses={200: {'type': 'object'}, 401: None, 429: None},
)
class DataExportView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle, UserRateThrottle]
    throttle_scope = 'data_export'

    def get(self, request):
        data = build_user_export(request.user)
        filename = f'autoforyou-data-{timezone.localdate():%Y-%m-%d}.json'
        response = HttpResponse(
            json.dumps(data, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2),
            content_type='application/json; charset=utf-8',
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        response['Cache-Control'] = 'no-store'
        return response


# --- Personal account ---

@extend_schema(tags=['me'], summary='History of my calculations')
class MyCalculationsView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        from pricing.models import Calculation
        return Calculation.objects.filter(user=self.request.user).order_by('-created_at', '-pk')

    def get_serializer_class(self):
        from pricing.serializers import CalculationSerializer
        return CalculationSerializer


@extend_schema(tags=['me'], summary='My tracked containers')
class MyShipmentsView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        from shipments.models import Shipment
        return (Shipment.objects.filter(watchers=self.request.user).prefetch_related('vehicles')
                .order_by('-created_at', '-pk'))

    def get_serializer_class(self):
        from shipments.serializers import ShipmentListSerializer
        return ShipmentListSerializer


@extend_schema_view(
    get=extend_schema(tags=['me'], summary='My verified partners (service stations, painters, parts)'),
    post=extend_schema(tags=['me'], summary='Add a partner'),
)
class TrustedShopListView(generics.ListCreateAPIView):
    serializer_class = TrustedShopSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        # `pk` breaks ties, so that a row cannot fall between two pages
        return TrustedShop.objects.filter(owner=self.request.user).order_by('-rating', 'name', 'pk')


@extend_schema_view(
    get=extend_schema(tags=['me'], summary='Partner details'),
    put=extend_schema(tags=['me'], summary='Update a partner'),
    patch=extend_schema(tags=['me'], summary='Partially update a partner'),
    delete=extend_schema(tags=['me'], summary='Delete a partner'),
)
class TrustedShopDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = TrustedShopSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return TrustedShop.objects.filter(owner=self.request.user)


# --- Dealer verification ---

@extend_schema(
    tags=['dealers'],
    summary='Apply for dealer status',
    description=(
        'Creates an application with the pending status. '
        'A repeated submission while a pending application exists returns 409.'
    ),
)
class DealerApplyView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsEmailVerified]

    def post(self, request):
        require_captcha(request, request.data, point='dealer_apply')
        serializer = DealerApplicationCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        try:
            application = apply_for_dealer(
                user=request.user,
                **serializer.validated_data,
            )
        except DuplicatePendingError as e:
            return Response({'detail': str(e)}, status=status.HTTP_409_CONFLICT)
        return Response(DealerApplicationSerializer(application).data, status=status.HTTP_201_CREATED)


@extend_schema(
    tags=['dealers'],
    summary='Status of my own application',
    description='Returns the latest application of the current user (or 404).',
)
class DealerApplicationStatusView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        application = (
            DealerApplication.objects.filter(user=request.user).order_by('-created_at').first()
        )
        if not application:
            return Response({'detail': 'Заявку не знайдено.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(DealerApplicationSerializer(application).data)
