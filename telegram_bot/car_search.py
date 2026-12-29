"""Search of the private ads in the bot: any message is a query, as in the search line of the site.

«BMW X5 від 2016 до 20000 $» -> the parameters of the site catalogue, so the same query can be saved for
alerts.
"""
import re

from aiogram.filters.callback_data import CallbackData
from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import APIException, ValidationError

from core.c2c import c2c_enabled
from local_listings.filters import apply_local_listing_filters
from local_listings.services import published_ads
from local_listings.submission import OwnerRequest
from local_listings.throttles import OwnerChangeThrottle, enforce_throttles
from saved_searches.kinds import available_kinds
from saved_searches.models import SavedSearch, SavedSearchFrequency, SavedSearchKind
from saved_searches.serializers import SavedSearchSerializer, normalize_saved_filters
from telegram_bot.ad_dialog import Screen, button, error_text, link_rows, linked_user
from telegram_bot.ad_text import NUMBER, THOUSANDS, UNIT, amount, currency_of
from telegram_bot.formatting import esc, format_price
from telegram_bot.prigon_state import SEARCH, locked_request
from telegram_bot.texts import get_text

PAGE_SIZE = 5
QUERY_MAX = 100
SEARCHES_PER_MINUTE = 20  # a search reads the whole catalogue, and anybody may write to the bot

_BOUND = re.compile(
    rf'(?<!\w)(?P<side>від|от|до)\s*(?:(?P<sign>[$€₴])\s*)?{NUMBER}{THOUSANDS}'
    rf'(?:(?:(?P<km>км)|(?P<year>рок[иу]|року|р)|{UNIT})(?!\w))?', re.IGNORECASE)
_SIGNS = {'$': 'USD', '€': 'EUR', '₴': 'UAH'}


class SearchButton(CallbackData, prefix='sr'):
    action: str
    page: int = 1


def parse_query(text: str) -> dict:
    """Catalogue parameters of a typed query. «від/до» with a year is about the year, with «км» - the mileage,
    with another number - the price (dollars unless said otherwise); everything else goes to the text
    search."""
    filters: dict[str, str] = {}

    def take(match) -> str:
        number = amount(match)
        side = 'max' if match['side'].lower() == 'до' else 'min'
        currency = _SIGNS.get(match['sign']) or currency_of(match)
        if match['km']:
            if side == 'max':  # the catalogue has no lower bound of the mileage
                filters['mileage_max'] = number
        # «2к» and «2.000» are money: a year is written as four digits and nothing else
        elif currency is None and not match['thousands'] and re.fullmatch(r'19\d\d|20\d\d|2100', match['number']):
            filters[f'year_{side}'] = number
        else:
            filters[f'price_{side}'] = number
            filters['price_currency'] = currency or filters.get('price_currency', 'USD')
        return ' '

    plain = ' '.join(text[:QUERY_MAX].replace('\x00', ' ').split())  # a narrow space too separates thousands
    words = ' '.join(_BOUND.sub(take, plain).split())
    if words:
        filters['search'] = words
    return filters


def ask() -> Screen:
    return Screen(get_text('search_ask'))


def _too_often(telegram_id: int) -> bool:
    key = f'tg:search:count:{telegram_id}'
    cache.add(key, 0, 60)
    try:
        return cache.incr(key) > SEARCHES_PER_MINUTE
    except ValueError:  # expired between the two calls
        return False


def _found(filters: dict):
    ads = published_ads().select_related('city').order_by('-created_at', '-pk')
    exact = apply_local_listing_filters(ads, filters)
    # count(), not exists(): for one row PostgreSQL leaves the indexes and parses every description (9.79)
    if 'search' not in filters or exact.count():
        return exact
    return apply_local_listing_filters(ads, filters, similar=True)


def start(telegram_id: int) -> Screen:
    """The next messages are queries, even while an ad form is open."""
    if not c2c_enabled():
        return Screen(get_text('ad_closed'), alert=True)
    with locked_request(telegram_id, SEARCH) as pending:
        pending.data = {'query': ''}
    return ask()


def find(telegram_id: int, text: str) -> Screen:
    if not c2c_enabled():
        return Screen(get_text('menu_unknown'))
    text = text.lstrip('•–—-* \u00a0\n')  # an example copied from our hint together with its bullet
    with locked_request(telegram_id, SEARCH) as pending:
        pending.data = {'query': text[:QUERY_MAX]}
    return _results(telegram_id, text, 1)


def turn(telegram_id: int, page: int) -> Screen:
    query = _query(telegram_id)
    return _results(telegram_id, query, page) if query else Screen(get_text('menu_stale'), alert=True)


def _query(telegram_id: int) -> str:
    with locked_request(telegram_id, SEARCH) as pending:
        return pending.data['query'] if pending.data and c2c_enabled() else ''


def ad_line(ad) -> str:
    return get_text('search_item', title=f'{ad.make} {ad.model}', year=ad.year,
                    mileage=f'{ad.mileage_km:,}'.replace(',', ' '), price=format_price(ad.price),
                    currency=ad.currency, city=ad.city.name)


def ad_link(ad) -> list:
    return link_rows('btn_view', f'/local/{ad.pk}', f'{ad.make} {ad.model}, {ad.year}')


def _results(telegram_id: int, query: str, page: int) -> Screen:
    if _too_often(telegram_id):
        return Screen(get_text('menu_slow'))
    filters = parse_query(query)
    try:
        ads = _found(filters)
        total = ads.count()
    except ValidationError:
        total = 0
    if not filters or not total:
        return Screen(get_text('search_none', query=query[:QUERY_MAX]), _save_row())
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    page = min(max(page, 1), pages)
    shown = list(ads[(page - 1) * PAGE_SIZE:page * PAGE_SIZE])
    turns = []
    if page > 1:
        turns.append(button(get_text('btn_page_back'), SearchButton(action='page', page=page - 1)))
    if page < pages:
        turns.append(button(get_text('btn_page_next'), SearchButton(action='page', page=page + 1)))
    return Screen(
        '\n\n'.join([get_text('search_found', count=total), *(ad_line(ad) for ad in shown)]),
        [*(row for ad in shown for row in ad_link(ad)), turns, *_save_row()],
    )


def _save_row() -> list:
    if SavedSearchKind.LOCAL not in available_kinds():
        return []
    return [[button(get_text('btn_search_save'), SearchButton(action='save'))]]


def save(telegram_id: int) -> Screen:
    """The query becomes a saved search of the account: alerts come here and to the site."""
    query = _query(telegram_id)
    if not query:
        return Screen(get_text('menu_stale'), alert=True)
    user = linked_user(telegram_id)
    if user is None:
        return Screen(get_text('ss_need_link'), link_rows('btn_ad_cabinet', '/me/telegram'))
    if SavedSearchKind.LOCAL not in available_kinds():
        return Screen(get_text('ss_closed'), alert=True)
    try:
        enforce_throttles([OwnerChangeThrottle()], OwnerRequest(user))
        filters = normalize_saved_filters(parse_query(query))
        if not filters:
            return Screen(get_text('menu_stale'), alert=True)
        # A search saved before may be paused or daily: the button promises to write soon.
        alerts = {'notify': True, 'frequency': SavedSearchFrequency.INSTANT}
        saved = SavedSearch.objects.filter(user=user, kind=SavedSearchKind.LOCAL, filters=filters).first()
        context = {'request': OwnerRequest(user)}
        if saved:
            serializer = SavedSearchSerializer(saved, data=alerts, partial=True, context=context)
        else:
            serializer = SavedSearchSerializer(
                data={'name': query, 'kind': SavedSearchKind.LOCAL, 'filters': filters, **alerts}, context=context)
        serializer.is_valid(raise_exception=True)
        serializer.save(user=user)
    except APIException as exc:
        return Screen(esc(error_text(exc)))
    return Screen(get_text('search_saved', name=query, minutes=settings.LOT_ALERTS_INTERVAL_MINUTES,
                           limit=settings.LOT_ALERTS_MAX_PER_DAY))
