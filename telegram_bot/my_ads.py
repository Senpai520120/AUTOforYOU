"""Own ads in the bot: list, card and changes. The rules are in ``local_listings.submission`` and ``transitions``.

The id in a button is untrusted: every function reads the ad through ``own_listings`` or a service that does.
"""
import time

from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404
from django.utils.timezone import localtime
from rest_framework.exceptions import APIException

from local_listings.models import LocalListing, SoldWhereOption
from local_listings.moderation_notify import listing_title
from local_listings.services import REMODERATED_STATUSES, can_renew, free_price_change_percent
from local_listings.submission import delete_own_listing, edit_own_listing, own_listings, renew_own_listing
from local_listings.transitions import OWNER_TRANSITIONS
from local_listings.validators import plain_number
from telegram_bot.ad_dialog import (
    EDIT_SECONDS,
    MineButton,
    Screen,
    State,
    button,
    error_text,
    form,
    in_pairs,
    link_rows,
    mine,
)
from telegram_bot.formatting import esc, format_price
from telegram_bot.texts import get_text

Status = LocalListing.Status
PAGE_SIZE = 8


def _own(user, pk: int) -> LocalListing:
    return get_object_or_404(own_listings(user), pk=pk)


def show_list(user, state: State, page: str = '1') -> Screen:
    state.edit = None
    page = Paginator(own_listings(user).order_by('-created_at', '-pk'), PAGE_SIZE).get_page(page)
    if not page.paginator.count:
        return Screen(get_text('my_empty'), [[form('btn_ad_new', 'new')]])
    rows = [[button(f'{listing_title(ad)} · {ad.get_status_display()}', MineButton(action='open', pk=ad.pk))]
            for ad in page]
    turns = []
    if page.has_previous():
        turns.append(mine('btn_ad_newer', 'list', value=str(page.previous_page_number())))
    if page.has_next():
        turns.append(mine('btn_ad_older', 'list', value=str(page.next_page_number())))
    return Screen(get_text('my_list', count=page.paginator.count), [*rows, turns, [form('btn_ad_new', 'new')]])


def show_card(user, state: State, pk: int) -> Screen:
    state.edit = None
    return _card(_own(user, pk))


def _card(ad: LocalListing, note: str = '') -> Screen:
    lines = [note, get_text('my_card', title=listing_title(ad), price=format_price(ad.price), currency=ad.currency,
                            status=ad.get_status_display())]
    if ad.expires_at and ad.status in (Status.ACTIVE, Status.HIDDEN):
        lines.append(get_text('my_until', date=f'{localtime(ad.expires_at):%d.%m.%Y}'))
    reason = {Status.REJECTED: ad.rejection_reason, Status.BLOCKED: ad.blocked_reason}.get(ad.status)
    if reason:
        lines.append(get_text('my_reason', reason=reason))

    buttons = []
    if ad.status not in (Status.SOLD, Status.BLOCKED):
        buttons += [mine('btn_ad_price', 'price', ad.pk), mine('btn_ad_description', 'description', ad.pk)]
    for target, key, action in (
        (Status.HIDDEN, 'btn_ad_hide', 'hide'), (Status.ACTIVE, 'btn_ad_show', 'show'),
        (Status.SOLD, 'btn_ad_sold', 'sold'),
    ):
        if ad.status in OWNER_TRANSITIONS[target][0]:
            buttons.append(mine(key, action, ad.pk))
    if can_renew(ad):
        buttons.append(mine('btn_ad_renew', 'renew', ad.pk))
    if ad.status != Status.BLOCKED:
        buttons.append(mine('btn_ad_delete', 'delete', ad.pk))
    return Screen('\n\n'.join(filter(None, lines)), [
        *in_pairs(buttons), *link_rows('btn_ad_open', f'/local/{ad.pk}'),
        *(link_rows('btn_ad_edit', f'/local/{ad.pk}/edit') if ad.status not in (Status.SOLD, Status.BLOCKED) else []),
        [mine('btn_ad_list', 'list')],
    ])


# ─── Changes ─────────────────────────────────────────────────────────────────

def _change(user, pk: int, data: dict) -> Screen:
    try:
        return _card(edit_own_listing(user, pk, data), get_text('my_saved'))
    except APIException as exc:
        return _card(_own(user, pk), esc(error_text(exc)))


def ask_value(user, state: State, pk: int, field: str) -> Screen:
    """The next message of the user is the new price or description."""
    ad = _own(user, pk)
    state.edit = {'pk': pk, 'field': field, 'until': time.time() + EDIT_SECONDS}
    return _value_question(ad, field)


def _value_question(ad: LocalListing, field: str, note: str = '') -> Screen:
    if field == 'price':
        question = get_text('my_ask_price', currency=ad.currency, price=format_price(ad.price))
    else:
        question = get_text('my_ask_description')
    warning = ''
    if ad.status in REMODERATED_STATUSES:
        small_is_free = field == 'price' and free_price_change_percent(ad)
        warning = get_text('my_moderation_price' if small_is_free else 'my_moderation')
    return Screen('\n\n'.join(filter(None, [note, question, warning])), [[mine('btn_ad_cancel', 'open', ad.pk)]],
                  home=False)


def save_value(user, state: State, text: str) -> Screen:
    pk, field = state.edit['pk'], state.edit['field']
    try:
        ad = edit_own_listing(user, pk, {field: plain_number(text) if field == 'price' else text})
    except APIException as exc:
        return _value_question(_own(user, pk), field, esc(error_text(exc)))
    state.edit = None
    return _card(ad, get_text('my_saved'))


def set_status(user, state: State, pk: int, status: str) -> Screen:
    state.edit = None
    return _change(user, pk, {'status': status})


def renew(user, state: State, pk: int) -> Screen:
    state.edit = None
    try:
        return _card(renew_own_listing(user, pk), get_text('my_renewed'))
    except APIException as exc:
        return _card(_own(user, pk), esc(error_text(exc)))


def ask_sold(user, state: State, pk: int) -> Screen:
    state.edit = None
    ad = _own(user, pk)
    options = [[button(option.title, MineButton(action='sold_yes', pk=pk, value=str(option.pk)))]
               for option in SoldWhereOption.objects.filter(is_active=True)]
    return Screen(get_text('my_sold_ask', title=listing_title(ad)), [
        *options, [mine('btn_ad_sold_skip', 'sold_yes', pk)], [mine('btn_ad_cancel', 'open', pk)],
    ], home=False)


def mark_sold(user, state: State, pk: int, where: str) -> Screen:
    state.edit = None
    return _change(user, pk, {'status': Status.SOLD, **({'sold_where': where} if where else {})})


def ask_delete(user, state: State, pk: int) -> Screen:
    state.edit = None
    return Screen(get_text('my_delete_ask', title=listing_title(_own(user, pk))), [
        [mine('btn_ad_delete_yes', 'delete_yes', pk), mine('btn_ad_cancel', 'open', pk)],
    ], home=False)


def delete(user, state: State, pk: int) -> Screen:
    state.edit = None
    delete_own_listing(user, pk)
    return Screen(get_text('my_deleted'), [[mine('btn_ad_list', 'list')]])
