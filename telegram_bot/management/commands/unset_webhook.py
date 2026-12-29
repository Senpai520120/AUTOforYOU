import asyncio

from django.core.management.base import BaseCommand, CommandError

from telegram_bot.provider import get_telegram_provider, telegram_real_ready


class Command(BaseCommand):
    help = (
        'Снимает Telegram webhook, оставленный предыдущим ботом.\n'
        'Используйте перед запуском run_bot (polling), '
        'если старый бот работал в webhook-режиме.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--drop-pending', action='store_true',
            help='Discard the accumulated but not yet processed updates (by default they are kept)',
        )

    def handle(self, *args, **options):
        if not telegram_real_ready():
            raise CommandError(
                'TELEGRAM_BOT_TOKEN is not set. Add it to .env and retry.'
            )
        asyncio.run(self._run(options['drop_pending']))

    async def _run(self, drop_pending: bool = False) -> None:
        bot = get_telegram_provider().bot()
        try:
            info_before = await bot.get_webhook_info()
            if info_before.url:
                self.stdout.write(f'Current webhook: {info_before.url}')
            else:
                self.stdout.write('Webhook was not set.')

            await bot.delete_webhook(drop_pending_updates=drop_pending)

            info_after = await bot.get_webhook_info()
            if not info_after.url:
                self.stdout.write(
                    self.style.SUCCESS('OK: webhook removed. Now you can run: python manage.py run_bot')
                )
            else:
                self.stdout.write(
                    self.style.WARNING(f'WARNING: webhook is still active: {info_after.url}')
                )
        finally:
            await bot.session.close()
