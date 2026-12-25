import hmac
import json
import logging
import re
from datetime import timedelta

from asgiref.sync import async_to_sync
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from users.authentication import lock_authenticated_user
from users.emails import send_telegram_unlinked_notice
from users.social_views import NO_PASSWORD_DETAIL, WRONG_PASSWORD_DETAIL, PasswordProofSerializer

from .models import TelegramLinkToken, unlink_telegram
from .provider import get_telegram_provider, telegram_real_ready
from .texts import get_text

logger = logging.getLogger(__name__)


LINK_TTL_MINUTES = 30
NOT_LINKED_DETAIL = "Telegram не прив'язаний."
UNLINK_NO_PASSWORD_DETAIL = 'Надішліть боту команду /unlink або спочатку задайте пароль: «Забули пароль?» на сторінці входу.'
# Правила Telegram для username бота: 5-32 символа, латиница, цифры, подчёркивание.
_USERNAME_RE = re.compile(r'^[A-Za-z0-9_]{5,32}$')


def _password_refusal(user, data, no_password_detail: str):
    if not user.has_usable_password():
        return Response({'detail': no_password_detail}, status=400)
    serializer = PasswordProofSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    if not user.check_password(serializer.validated_data['password']):
        return Response({'password': [WRONG_PASSWORD_DETAIL]}, status=400)
    return None


class TelegramLinkTokenView(APIView):
    """
    POST /api/v1/telegram/link-token/
    Выдаёт deep-link для привязки Telegram. Токен одноразовый, действует LINK_TTL_MINUTES;
    выдача нового аннулирует прежние неиспользованные токены пользователя.
    Бот не настроен (нет токена бота, TELEGRAM_BOT_USERNAME или режим не real) ->
    `configured: false`, токен не создаётся.
    Staff and an account that already has a Telegram send `{"password": "..."}`: without it or with a wrong one
    the answer is 400 `{"password": [...]}` and no token is issued.
    """
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'telegram_link'

    def post(self, request):
        bot_username = str(getattr(settings, 'TELEGRAM_BOT_USERNAME', '') or '').strip().lstrip('@')
        if not (_USERNAME_RE.match(bot_username) and telegram_real_ready()):
            return Response({
                'configured': False, 'bot_username': None, 'token': None,
                'expires_at': None, 'link': None, 'note': None,
            })
        with transaction.atomic():
            user = lock_authenticated_user(request.user)
            # A stolen session must not attach its own chat to an account that has something to lose.
            if user.is_staff or user.telegram_id is not None:
                refusal = _password_refusal(user, request.data, NO_PASSWORD_DETAIL)
                if refusal is not None:
                    return refusal
            TelegramLinkToken.revoke_unused(user)
            token_obj = TelegramLinkToken.issue(
                user=user,
                expires_at=timezone.now() + timedelta(minutes=LINK_TTL_MINUTES),
            )
        return Response({
            'configured': True,
            'bot_username': bot_username,
            'token': token_obj.raw_token,
            'expires_at': token_obj.expires_at.isoformat(),
            'link': f'https://t.me/{bot_username}?start=link_{token_obj.raw_token}',
            'note': get_text('link_token_note', minutes=LINK_TTL_MINUTES),
        })


class TelegramUnlinkView(APIView):
    """
    DELETE /api/v1/telegram/link/
    Відв'язує Telegram-акаунт від профілю поточного користувача и аннулирует его неиспользованные токены.
    Needs `{"password": "..."}`: with the chat gone, a stolen session could link its own one as the first.
    """
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'telegram_link'

    def delete(self, request):
        if request.user.telegram_id is None:
            return Response({'detail': NOT_LINKED_DETAIL}, status=400)
        refusal = _password_refusal(request.user, request.data, UNLINK_NO_PASSWORD_DETAIL)
        if refusal is not None:
            return refusal
        if not unlink_telegram(request.user.pk):
            return Response({'detail': NOT_LINKED_DETAIL}, status=400)
        send_telegram_unlinked_notice(request.user)
        return Response({'ok': True})


@method_decorator(csrf_exempt, name='dispatch')
class TelegramWebhookView(View):
    """
    POST /api/v1/telegram/webhook/
    Принимает обновления от Telegram (для прод. webhook-режима).
    Проверяет X-Telegram-Bot-Api-Secret-Token.
    """

    def post(self, request):
        if not telegram_real_ready():
            return HttpResponse('Bot not configured', status=503)

        secret = getattr(settings, 'TELEGRAM_WEBHOOK_SECRET', '')
        if not secret:
            # Раньше при пустом секрете проверка пропускалась целиком: кто
            # угодно мог прислать сюда произвольный Update, и он обрабатывался
            # роутером бота как настоящее сообщение из Telegram.
            logger.error(
                'Webhook: TELEGRAM_WEBHOOK_SECRET не задан при заданном токене — '
                'эндпоинт отключён. Задайте секрет и переустановите webhook.'
            )
            return HttpResponse('Webhook secret not configured', status=503)

        incoming = request.META.get('HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN', '')
        if not hmac.compare_digest(incoming.encode('utf-8'), secret.encode('utf-8')):
            logger.warning('Webhook: неверный секрет, отклонено')
            return HttpResponse('Forbidden', status=403)

        try:
            data = json.loads(request.body)
        except ValueError:
            return HttpResponse('Bad request', status=400)
        update_id = data.get('update_id') if isinstance(data, dict) else None
        if isinstance(update_id, bool) or not isinstance(update_id, int):
            return HttpResponse('Bad request', status=400)

        # Тип апдейта для лога: имя поля (message, callback_query...), без содержимого.
        update_type = next((k for k in data if k != 'update_id'), 'unknown')

        # bot_id - часть токена до ':' (сам токен в ключ не кладём): апдейты разных ботов не пересекаются.
        bot_id = str(getattr(settings, 'TELEGRAM_BOT_TOKEN', '')).split(':', 1)[0]
        # Telegram повторяет апдейт, пока не получит 200: повтор с тем же update_id пропускаем.
        try:
            is_new = cache.add(f'tg:update:{bot_id}:{update_id}', 1, timeout=settings.TELEGRAM_UPDATE_DEDUP_TTL)
        except Exception:  # noqa: BLE001 - недоступный кэш не должен ронять webhook
            logger.warning('Webhook: кэш дедупликации недоступен, update_id=%s', update_id)
            is_new = True
        if not is_new:
            logger.info('Webhook: повтор update_id=%s пропущен', update_id)
            return HttpResponse('ok')

        # async_to_sync, а не asyncio.run: так sync_to_async в хендлерах
        # выполняется в потоке запроса и работает с его соединением к БД.
        try:
            async_to_sync(self._process_update)(data)
        except Exception as exc:  # noqa: BLE001 - на подписанный апдейт всегда 200, иначе Telegram шлёт его снова
            # Без traceback и текста исключения: в них бывают текст сообщения и telegram_id
            # (pydantic input_value, ошибки БД). Только update_id, тип апдейта и класс ошибки.
            logger.error('Webhook: ошибка обработки update_id=%s type=%s exc=%s',
                         update_id, update_type, type(exc).__name__)
        return HttpResponse('ok')

    @staticmethod
    async def _process_update(data: dict) -> None:
        from aiogram.types import Update

        from telegram_bot.dispatcher import get_dispatcher

        bot = get_telegram_provider().bot()
        try:
            update = Update.model_validate(data)
            await get_dispatcher().feed_update(bot, update)
        finally:
            await bot.session.close()
