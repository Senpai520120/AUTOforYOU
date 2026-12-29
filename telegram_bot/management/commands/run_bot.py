import asyncio
import logging

from asgiref.sync import async_to_sync, sync_to_async
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from telegram_bot.bot_commands import install_bot_commands
from telegram_bot.provider import get_telegram_provider, telegram_real_ready
from telegram_bot.webhook_setup import WebhookConfigError, build_webhook_config, install_webhook

logger = logging.getLogger(__name__)


async def _install_commands(bot) -> None:
    """Command menu at startup. A failure (network, limit) must not stop the bot: the menu can be set later."""
    try:
        await install_bot_commands(bot)
    except Exception as exc:  # noqa: BLE001
        logger.warning('run_bot: failed to set the command menu (%s); repeat manage.py set_bot_commands',
                       type(exc).__name__)


async def fresh_db_connection(handler, event, data):
    """Polling has no request cycle, so nothing else drops a connection that a PostgreSQL restart has killed.

    sync_to_async is thread sensitive: this runs in the thread of the handlers' database calls.
    """
    await sync_to_async(close_old_connections)()
    return await handler(event, data)


class Command(BaseCommand):
    help = (
        'Starts the Telegram bot.\n'
        'Requires TELEGRAM_BOT_TOKEN in .env.\n'
        'Without a token it exits with a message; the site keeps working.'
    )

    def handle(self, *args, **options):
        if not telegram_real_ready():
            self.stderr.write(
                self.style.ERROR(
                    '\n'
                    '❌  TELEGRAM_BOT_TOKEN is not set.\n'
                    '    Add the line to .env:\n'
                    '    TELEGRAM_BOT_TOKEN=<token from @BotFather>\n'
                    '\n'
                    '    The site and API work as usual — the bot simply will not be started.\n'
                )
            )
            return

        mode = str(getattr(settings, 'TELEGRAM_UPDATES_MODE', 'polling') or 'polling').strip().lower()
        if mode not in ('polling', 'webhook'):
            raise CommandError(f'TELEGRAM_UPDATES_MODE={mode!r}: polling or webhook is allowed.')
        if mode == 'webhook':
            # We check the configuration before the network: on error we do not touch the webhook.
            try:
                url, secret = build_webhook_config()
            except WebhookConfigError as exc:
                raise CommandError(str(exc)) from None

        from core.monitoring import init_monitoring
        init_monitoring('bot')  # error monitoring (7.6); empty SENTRY_DSN - disabled
        if mode == 'webhook':
            # Not asyncio.run: it reads the menu texts in a helper thread whose DB connection nobody closes.
            async_to_sync(self._run_webhook)(url, secret)
            self.stdout.write(self.style.SUCCESS('Webhook installed: ' + url))
            return
        self.stdout.write(self.style.SUCCESS('🤖 Starting Telegram bot (polling)...'))
        asyncio.run(self._run())

    @staticmethod
    async def _run_webhook(url: str, secret: str) -> None:
        # Without delete_webhook and without polling: restarting the webhook container does not remove it.
        bot = get_telegram_provider().bot()
        try:
            await install_webhook(bot, url, secret)
            await _install_commands(bot)
        finally:
            await bot.session.close()

    @staticmethod
    async def _run() -> None:
        from telegram_bot.dispatcher import get_dispatcher

        bot = get_telegram_provider().bot()

        # Idempotent: we remove the webhook before polling, to avoid a conflict if the previous run
        # was in webhook mode. Accumulated updates are not discarded (07-Q9).
        await bot.delete_webhook(drop_pending_updates=False)

        await _install_commands(bot)

        dp = get_dispatcher()

        # Polling only: the webhook runs inside a Django request, which manages its connection itself.
        dp.update.outer_middleware.register(fresh_db_connection)
        try:
            await dp.start_polling(bot)
        finally:
            dp.update.outer_middleware.unregister(fresh_db_connection)
            await bot.session.close()
