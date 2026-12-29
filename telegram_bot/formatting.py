"""Telegram message texts with escaping (task 5.1, 07-S3).

The only place where values from the DB and from users get into HTML markup
(`parse_mode='HTML'`). Handlers and the channel publishing task build text only here.
Templates from the admin (`BotText`, 5.4) insert values via `esc()` (see `texts.get_text`).
"""
from html import escape


def esc(value) -> str:
    """Escapes `<`, `>`, `&` and quotes: the value is shown literally and does not change the markup."""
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
    """Listing card: in the bot (has `status`) or in the channel (has `url`).

    Templates come from `BotText` (`latest_item`, `channel_listing`); values are inserted escaped.
    `prefix` is ready trusted markup (the «терміновий викуп» badge from `BotText`);
    do not pass user data here.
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


# What the card below reads of the ad: a change of any of these edits the published post (a test compares).
LOCAL_CARD_FIELDS = ('make', 'model', 'year', 'mileage_km', 'price', 'currency', 'price_type', 'city_id')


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
