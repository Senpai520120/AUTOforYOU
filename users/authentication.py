"""JWT from the Bearer header or from an httpOnly cookie (task 1.3).

- Bearer — as before in SimpleJWT: an invalid token → 401. CSRF is not needed:
  the browser does not add this header itself.
- Cookie access — unsafe methods pass the CSRF check, as in DRF
  SessionAuthentication. An invalid or expired cookie → anonymous (09-Q7):
  AllowAny endpoints work, protected ones answer 401 (authenticate_header
  of the base class — Bearer).
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework import exceptions
from rest_framework.authentication import CSRFCheck
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed, InvalidToken

from .jwt import token_session_version
from .sessions import is_ended


def session_ended() -> AuthenticationFailed:
    """The answer to a request whose session is over, also when that is found out in the middle of it."""
    return AuthenticationFailed('Сесію завершено. Увійдіть знову.', code='token_revoked')


def enforce_csrf(request):
    """The same check as SessionAuthentication.enforce_csrf. For GET/HEAD/OPTIONS — no-op."""
    check = CSRFCheck(lambda req: None)
    check.process_request(request)
    reason = check.process_view(request, None, (), {})
    if reason:
        raise exceptions.PermissionDenied(f'CSRF Failed: {reason}')


class CookieJWTAuthentication(JWTAuthentication):

    def authenticate(self, request):
        if self.get_header(request) is not None:
            result = super().authenticate(request)
            if result is not None:
                return result

        raw = request.COOKIES.get(settings.AUTH_COOKIE_ACCESS_NAME)
        if not raw:
            return None
        try:
            validated = self.get_validated_token(raw.encode())
            user = self.get_user(validated)
        except (InvalidToken, AuthenticationFailed):
            return None
        enforce_csrf(request)
        return user, validated

    def get_user(self, validated_token):
        user = super().get_user(validated_token)  # is_active is checked by SimpleJWT
        if getattr(user, 'is_banned', False):
            raise AuthenticationFailed('Користувача заблоковано.', code='user_inactive')
        # Revocation of all sessions (1.7): the version in the token must match the current version of the user.
        # A token without the `sv` claim (issued before the 1.7 deployment) counts as version 0.
        if token_session_version(validated_token) != user.session_version or is_ended(validated_token, user):
            raise session_ended()
        return user


class CookieJWTAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = 'users.authentication.CookieJWTAuthentication'
    name = ['jwtAuth', 'cookieAuth']
    priority = 1

    def get_security_requirement(self, auto_schema):
        # Bearer OR cookie — separate list items (by default it would be "both at once").
        return [{name: []} for name in self.name]

    def get_security_definition(self, auto_schema):
        return [
            {'type': 'http', 'scheme': 'bearer', 'bearerFormat': 'JWT'},
            {
                'type': 'apiKey',
                'in': 'cookie',
                'name': settings.AUTH_COOKIE_ACCESS_NAME,
                'description': (
                    'httpOnly-cookie от POST /api/v1/auth/token/. Небезопасные методы '
                    'требуют заголовок X-CSRFToken (cookie csrftoken).'
                ),
            },
        ]


def lock_authenticated_user(user):
    """The row of `request.user`, locked, or 401 if the sessions were ended after authentication.

    For writes that would outlive the account being given back to its owner. Call it inside a
    transaction, before locking anything else.
    """
    locked = get_user_model().objects.select_for_update().get(pk=user.pk)
    if locked.session_version != user.session_version:
        raise exceptions.AuthenticationFailed('Сесію вже завершено.')
    return locked
