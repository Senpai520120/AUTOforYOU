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
UNLINK_NO_PASSWORD_DETAIL = 'Надішліть боту команду /unlink або спочатку задайте пароль: «Забули пароль?» на сторінці входу.'  # noqa: S105 - a message to the user, not a password
# Telegram rules for the bot username: 5-32 characters, Latin letters, digits, underscore.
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
    Issues a deep link for linking Telegram. The token is one-time, valid for LINK_TTL_MINUTES;
    issuing a new one invalidates the user's previous unused tokens.
    The bot is not configured (no bot token, TELEGRAM_BOT_USERNAME, or mode not real) ->
    `configured: false`, no token is created.
    Staff and an account that already has a Telegram send `{"password": "..."}`: without it or with a wrong
    one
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
    Unlinks the Telegram account from the current user's profile and invalidates its unused tokens.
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
    Accepts updates from Telegram (for the production webhook mode).
    Checks X-Telegram-Bot-Api-Secret-Token.
    """

    def post(self, request):
        if not telegram_real_ready():
            return HttpResponse('Bot not configured', status=503)

        secret = getattr(settings, 'TELEGRAM_WEBHOOK_SECRET', '')
        if not secret:
            # Previously with an empty secret the check was skipped entirely: anyone
            # could send an arbitrary Update here, and it was processed by the bot's
            # router as a real message from Telegram.
            logger.error(
                'Webhook: TELEGRAM_WEBHOOK_SECRET is not set while a token is set — '
                'the endpoint is disabled. Set the secret and reinstall the webhook.'
            )
            return HttpResponse('Webhook secret not configured', status=503)

        incoming = request.META.get('HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN', '')
        if not hmac.compare_digest(incoming.encode('utf-8'), secret.encode('utf-8')):
            logger.warning('Webhook: wrong secret, rejected')
            return HttpResponse('Forbidden', status=403)

        try:
            data = json.loads(request.body)
        except ValueError:
            return HttpResponse('Bad request', status=400)
        update_id = data.get('update_id') if isinstance(data, dict) else None
        if isinstance(update_id, bool) or not isinstance(update_id, int):
            return HttpResponse('Bad request', status=400)

        # Update type for the log: field name (message, callback_query...), without content.
        update_type = next((k for k in data if k != 'update_id'), 'unknown')

        # bot_id - the part of the token before ':' (the token itself is not put in the key): updates of different
        # bots do not intersect.
        bot_id = str(getattr(settings, 'TELEGRAM_BOT_TOKEN', '')).split(':', 1)[0]
        # Telegram repeats the update until it gets 200: a repeat with the same update_id is skipped.
        try:
            is_new = cache.add(f'tg:update:{bot_id}:{update_id}', 1, timeout=settings.TELEGRAM_UPDATE_DEDUP_TTL)
        except Exception:  # noqa: BLE001 - an unavailable cache must not bring down the webhook
            logger.warning('Webhook: deduplication cache unavailable, update_id=%s', update_id)
            is_new = True
        if not is_new:
            logger.info('Webhook: repeat of update_id=%s skipped', update_id)
            return HttpResponse('ok')

        # async_to_sync, not asyncio.run: so that sync_to_async in handlers
        # runs in the request thread and works with its DB connection.
        try:
            async_to_sync(self._process_update)(data)
        except Exception as exc:  # noqa: BLE001 - a signed update always gets 200, otherwise Telegram sends it again
            # Without traceback and exception text: they can contain the message text and telegram_id
            # (pydantic input_value, DB errors). Only update_id, update type and error class.
            logger.error('Webhook: error processing update_id=%s type=%s exc=%s',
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
