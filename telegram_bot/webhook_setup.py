"""Setting the Telegram webhook (task 5.1). Shared code for `run_bot` and (in 5.4) `set_webhook`."""
import re

from django.conf import settings

from core.links import site_url

WEBHOOK_PATH = '/api/v1/telegram/webhook/'
# Allowed secret characters per the Bot API documentation: A-Z a-z 0-9 _ -, length 1-256; we require 32+
# (strength).
_SECRET_RE = re.compile(r'^[A-Za-z0-9_-]{32,256}$')


class WebhookConfigError(Exception):
    """The webhook is missing settings; the text says what to set in .env."""


def build_webhook_config(url: str | None = None) -> tuple[str, str]:
    """(url, secret) from settings or WebhookConfigError. Telegram accepts a webhook only over HTTPS.

    `url` - an explicit address (the argument of `set_webhook`); without it the address = SITE_URL +
    WEBHOOK_PATH.
    """
    secret = str(getattr(settings, 'TELEGRAM_WEBHOOK_SECRET', '') or '').strip()
    if not secret:
        raise WebhookConfigError(
            'TELEGRAM_WEBHOOK_SECRET не задан. Добавьте в .env случайную строку 32+ символа '
            '(только A-Z a-z 0-9 _ -).'
        )
    if not _SECRET_RE.match(secret):
        raise WebhookConfigError('TELEGRAM_WEBHOOK_SECRET должен быть длиной 32-256 символов из A-Z a-z 0-9 _ -.')
    if url is not None:
        url = url.strip()
        if not url.startswith('https://'):
            raise WebhookConfigError('Webhook-URL должен начинаться с https:// (Telegram не принимает HTTP).')
        return url, secret
    site = site_url()
    if not site.startswith('https://'):
        raise WebhookConfigError('SITE_URL должен начинаться с https:// (Telegram не принимает webhook по HTTP).')
    return site + WEBHOOK_PATH, secret


async def install_webhook(bot, url: str, secret: str) -> str:
    """Sets the webhook without resetting accumulated updates; returns the URL from getWebhookInfo."""
    await bot.set_webhook(url, secret_token=secret, drop_pending_updates=False)
    info = await bot.get_webhook_info()
    return info.url
