"""Telegram as an adapter (task 3.4b, 07-C3, 07-C5).

The only place in the project where `aiogram.Bot` is created. The mode is `TELEGRAM_MODE`:
- auto: real if `TELEGRAM_BOT_TOKEN` is set (not a placeholder), otherwise «не налаштовано»;
- real: the token is required;
- demo: nothing is sent, the message is written to the log (without text) and to `OutboxMessage`;
- off: Telegram is disabled.

The token and API error texts do not leave the system: the log and `IntegrationHealth` get only the exception
class.
"""
import asyncio
import logging
from dataclasses import dataclass

from django.conf import settings

from integrations.base import (
    MODE_DEMO,
    MODE_REAL,
    BaseProvider,
    env_state,
    is_placeholder,
    mask_secrets,
    record_error,
    record_skip,
    record_success,
)

logger = logging.getLogger(__name__)

NOT_CONFIGURED = 'not_configured'
# Edit/delete outcomes (task 5.2b). Bot API answers 400 with a text, not a code: mapped in `_bad_request_reason`.
MESSAGE_NOT_FOUND = 'message_not_found'      # deleted in Telegram by hand: nothing left to change
CANT_DELETE = 'message_cant_be_deleted'      # older than 48 hours (deleteMessage limit)
NO_TEXT = 'no_text_in_message'               # a photo post: edit the caption instead
_NOT_MODIFIED = 'not_modified'               # same text again: counts as success
_EXPECTED_REASONS = (MESSAGE_NOT_FOUND, CANT_DELETE, NO_TEXT)


# aiohttp failures to open the connection (their names lead the message of aiogram's network error).
_NOT_CONNECTED = ('ClientConnector', 'ClientProxyConnectionError')


class NotSentError(ConnectionError):
    """The request never reached Telegram: sending again cannot double a message (9.44)."""


@dataclass
class SendResult:
    ok: bool
    reason: str = ''
    message_id: int | None = None


def _keyboard(buttons):
    if not buttons:
        return None
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=b['text'], url=b['url'])] for b in buttons
    ])


def _bad_request_reason(exc) -> str:
    """Stable reason of a TelegramBadRequest; unknown texts -> class name (the text itself is not stored)."""
    text = str(getattr(exc, 'message', '') or '').lower()
    if 'message is not modified' in text:
        return _NOT_MODIFIED
    # Only the message itself: «chat not found» is a configuration error, not a deleted post.
    if 'message to edit not found' in text or 'message to delete not found' in text:
        return MESSAGE_NOT_FOUND
    if "message can't be deleted" in text:
        return CANT_DELETE
    if 'no text in the message' in text:
        return NO_TEXT
    return type(exc).__name__


class TelegramProvider(BaseProvider):
    """Interface and common status. Implementations: Real, Demo, Disabled."""
    key = 'telegram'
    title = 'Telegram'
    env_vars = (
        'TELEGRAM_BOT_TOKEN', 'TELEGRAM_BOT_USERNAME', 'TELEGRAM_CHANNEL_ID',
        'TELEGRAM_B2B_CHANNEL_ID', 'TELEGRAM_WEBHOOK_SECRET',
    )
    checklist_anchor = '2.7'

    @staticmethod
    def token() -> str:
        return str(getattr(settings, 'TELEGRAM_BOT_TOKEN', '') or '').strip()

    def has_credentials(self) -> bool:
        return not is_placeholder(self.token())

    def send_message(self, chat_id, text, buttons=None, parse_mode=None, demo_body=None) -> SendResult:
        raise NotImplementedError

    def send_photo(self, chat_id, photo, caption='', buttons=None, parse_mode=None) -> SendResult:
        raise NotImplementedError

    def edit_message_text(self, chat_id, message_id, text, buttons=None, parse_mode=None) -> SendResult:
        raise NotImplementedError

    def edit_message_caption(self, chat_id, message_id, caption, buttons=None, parse_mode=None) -> SendResult:
        raise NotImplementedError

    def delete_message(self, chat_id, message_id) -> SendResult:
        raise NotImplementedError

    def bot(self):
        """Factory of `aiogram.Bot` for webhook and commands. Close it with `await bot.session.close()`."""
        raise NotImplementedError

    def status(self):
        st = super().status()
        webhook = env_state('TELEGRAM_WEBHOOK_SECRET') == 'задано'
        st.notes.append(f'Режим бота: {"webhook" if webhook else "polling"} '
                        f'({"секрет webhook задано" if webhook else "секрет webhook не задано"})')
        return st


class RealTelegramProvider(TelegramProvider):
    def bot(self):
        from aiogram import Bot

        return Bot(token=self.token())

    # --- sending ---------------------------------------------------------------
    async def _send(self, method, **kwargs) -> int | None:
        bot = self.bot()
        try:
            msg = await getattr(bot, method)(**kwargs)
            # send/edit return a Message, deleteMessage returns True: the edited post keeps its id.
            return getattr(msg, 'message_id', kwargs.get('message_id'))
        finally:
            await bot.session.close()

    def _call(self, method, **kwargs) -> SendResult:
        """Network error -> ConnectionError (task retry), TelegramRetryAfter is propagated,
        other API errors -> SendResult(ok=False, reason=<class>). The token and exception text do not leave
        the system."""
        from aiogram.exceptions import (
            TelegramAPIError,
            TelegramBadRequest,
            TelegramNetworkError,
            TelegramRetryAfter,
            TelegramServerError,
        )

        try:
            message_id = asyncio.run(self._send(method, **kwargs))
        except TelegramRetryAfter:
            raise
        except (TelegramNetworkError, TelegramServerError) as exc:  # 5xx Telegram - also a temporary failure
            record_error(self.key, ConnectionError(type(exc).__name__))
            not_sent = isinstance(exc, TelegramNetworkError) and exc.message.startswith(_NOT_CONNECTED)
            raise (NotSentError if not_sent else ConnectionError)(type(exc).__name__) from None
        except TelegramBadRequest as exc:
            reason = _bad_request_reason(exc)
            if reason == _NOT_MODIFIED:
                record_success(self.key)
                return SendResult(ok=True, message_id=kwargs.get('message_id'))
            if reason in _EXPECTED_REASONS:  # an outcome of the post, not a broken integration
                logger.info('telegram.%s rejected reason=%s', method, reason)
                return SendResult(ok=False, reason=reason)
            record_error(self.key, RuntimeError(reason))
            logger.warning('telegram.send_failed error=%s', reason)
            return SendResult(ok=False, reason=reason)
        except TelegramAPIError as exc:
            record_error(self.key, RuntimeError(type(exc).__name__))
            logger.warning('telegram.send_failed error=%s', type(exc).__name__)
            return SendResult(ok=False, reason=type(exc).__name__)
        record_success(self.key)
        return SendResult(ok=True, message_id=message_id)

    def send_message(self, chat_id, text, buttons=None, parse_mode=None, demo_body=None) -> SendResult:
        if not chat_id:
            return SendResult(ok=False, reason=NOT_CONFIGURED)
        return self._call('send_message', chat_id=chat_id, text=text, reply_markup=_keyboard(buttons),
                          parse_mode=parse_mode)

    def send_photo(self, chat_id, photo, caption='', buttons=None, parse_mode=None) -> SendResult:
        if not chat_id:
            return SendResult(ok=False, reason=NOT_CONFIGURED)
        return self._call('send_photo', chat_id=chat_id, photo=photo, caption=caption,
                          reply_markup=_keyboard(buttons), parse_mode=parse_mode)

    # Edit/delete (5.2b). Without buttons the inline keyboard is removed from the post.
    def edit_message_text(self, chat_id, message_id, text, buttons=None, parse_mode=None) -> SendResult:
        if not chat_id or not message_id:
            return SendResult(ok=False, reason=NOT_CONFIGURED)
        return self._call('edit_message_text', chat_id=chat_id, message_id=message_id, text=text,
                          reply_markup=_keyboard(buttons), parse_mode=parse_mode)

    def edit_message_caption(self, chat_id, message_id, caption, buttons=None, parse_mode=None) -> SendResult:
        if not chat_id or not message_id:
            return SendResult(ok=False, reason=NOT_CONFIGURED)
        return self._call('edit_message_caption', chat_id=chat_id, message_id=message_id, caption=caption,
                          reply_markup=_keyboard(buttons), parse_mode=parse_mode)

    def delete_message(self, chat_id, message_id) -> SendResult:
        if not chat_id or not message_id:
            return SendResult(ok=False, reason=NOT_CONFIGURED)
        return self._call('delete_message', chat_id=chat_id, message_id=message_id)

    # --- check (button «Перевірити бота») ------------------------------------
    def check(self) -> dict:
        """getMe + getWebhookInfo. The token is not included in the response; there is no paid quota."""
        async def _check():
            bot = self.bot()
            try:
                me = await bot.get_me()
                info = await bot.get_webhook_info()
                return {'username': me.username, 'webhook_url': info.url or ''}
            finally:
                await bot.session.close()

        try:
            result = asyncio.run(_check())
        except Exception as exc:  # noqa: BLE001 - the reason is shown to the admin, the token is masked
            record_error(self.key, RuntimeError(type(exc).__name__))
            raise RuntimeError(mask_secrets(type(exc).__name__)) from None
        record_success(self.key)
        result['webhook_url'] = mask_secrets(result['webhook_url'])
        return result


class DemoTelegramProvider(TelegramProvider):
    """Sends nothing: writes to OutboxMessage (the superuser sees it in the admin) and to the log without text."""

    def _record(self, chat_id, text, photo='') -> SendResult:
        from integrations.models import write_outbox

        body = f'[фото: {photo}]\n{text}' if photo else text
        row = write_outbox('telegram', recipient=chat_id, subject='', body=body)
        logger.info('Telegram (demo): message written to Outbox, text not written to the log')
        return SendResult(ok=True, message_id=row.pk)

    def send_message(self, chat_id, text, buttons=None, parse_mode=None, demo_body=None) -> SendResult:
        if not chat_id:
            return SendResult(ok=False, reason=NOT_CONFIGURED)
        # demo_body: an impersonal marker instead of text (applications: the client's name and phone are not written
        # to Outbox).
        return self._record(chat_id, text if demo_body is None else demo_body)

    def send_photo(self, chat_id, photo, caption='', buttons=None, parse_mode=None) -> SendResult:
        if not chat_id:
            return SendResult(ok=False, reason=NOT_CONFIGURED)
        return self._record(chat_id, caption, photo=photo)

    # Edit/delete (5.2b): recorded in the Outbox with the post id; the id stays the same.
    def _record_change(self, chat_id, message_id, body) -> SendResult:
        if not chat_id or not message_id:
            return SendResult(ok=False, reason=NOT_CONFIGURED)
        self._record(chat_id, body)
        return SendResult(ok=True, message_id=message_id)

    def edit_message_text(self, chat_id, message_id, text, buttons=None, parse_mode=None) -> SendResult:
        return self._record_change(chat_id, message_id, f'[edit #{message_id}]\n{text}')

    def edit_message_caption(self, chat_id, message_id, caption, buttons=None, parse_mode=None) -> SendResult:
        return self._record_change(chat_id, message_id, f'[edit caption #{message_id}]\n{caption}')

    def delete_message(self, chat_id, message_id) -> SendResult:
        return self._record_change(chat_id, message_id, f'[delete #{message_id}]')

    def bot(self):
        raise RuntimeError('In demo mode aiogram.Bot is not created (TELEGRAM_MODE=demo)')


class DisabledTelegramProvider(TelegramProvider):
    """«Не налаштовано» or off: sending is explicitly rejected, the skip is counted in the status."""

    def _skip(self) -> SendResult:
        record_skip(self.key)
        logger.info('Telegram: sending skipped (%s)', self.resolution().reason)
        return SendResult(ok=False, reason=NOT_CONFIGURED)

    def send_message(self, chat_id, text, buttons=None, parse_mode=None, demo_body=None) -> SendResult:
        return self._skip()

    def send_photo(self, chat_id, photo, caption='', buttons=None, parse_mode=None) -> SendResult:
        return self._skip()

    def edit_message_text(self, chat_id, message_id, text, buttons=None, parse_mode=None) -> SendResult:
        return self._skip()

    def edit_message_caption(self, chat_id, message_id, caption, buttons=None, parse_mode=None) -> SendResult:
        return self._skip()

    def delete_message(self, chat_id, message_id) -> SendResult:
        return self._skip()

    def bot(self):
        raise RuntimeError('Telegram is not configured: the bot is unavailable')


def get_telegram_provider() -> TelegramProvider:
    """Implementation by `TELEGRAM_MODE`."""
    res = TelegramProvider().resolution()
    if not res.configured:
        return DisabledTelegramProvider()
    return DemoTelegramProvider() if res.mode == MODE_DEMO else RealTelegramProvider()


def telegram_configured() -> bool:
    """Whether messages can be sent (real with a token, or demo)."""
    return TelegramProvider().is_configured()


def telegram_real_ready() -> bool:
    """A real bot (webhook, polling, commands): real mode and a token is set."""
    res = TelegramProvider().resolution()
    return res.configured and res.mode == MODE_REAL
