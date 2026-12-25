"""Telegram message about new ads of a saved search: the cars themselves, with a button to each."""
from urllib.parse import urlencode

from django.conf import settings

from telegram_bot.formatting import format_price
from telegram_bot.texts import get_text

SHOWN = 5  # the rest is behind one button: a longer message is not read on a phone
BUTTON_MAX = 60


def ads_message(name: str, ads, total: int, params: dict) -> tuple[str, list[dict] | None]:
    """Plain text and link buttons for `send_notification`."""
    shown = ads[:SHOWN]
    parts = [get_text('ss_alert', name=name, count=total)]
    parts += [get_text(
        'ss_alert_item', title=f'{ad.make} {ad.model}', year=ad.year, price=format_price(ad.price),
        currency=ad.currency, mileage=f'{ad.mileage_km:,}'.replace(',', ' '), city=ad.city.name) for ad in shown]
    rest = total - len(shown)
    if rest > 0:
        parts.append(get_text('ss_alert_rest', count=rest))
    return '\n\n'.join(parts), _buttons(shown, rest, params)


def _buttons(ads, rest: int, params: dict) -> list[dict] | None:
    site = settings.SITE_URL.rstrip('/')
    if not site.startswith('https://'):
        return None  # Telegram refuses the whole message with a link to a dev address
    view = get_text('btn_view')
    rows = [{'text': f'{view}: {ad.make} {ad.model}, {ad.year}'[:BUTTON_MAX], 'url': f'{site}/local/{ad.pk}'}
            for ad in ads]
    if rest > 0:
        query = f'?{urlencode(params)}' if params else ''
        rows.append({'text': get_text('btn_ss_all'), 'url': f'{site}/ua{query}'})
    return rows
