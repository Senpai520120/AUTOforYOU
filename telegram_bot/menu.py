"""The main menu: what the bot can do, as buttons. Which buttons there are depends on the account of the chat.

A visitor searches cars and leaves requests, a linked account also has its ads, searches and requests, a master opens
on the master's menu (``master_menu``), a broker sees how many leads wait. Every function is a sync step -> ``Screen``.
"""

from aiogram.types import InlineKeyboardButton
from django.utils.timezone import localtime

from core.c2c import c2c_enabled
from core.modules import module_enabled
from leads.models import Lead, LeadStatus
from leads.services import client_status
from local_listings.phone import verified_phone
from local_listings.services import published_ads
from messaging.services import unread_count_for_user
from saved_searches.kinds import available_kinds
from services.models import ServiceRequest
from site_settings.models import SiteSettings
from telegram_bot import car_search, master_menu
from telegram_bot.ad_dialog import (
    MenuButton,
    Screen,
    button,
    form,
    has_dialog,
    in_pairs,
    link_rows,
    linked_user,
    locked_state,
    mine,
    section_open_for,
)
from telegram_bot.formatting import listing_card_html
from telegram_bot.prigon_state import pending_kind
from telegram_bot.search_handlers import SearchButton as SavedSearchButton
from telegram_bot.texts import get_text

LIST_SIZE = 5


def _go(key: str, action: str, count: int = 0):
    text = get_text(key)
    return button(f'{text} · {count}' if count else text, MenuButton(action=action))


def _channel_row() -> list:
    url = SiteSettings.load().telegram_channel_url
    if not url.startswith('https://'):
        return []
    return [[InlineKeyboardButton(text=get_text('btn_menu_channel'), url=url)]]


# ─── Home ────────────────────────────────────────────────────────────────────

def home(telegram_id: int) -> Screen:
    """The first screen of this chat: the master's menu for a master, the common one for everybody else."""
    _forget_edit(telegram_id)
    user = linked_user(telegram_id)
    profile = master_menu.profile_of(user)
    return common(telegram_id) if profile is None else master_menu.home(profile)


def _forget_edit(telegram_id: int) -> None:
    """Whoever left for the menu is not typing a new price any more. A draft of an ad stays."""
    if has_dialog(telegram_id):
        with locked_state(telegram_id) as state:
            state.edit = None


def common(telegram_id: int) -> Screen:
    user = linked_user(telegram_id)
    buttons = [_go('btn_menu_prigon', 'prigon')]
    if c2c_enabled():
        buttons.append(_go('btn_menu_find', 'find'))
    if c2c_enabled() or module_enabled('lots'):
        buttons.append(_go('btn_menu_fresh', 'fresh'))
    if section_open_for(telegram_id):
        buttons += [form('btn_menu_sell', 'new'), mine('btn_ad_mine', 'list')]
    if user is not None:
        if available_kinds():
            buttons.append(button(get_text('btn_menu_searches'), SavedSearchButton(action='list')))
        buttons += [_go('btn_menu_requests', 'requests'), _go('btn_menu_account', 'account')]
    buttons.append(_go('btn_menu_contacts', 'contacts'))
    rows = in_pairs(buttons)
    if master_menu.profile_of(user) is not None:
        rows.append([master_menu.go('btn_menu_master', 'home')])
    if user is not None and user.is_broker:
        rows += link_rows('btn_menu_broker', '/broker/leads', str(Lead.objects.filter(status=LeadStatus.NEW).count()))
    rows += _channel_row()
    text = get_text('start')
    if user is None:
        text += '\n\n' + get_text('menu_guest')
        rows += link_rows('btn_menu_link', '/me/telegram')
    return Screen(text, rows, home=False)


def other_link() -> Screen:
    return Screen(get_text('start_other_payload'), link_rows('btn_menu_link', '/me/telegram'))


# ─── Cars ────────────────────────────────────────────────────────────────────

def fresh(telegram_id: int) -> Screen:
    """The newest lots and private ads of the open catalogues together."""
    items = []
    if module_enabled('lots'):
        items += [(lot.created_at, *_lot(lot)) for lot in _lots()]
    if c2c_enabled():
        ads = published_ads().select_related('city').order_by('-created_at', '-pk')[:LIST_SIZE]
        items += [(ad.created_at, car_search.ad_line(ad), car_search.ad_link(ad)) for ad in ads]
    if not items:
        return Screen(get_text('latest_empty'), _channel_row())
    items = sorted(items, key=lambda item: item[0], reverse=True)[:LIST_SIZE]
    find = [[_go('btn_menu_find', 'find')]] if c2c_enabled() else []
    return Screen('\n\n'.join(text for _, text, _ in items),
                  [*(row for _, _, rows in items for row in rows), *find, *_channel_row()])


def fresh_in_group(telegram_id: int) -> Screen:
    """The same cars without the buttons of the menu: they answer in a private chat only."""
    screen = fresh(telegram_id)
    return Screen(screen.text, [row for row in screen.rows if all(item.url for item in row)], home=False)


def _lots():
    from listings.models import Listing

    return Listing.objects.filter(
        status__in=['in_stock', 'in_transit'], channel='retail', availability='active', is_hidden=False,
    ).select_related('vehicle').order_by('-created_at')[:LIST_SIZE]


def _lot(lot) -> tuple[str, list]:
    name = (lot.vehicle.make, lot.vehicle.model, lot.vehicle.year)
    return (listing_card_html(name, lot.price, lot.currency, lot.get_status_display()),
            link_rows('btn_view', f'/listings/{lot.pk}', ' '.join(str(part) for part in name if part)))


# ─── The account and its requests ────────────────────────────────────────────

def _need_link() -> Screen:
    return Screen(get_text('menu_need_link'), link_rows('btn_menu_link', '/me/telegram'))


def requests(telegram_id: int) -> Screen:
    """Import requests and requests to masters of this account, newest first."""
    user = linked_user(telegram_id)
    if user is None:
        return _need_link()
    rows = [(lead.created_at, lead.public_id, LeadStatus(client_status(lead.status)).label)
            for lead in Lead.objects.filter(user=user).order_by('-created_at', '-pk')[:LIST_SIZE]]
    links = link_rows('btn_menu_requests_site', '/me/leads')
    if module_enabled('services'):
        jobs = ServiceRequest.objects.filter(author=user).select_related('category')[:LIST_SIZE]
        rows += [(job.created_at, job.category.name, job.get_status_display()) for job in jobs]
        links += link_rows('btn_menu_jobs_site', '/me/service-requests')
    if not rows:
        return Screen(get_text('menu_requests_empty'), [[_go('btn_menu_prigon', 'prigon')]])
    lines = [get_text('menu_request', name=name, status=status, date=f'{localtime(created):%d.%m.%Y}')
             for created, name, status in sorted(rows, reverse=True)]
    return Screen('\n'.join([get_text('menu_requests'), *lines]), links)


def account(telegram_id: int) -> Screen:
    user = linked_user(telegram_id)
    if user is None:
        return _need_link()
    confirmed = bool(verified_phone(user))
    rows = [] if confirmed else [[_go('btn_menu_phone', 'phone')]]
    text = get_text('menu_account', phone=get_text('menu_phone_yes' if confirmed else 'menu_phone_no'),
                    unread=unread_count_for_user(user))
    return Screen(text, [
        *rows, *link_rows('btn_menu_messages', '/me/messages'), *link_rows('btn_menu_notices', '/me/notifications'),
        *link_rows('btn_ad_cabinet', '/me'), [_go('btn_menu_unlink', 'unlink')],
    ])


def ask_unlink(telegram_id: int) -> Screen:
    if linked_user(telegram_id) is None:
        return Screen(get_text('unlink_not_linked'))
    return Screen(get_text('menu_unlink_ask'), [
        [_go('btn_menu_unlink_yes', 'unlink_yes'), _go('btn_ad_cancel', 'account')]], home=False)


def unlink(telegram_id: int) -> Screen:
    from telegram_bot.models import unlink_telegram
    from users.models import CustomUser

    user_id = CustomUser.objects.filter(telegram_id=telegram_id).values_list('pk', flat=True).first()
    done = user_id is not None and unlink_telegram(user_id)
    return Screen(get_text('unlink_ok' if done else 'unlink_not_linked'))


def contacts(telegram_id: int) -> Screen:
    """The broker's side: the public contacts of the site and the request form."""
    site = SiteSettings.load()
    lines = [get_text('menu_contact', label=label, value=value) for label, value in (
        ('Телефон', site.phone), ('Email', site.support_email), ('Менеджер', site.manager_contact)) if value]
    return Screen('\n'.join([get_text('menu_contacts'), *lines]), [
        [_go('btn_menu_prigon', 'prigon')], *link_rows('btn_menu_contacts_site', '/contacts'), *_channel_row()])


# ─── Whatever nobody else has answered ───────────────────────────────────────

def unknown(telegram_id: int, text: str) -> Screen:
    if text.startswith('/'):
        name = text[1:].split()[0].split('@')[0] if text[1:].strip() else ''
        return Screen(get_text('ad_closed' if name in ('sell', 'myads') else 'menu_unknown'))
    if text and c2c_enabled():
        return car_search.find(telegram_id, text)
    if not text and (pending_kind(telegram_id) or has_dialog(telegram_id)):
        return Screen(get_text('menu_need_text'))
    return Screen(get_text('menu_unknown'))
