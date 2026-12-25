"""The master's menu: requests of clients, the feed and an offer, without opening the site.

The rules are in ``services.master`` and ``services.feed``; an id in a button is untrusted, every step looks it up
among what this master may see. The client's phone is shown in a pop-up only: a message would keep it in the chat
after the site has closed it for the master.
"""
from aiogram.filters.callback_data import CallbackData
from django.core.paginator import Paginator
from django.http import Http404
from django.utils.timezone import localtime
from rest_framework.exceptions import APIException, PermissionDenied

from core.modules import module_enabled
from local_listings.submission import OwnerRequest
from local_listings.throttles import OwnerChangeThrottle, enforce_throttles
from local_listings.validators import plain_number
from services import feed, master
from services.feed_serializers import OfferCreateSerializer
from services.models import OfferPriceType, ProProfile, ProStatus, RequestStatus
from services.serializers import IncomingRequestSerializer
from telegram_bot.ad_dialog import MenuButton, Screen, button, error_text, in_pairs, link_rows, linked_user
from telegram_bot.formatting import esc, format_price
from telegram_bot.prigon_state import OFFER, locked_request
from telegram_bot.texts import get_text
from users.permissions import IsEmailVerified

PAGE_SIZE = 6
TEXT_MAX = 1500  # a Telegram message holds 4096 characters
STATUS_BUTTONS = {
    RequestStatus.NEW: (('btn_ms_accept', 'accept'), ('btn_ms_decline', 'decline')),
    RequestStatus.ACCEPTED: (('btn_ms_done', 'done'), ('btn_ms_decline', 'decline')),
}


class MasterButton(CallbackData, prefix='ms'):
    action: str
    pk: int = 0


class OfferButton(CallbackData, prefix='of'):
    """Apart from the menu: these buttons answer the open offer, the others abandon it."""
    action: str
    pk: int


class OfferThrottle(OwnerChangeThrottle):
    """The site's limit of offers, on the same counter."""
    scope = 'service_offer'
    message = 'Забагато відгуків. Спробуйте пізніше'


def go(key: str, action: str, pk: int = 0, count: int = 0):
    text = get_text(key)
    return button(f'{text} · {count}' if count else text, MasterButton(action=action, pk=pk))


def profile_of(user) -> ProProfile | None:
    """None: not a master, blocked by a moderator, or the section is closed."""
    if user is None or not module_enabled('services'):
        return None
    return ProProfile.objects.filter(user=user).exclude(status=ProStatus.BLOCKED).first()


def _feed_open(profile) -> bool:
    return module_enabled('service_feed') and profile.status == ProStatus.PUBLISHED


# ─── Steps ───────────────────────────────────────────────────────────────────

def run_step(telegram_id: int, action, *args) -> Screen:
    """``action(telegram_id, profile, *args)`` with the account and the profile read anew."""
    if not module_enabled('services'):
        return Screen(get_text('ms_closed'), alert=True)
    user = linked_user(telegram_id)
    if user is None:
        return Screen(get_text('menu_need_link'), link_rows('btn_menu_link', '/me/telegram'))
    profile = profile_of(user)
    if profile is None:
        return Screen(get_text('ms_no_profile'), link_rows('btn_ms_profile', '/me/master'))
    try:
        return action(telegram_id, profile, *args)
    except Http404:
        return Screen(get_text('ms_not_found'), [[go('btn_ms_requests', 'list', 1)]])
    except APIException as exc:
        return Screen(esc(error_text(exc)), [[go('btn_ms_requests', 'list', 1)]])


def home(profile) -> Screen:
    new = master.incoming_requests(profile.user).filter(status=RequestStatus.NEW).count()
    buttons = [go('btn_ms_requests', 'list', 1, count=new)]
    if _feed_open(profile):
        buttons.append(go('btn_ms_feed', 'feed', 1, count=feed.unseen_count(profile)))
    links = link_rows('btn_ms_profile', '/me/master')
    if module_enabled('service_booking'):
        links += link_rows('btn_ms_calendar', '/me/master-requests/calendar')
    return Screen(get_text('ms_home', status=profile.get_status_display()), [
        *in_pairs(buttons), *links,
        [button(get_text('btn_menu_common'), MenuButton(action='common')),
         button(get_text('btn_menu_account'), MenuButton(action='account'))],
    ], home=False)


# ─── Requests to this master ─────────────────────────────────────────────────

def show_list(telegram_id: int, profile, number: int) -> Screen:
    page = Paginator(master.incoming_requests(profile.user), PAGE_SIZE).get_page(number)
    if not page.paginator.count:
        return Screen(get_text('ms_list_empty'), _feed_row(profile))
    rows = [[go_text(f'{job.category.name} · {job.get_status_display()} · {localtime(job.created_at):%d.%m}', job.pk)]
            for job in page]
    return Screen(get_text('ms_list', count=page.paginator.count), [*rows, _turns('list', page)])


def _feed_row(profile) -> list:
    return [[go('btn_ms_feed', 'feed', 1)]] if _feed_open(profile) else []


def go_text(text: str, pk: int):
    return button(text, MasterButton(action='open', pk=pk))


def _turns(action: str, page) -> list:
    turns = []
    if page.has_previous():
        turns.append(go('btn_page_back', action, page.previous_page_number()))
    if page.has_next():
        turns.append(go('btn_page_next', action, page.next_page_number()))
    return turns


def show_card(telegram_id: int, profile, pk: int, note: str = '') -> Screen:
    job = _job(profile, pk)
    data = IncomingRequestSerializer(job).data  # what the site hides from the master is hidden here
    lines = [note, get_text('ms_card', service=job.category.name, status=job.get_status_display()),
             *_about(data)]
    if job.desired_date:
        lines.append(get_text('ad_line', label='Бажана дата', value=f'{job.desired_date:%d.%m.%Y}'))
    buttons = [go(key, action, pk) for key, action in STATUS_BUTTONS.get(job.status, ())]
    phone = [[go('btn_ms_phone', 'phone', pk)]] if data['contact_phone'] else []
    return Screen('\n'.join(filter(None, lines)), [
        *phone, buttons, *link_rows('btn_ad_open', '/me/master-requests'), [go('btn_ad_list', 'list', 1)]])


def _job(profile, pk: int):
    job = master.incoming_requests(profile.user).filter(pk=pk).first()
    if job is None:
        raise Http404
    return job


def _about(data) -> list[str]:
    car = ' '.join(str(part) for part in (data['car_make'], data['car_model'], data['car_year']) if part)
    text = data['description']
    if len(text) > TEXT_MAX:
        text = text[:TEXT_MAX] + '…'
    return [get_text('ad_line', label=label, value=value) for label, value in (('Авто', car), ('Опис', text)) if value]


def show_phone(telegram_id: int, profile, pk: int) -> Screen:
    phone = IncomingRequestSerializer(_job(profile, pk)).data['contact_phone']
    return Screen(get_text('ms_phone', phone=phone) if phone else get_text('ms_phone_none'), alert=True)


def ask_decline(telegram_id: int, profile, pk: int) -> Screen:
    _job(profile, pk)
    return Screen(get_text('ms_decline_ask'), [
        [go('btn_ms_decline_yes', 'decline_yes', pk), go('btn_ad_cancel', 'open', pk)]], home=False)


def set_status(telegram_id: int, profile, pk: int, status: str) -> Screen:
    enforce_throttles([OwnerChangeThrottle()], OwnerRequest(profile.user))
    try:
        master.change_status(profile.user, pk, status)
    except APIException as exc:
        return show_card(telegram_id, profile, pk, esc(error_text(exc)))
    return show_card(telegram_id, profile, pk, get_text('my_saved'))


# ─── The feed ────────────────────────────────────────────────────────────────

def show_feed(telegram_id: int, profile, number: int, note: str = '') -> Screen:
    """One request at a time, with its actions under it."""
    if not _feed_open(profile):
        return Screen(get_text('ms_feed_closed'))
    feed.mark_feed_seen(profile)
    requests = feed.with_offers_count(master.with_own_offers(
        feed.in_city(feed.visible_to(profile), profile), profile).select_related('category', 'city'))
    page = Paginator(requests.order_by('-created_at', '-pk'), 1).get_page(number)
    if not page.paginator.count:
        return Screen('\n\n'.join(filter(None, [note, get_text('ms_feed_empty')])))
    item = page.object_list[0]
    lines = [note, get_text('ms_feed_card', number=page.number, total=page.paginator.count, service=item.category.name,
                            city=item.city.name, until=f'{localtime(item.expires_at):%d.%m %H:%M}',
                            offers=item.offers_count),
             *_about({name: getattr(item, name) for name in ('car_make', 'car_model', 'car_year', 'description')}),
             get_text('ad_line', label='Зустріч', value=item.get_visit_display())]
    if item.budget_uah:
        lines.append(get_text('ad_line', label='Бюджет', value=f'{format_price(item.budget_uah)} грн'))
    own = next(iter(item.own_offers), None)
    if own:
        lines.append(get_text('ms_own_offer', price=format_price(own.price_uah), status=own.get_status_display()))
    answer = [] if own else [[go('btn_ms_offer', 'offer', item.pk)]]
    return Screen('\n'.join(filter(None, lines)), [
        *answer, _turns('feed', page), *link_rows('btn_ad_open', f'/me/master-requests/feed?request={item.pk}')])


# ─── An offer: price, its kind, a comment, sending ───────────────────────────

def _question(text: str, rows=()) -> Screen:
    return Screen(text, [*rows, [go('btn_ad_cancel', 'feed', 1)]], home=False)


def start_offer(telegram_id: int, profile, pk: int) -> Screen:
    if not _feed_open(profile) or not feed.visible_to(profile).filter(pk=pk).exists():
        raise Http404
    if not IsEmailVerified().has_permission(OwnerRequest(profile.user), None):
        raise PermissionDenied(IsEmailVerified.message)
    with locked_request(telegram_id, OFFER) as pending:
        pending.data = {'pk': pk}
    return _question(get_text('ms_ask_price'))


def _check(name: str, value):
    return OfferCreateSerializer().fields[name].run_validation(value)


def take_text(telegram_id: int, profile, text: str) -> Screen:
    """A message while an offer is open: the price first, the comment after the kind of the price."""
    with locked_request(telegram_id, OFFER) as pending:
        data = pending.data
        if data is None:
            return Screen(get_text('menu_stale'))
        if 'price_uah' not in data:
            try:
                data['price_uah'] = str(_check('price_uah', plain_number(text)))
            except APIException as exc:
                return _question(f'{esc(error_text(exc))}\n\n{get_text("ms_ask_price")}')
            return _ask_kind(data)
        if 'price_type' not in data:
            return _ask_kind(data)
        try:
            data['text'] = OfferCreateSerializer().validate_text(_check('text', text))
        except APIException as exc:
            return _question(f'{esc(error_text(exc))}\n\n{get_text("ms_ask_text")}')
        return _preview(data)


def _ask_kind(data: dict) -> Screen:
    return _question(get_text('ms_ask_kind'), [
        [button(kind.label, OfferButton(action=kind.value, pk=data['pk'])) for kind in OfferPriceType]])


def _preview(data: dict, note: str = '') -> Screen:
    text = get_text(
        'ms_offer_preview', kind=OfferPriceType(data['price_type']).label, price=format_price(data['price_uah']),
        text=data['text'],
    )
    return _question('\n\n'.join(filter(None, [note, text])), [[button(get_text('btn_ms_send'), OfferButton(action='send', pk=data['pk']))]])


def press_offer(telegram_id: int, profile, action: str, pk: int) -> Screen:
    """``pk`` ties a button to its offer: one of an old message must not answer for another request."""
    with locked_request(telegram_id, OFFER) as pending:
        data = pending.data
        if data is None or data['pk'] != pk or 'price_uah' not in data:
            return Screen(get_text('menu_stale'), alert=True)
        if action in OfferPriceType.values:
            data['price_type'] = action
            return _preview(data) if 'text' in data else _question(get_text('ms_ask_text'))
        if action != 'send' or 'text' not in data:
            return Screen(get_text('menu_stale'), alert=True)
        try:
            enforce_throttles([OwnerChangeThrottle(), OfferThrottle()], OwnerRequest(profile.user))
        except APIException as exc:
            return _preview(data, esc(error_text(exc)))
        pending.data = None  # whatever the answer is, a second press finds nothing
    if not _feed_open(profile):
        return Screen(get_text('ms_feed_closed'))
    if not IsEmailVerified().has_permission(OwnerRequest(profile.user), None):
        raise PermissionDenied(IsEmailVerified.message)
    try:
        master.send_offer(profile.user, pk, {name: data[name] for name in ('price_uah', 'price_type', 'text')})
    except APIException as exc:
        return show_feed(telegram_id, profile, 1, esc(error_text(exc)))
    return show_feed(telegram_id, profile, 1, get_text('ms_offer_sent'))
