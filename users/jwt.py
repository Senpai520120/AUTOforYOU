"""JWT with the session version (task 1.7).

The `sv` claim = CustomUser.session_version at the time of issue. A mismatch with the current version
of the user — the token is revoked (password change, logout-all, ban). Tokens without `sv` — version 0.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt import serializers as jwt_serializers
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from .models import UserBlock
from .services import block_until_text, lift_expired_ban
from .sessions import (
    SESSION_ID_CLAIM,
    current_token_after,
    record_rotation,
    sid_required,
    start_session,
    touch_session,
)

SESSION_CLAIM = 'sv'


def token_session_version(token):
    try:
        return int(token.get(SESSION_CLAIM, 0))
    except (TypeError, ValueError):
        return -1


class VersionedRefreshToken(RefreshToken):
    """The single point of issue: access inherits the `sv` claim from refresh."""

    @classmethod
    def for_user(cls, user):
        token = super().for_user(user)
        token[SESSION_CLAIM] = user.session_version
        return token


def _blacklisted_just_now(jti):
    cutoff = timezone.now() - timedelta(seconds=settings.REFRESH_REUSE_GRACE_SECONDS)
    return BlacklistedToken.objects.filter(token__jti=jti, blacklisted_at__gt=cutoff)


def _is_blacklisted(jti):
    return BlacklistedToken.objects.filter(token__jti=jti).exists()


class LogoutRefreshToken(RefreshToken):
    """Signature and expiry only: logging out with an already rotated token must still end its session."""

    def check_blacklist(self):
        pass


class RotatingRefreshToken(VersionedRefreshToken):
    """For the refresh endpoint only: a token rotated a moment ago passes the blacklist check.

    Everything that revokes on purpose also ends the session or bumps `sv`, which the serializer checks anyway.
    A token without a session has nothing to be checked against, so it gets no second chance.
    """

    def check_blacklist(self):
        if self.get(SESSION_ID_CLAIM) is None or not _blacklisted_just_now(self[api_settings.JTI_CLAIM]).exists():
            super().check_blacklist()


def issue_refresh(user, request):
    """A refresh token of a new session on the requesting device."""
    refresh = VersionedRefreshToken.for_user(user)
    start_session(refresh, user, request)
    return refresh


BLOCKED_ACCOUNT_MESSAGE = 'Акаунт заблоковано. Зверніться до підтримки'


def blocked_message(user) -> str:
    """The term and the reason (9.5), only for blocks made since the reason is meant to be read by the person."""
    block = UserBlock.objects.filter(user=user, unblocked_at__isnull=True, reason_shown=True).first()
    if block is None:
        return BLOCKED_ACCOUNT_MESSAGE
    return (f'Акаунт заблоковано {block_until_text(block.expires_at)}. Причина: {block.reason}. '
            'Зверніться до підтримки')


class TokenObtainPairSerializer(jwt_serializers.TokenObtainPairSerializer):
    def get_token(self, user):
        return issue_refresh(user, self.context['request'])

    def validate(self, attrs):
        User = get_user_model()
        email = attrs.get(self.username_field)
        # `iexact=None` is IS NULL: an empty value must not reach an account without an address.
        by_email = User.objects.filter(email__iexact=email) if email else User.objects.none()
        lift_expired_ban(by_email.first())  # before the password check: an inactive account is refused by it
        try:
            return super().validate(attrs)
        except AuthenticationFailed:
            # A blocked user (1.13) with the CORRECT password sees a clear text without the reason.
            # With a wrong password the answer is general: the fact of blocking is not revealed by brute force.
            # Exactly one additional hash in EACH refusal branch: by response time a blocked user
            # does not differ from an ordinary or non-existent email (review 1.13).
            password = attrs.get('password', '')
            user = by_email.first()
            if user is not None and user.is_banned:
                if user.check_password(password):
                    raise AuthenticationFailed(blocked_message(user), code='account_blocked')
            else:
                User().set_password(password)  # a dummy hash of the same cost
            raise


class TokenRefreshSerializer(jwt_serializers.TokenRefreshSerializer):
    """A refresh of an old version is rejected BEFORE a new token is issued.

    The check and rotation go under the user row lock; revoke_all_sessions takes the same
    lock, so a parallel rotation will not leave a live refresh after revocation.
    """
    token_class = RotatingRefreshToken

    def validate(self, attrs):
        with transaction.atomic():
            refresh = self.token_class(attrs['refresh'])  # signature, expiry, blacklist
            user = (
                get_user_model().objects.select_for_update()
                .filter(pk=refresh.get(api_settings.USER_ID_CLAIM)).first()
            )
            if user is None or token_session_version(refresh) != user.session_version:
                raise TokenError('Token session revoked')
            sid = refresh.get(SESSION_ID_CLAIM)
            if sid is None:  # issued before 9.15: listed from its first refresh
                if sid_required():
                    raise TokenError('Token without a session')
                start_session(refresh, user, self.context['request'])
                attrs = {**attrs, 'refresh': str(refresh)}
            elif not touch_session(sid, user):
                raise TokenError('Session ended')
            sid = refresh[SESSION_ID_CLAIM] if sid is None else sid  # set by start_session just above
            jti = refresh[api_settings.JTI_CLAIM]
            # Asked before the rotation: after it every token would look replaced.
            second_chance = _is_blacklisted(jti)
            superseded = self._supersede_current(sid, jti) if second_chance else None
            data = super().validate(attrs)
            current = self.token_class(data['refresh'], verify=False)[api_settings.JTI_CLAIM]
            # No previous token after a second chance: one only, and none for the superseded token.
            record_rotation(sid, previous='' if superseded else jti, current=current)
            return data

    def _supersede_current(self, sid, jti):
        """Revokes the token whose answer was lost, so that a second chance never leaves two live chains."""
        current = current_token_after(sid, jti)
        if not current or _is_blacklisted(current):
            raise TokenError('Token is blacklisted')
        BlacklistedToken.objects.get_or_create(token=OutstandingToken.objects.get(jti=current))
        return current
