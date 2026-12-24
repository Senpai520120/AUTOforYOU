"""JWT с версией сессий (задача 1.7).

Claim `sv` = CustomUser.session_version на момент выдачи. Несовпадение с текущей версией
пользователя - токен отозван (смена пароля, logout-all, бан). Токены без `sv` - версия 0.
"""
from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt import serializers as jwt_serializers
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken

from .models import UserBlock
from .services import block_until_text, lift_expired_ban
from .sessions import SESSION_ID_CLAIM, sid_required, start_session, touch_session

SESSION_CLAIM = 'sv'


def token_session_version(token):
    try:
        return int(token.get(SESSION_CLAIM, 0))
    except (TypeError, ValueError):
        return -1


class VersionedRefreshToken(RefreshToken):
    """Единая точка выдачи: access наследует claim `sv` от refresh."""

    @classmethod
    def for_user(cls, user):
        token = super().for_user(user)
        token[SESSION_CLAIM] = user.session_version
        return token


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
        by_email = User.objects.filter(email__iexact=attrs.get(self.username_field, ''))
        lift_expired_ban(by_email.first())  # before the password check: an inactive account is refused by it
        try:
            return super().validate(attrs)
        except AuthenticationFailed:
            # Заблокированный (1.13) с ВЕРНЫМ паролем видит понятный текст без причины.
            # С неверным паролем ответ общий: факт блокировки не раскрывается перебором.
            # Ровно один дополнительный хеш в КАЖДОЙ ветке отказа: по времени ответа заблокированный
            # не отличается от обычного или несуществующего email (ревью 1.13).
            password = attrs.get('password', '')
            user = by_email.first()
            if user is not None and user.is_banned:
                if user.check_password(password):
                    raise AuthenticationFailed(blocked_message(user), code='account_blocked')
            else:
                User().set_password(password)  # фиктивный хеш той же стоимости
            raise


class TokenRefreshSerializer(jwt_serializers.TokenRefreshSerializer):
    """Refresh старой версии отклоняется ДО выдачи нового токена.

    Проверка и ротация идут под блокировкой строки пользователя; revoke_all_sessions берёт ту же
    блокировку, поэтому параллельная ротация не оставит живого refresh после отзыва.
    """
    token_class = VersionedRefreshToken

    def validate(self, attrs):
        with transaction.atomic():
            refresh = self.token_class(attrs['refresh'])  # подпись, срок, blacklist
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
            return super().validate(attrs)
