"""Тексты Telegram-сообщений с экранированием (задача 5.1, 07-S3).

Единственная точка, где значения из БД и от пользователя попадают в HTML-разметку
(`parse_mode='HTML'`). Хендлеры и задача публикации в канал строят текст только здесь.
Шаблоны из админки (`BotText`, 5.4) подставляют значения через `esc()` (см. `texts.get_text`).
"""
from html import escape


def esc(value) -> str:
    """Экранирует `<`, `>`, `&` и кавычки: значение показывается буквально, разметку не меняет."""
    return escape(str(value), quote=True)


def split_text(text: str, limit: int) -> list[str]:
    """Parts of at most ``limit`` UTF-16 units: Telegram counts its limits in them, and an emoji takes two."""
    parts, start, size = [], 0, 0
    for index, char in enumerate(text):
        units = 2 if ord(char) > 0xFFFF else 1
        if size + units > limit:
            parts.append(text[start:index])
            start, size = index, 0
        size += units
    return [*parts, text[start:]] if text else []


def listing_card_html(title_parts, price, currency, status=None, *, prefix='', url=None) -> str:
    """Карточка объявления: в боте (есть `status`) или в канале (есть `url`).

    Шаблоны берутся из `BotText` (`latest_item`, `channel_listing`), значения подставляются
    экранированными. `prefix` - готовая доверенная разметка (плашка «терміновий викуп» из `BotText`),
    пользовательские данные сюда не передавать.
    """
    from telegram_bot.texts import get_text

    title = ' '.join(str(p) for p in title_parts if p not in (None, ''))
    if url:
        body = get_text('channel_listing', title=title, price=price, currency=currency, url=url)
    else:
        body = get_text('latest_item', title=title, price=price, currency=currency, status=status or '')
    return prefix + body


def format_price(price) -> str:
    """Decimal -> '500 000' (or '12 500.50' with kopecks), no float."""
    from decimal import Decimal

    value = Decimal(str(price))
    if value == value.to_integral_value():
        return f'{value.quantize(Decimal(1)):,}'.replace(',', ' ')
    return f'{value.quantize(Decimal("0.01")):,}'.replace(',', ' ')


def local_listing_card_html(listing, *, url) -> str:
    """Channel post of a C2C ad (5.3): public fields only, all escaped by `get_text`.

    Never add the phone, the owner's name/email or the description: the description may
    carry contacts (antispam `has_contact_in_text`), and the post outlives the ad.
    """
    from telegram_bot.texts import get_text

    return get_text(
        'channel_local_listing',
        title=f'{listing.make} {listing.model}', year=listing.year,
        mileage=f'{listing.mileage_km:,}'.replace(',', ' '),
        price=format_price(listing.price), currency=listing.currency,
        price_type=listing.get_price_type_display(), city=listing.city.name, url=url,
    )
