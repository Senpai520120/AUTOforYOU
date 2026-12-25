"""`/prigon` (9.42): an import request left in the bot.

Steps: one message about the car, the two consents of the site form, the sender's own contact. The lead goes through
``LeadCreateSerializer`` and ``create_lead``, like a request from the site. Private chats only. The steps are plain
sync functions that return the messages to send; the handlers only translate updates.
"""
import logging
import re
from dataclasses import dataclass
from uuid import uuid4

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandStart
from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)
from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework import serializers

from leads.models import ContactMethod, LeadSource
from leads.serializers import LeadCreateSerializer
from leads.services import (
    PARTNER_CONSENT_TEMPLATE,
    AccountGone,
    PartnerChanged,
    PartnerNotConfigured,
    create_lead,
)
from site_settings.models import SiteSettings
from telegram_bot.ad_dialog import button, forget_edit, link_rows, linked_user
from telegram_bot.formatting import esc
from telegram_bot.phone_verify import normalize_e164
from telegram_bot.prigon_state import delete_request, drop_request, has_request, locked_request
from telegram_bot.show import is_menu_button, menu_keyboard, replaced
from telegram_bot.texts import aget_text, get_text
from users.models import ConsentMethod

logger = logging.getLogger(__name__)

STEP_TEXT, STEP_CONSENTS = 'text', 'consents'
CONSENTS = ('data', 'partner')
NAME_MAX = 100
OTHER_SECTIONS = ('ad:', 'my:', 'mn:', 'ms:', 'ss:', 'lk:')
FALLBACK_NAME = 'Клієнт Telegram'
_CONTROL = re.compile(r'[\x00-\x1f\x7f]')


class ConsentButton(CallbackData, prefix='pg'):
    """``on`` is the value the press asks for, so an old button cannot flip the mark back."""
    token: str
    name: str
    on: bool


@dataclass
class Reply:
    """One message of the bot; ``text`` is HTML."""
    text: str
    markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None


# ─── State ───────────────────────────────────────────────────────────────────

def _new_token() -> str:
    """Short: callback_data is limited to 64 bytes."""
    return uuid4().hex[:8]


def _new_request() -> dict:
    return {'step': STEP_TEXT, 'token': _new_token(), 'comment': '', 'partner': '', 'consents': []}


def _renew_consents(data: dict, partner: str) -> None:
    """The partner has changed: nothing ticked so far and none of the old buttons count."""
    data.update(step=STEP_CONSENTS, partner=partner, consents=[], token=_new_token())


def _count_key(telegram_id: int) -> str:
    return f'tg:prigon:count:{telegram_id}:{timezone.localdate()}'


def _partner() -> str:
    return SiteSettings.load().partner_name.strip()


def _over_limit(telegram_id: int) -> bool:
    return cache.get(_count_key(telegram_id), 0) >= settings.LEAD_TELEGRAM_DAILY_LIMIT


def _count_lead(telegram_id: int) -> None:
    key = _count_key(telegram_id)
    cache.add(key, 0, 24 * 3600)
    cache.incr(key)


# ─── Screens ─────────────────────────────────────────────────────────────────

def _final(key: str, **values) -> Reply:
    return Reply(get_text(key, **values), menu_keyboard())  # in place of the contact button


def _consent_screen(state: dict) -> Reply:
    partner_consent = PARTNER_CONSENT_TEMPLATE.format(partner=state['partner'])
    rows = []
    for name in CONSENTS:
        ticked = name in state['consents']
        rows.append([button(f'{"☑" if ticked else "☐"} {get_text(f"btn_prigon_{name}")}',
                            ConsentButton(token=state['token'], name=name, on=not ticked))])
    return Reply(f'{get_text("prigon_consents")}\n\n2. {esc(partner_consent)}',
                 InlineKeyboardMarkup(inline_keyboard=rows + link_rows('btn_prigon_privacy', '/privacy')))


def _ask_contact() -> Reply:
    return Reply(get_text('prigon_contact'), ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=get_text('btn_share_contact'), request_contact=True)]],
        resize_keyboard=True, one_time_keyboard=True,
    ))


# ─── Steps ───────────────────────────────────────────────────────────────────

def start(telegram_id: int) -> list[Reply]:
    with locked_request(telegram_id) as pending:
        pending.data = None
        if not _partner():
            return [_final('prigon_unavailable')]
        if _over_limit(telegram_id):
            return [_final('prigon_limit')]
        pending.data = _new_request()
    return [_final('prigon_ask')]


def take_text(telegram_id: int, text: str) -> list[Reply]:
    with locked_request(telegram_id) as pending:
        data = pending.data
        if data is None:
            return []
        if data['step'] == STEP_CONSENTS:
            return [Reply(get_text('prigon_use_buttons')), _consent_screen(data)]
        form = LeadCreateSerializer()
        try:
            comment = form.validate_comment(form.fields['comment'].run_validation(text))
        except serializers.ValidationError:
            comment = ''
        if not comment:
            return [Reply(get_text('prigon_bad_text'))]
        partner = _partner()
        if not partner:
            pending.data = None
            return [_final('prigon_unavailable')]
        data.update(step=STEP_CONSENTS, comment=comment, partner=partner)
        return [_consent_screen(data)]


def set_consent(telegram_id: int, token: str, name: str, on: bool) -> list[Reply]:
    """The first reply replaces the consent message, the others are sent after it. Empty: the button is stale."""
    with locked_request(telegram_id) as pending:
        data = pending.data
        if data is None or data['step'] != STEP_CONSENTS or data['token'] != token or name not in CONSENTS:
            return []
        partner = _partner()
        if not partner:
            pending.data = None
            return [_final('prigon_unavailable')]
        before = set(data['consents'])
        if partner != data['partner']:
            _renew_consents(data, partner)
        else:
            data['consents'] = sorted(before | {name} if on else before - {name})
        replies = [_consent_screen(data)]
        after = set(data['consents'])
        if after != before:
            if after == set(CONSENTS):
                replies.append(_ask_contact())
            elif before == set(CONSENTS):
                replies.append(_final('prigon_need_consents'))
        return replies


def take_contact(telegram_id: int, contact_user_id: int | None, phone: str, full_name: str) -> list[Reply]:
    with locked_request(telegram_id) as pending:
        data = pending.data
        if data is None:
            return []
        if data['step'] == STEP_TEXT:
            return [Reply(get_text('prigon_ask'))]
        complete = set(data['consents']) == set(CONSENTS)
        if contact_user_id != telegram_id:
            return [Reply(get_text('phone_not_own')), _ask_contact() if complete else _consent_screen(data)]
        if not complete:
            return [_final('prigon_need_consents'), _consent_screen(data)]
        pending.data = None
        if _over_limit(telegram_id):
            return [_final('prigon_limit')]
        # Gone from the cache before the lead is written: a second delivery finds nothing even if the lock expires.
        delete_request(telegram_id)
        try:
            return [_create(telegram_id, data, phone, full_name)]
        except PartnerChanged:
            # What was agreed to is not what would be stored.
            _renew_consents(data, _partner())
            pending.data = data
            return [_final('prigon_partner_changed'), _consent_screen(data)]


def _create(telegram_id: int, data: dict, phone: str, full_name: str) -> Reply:
    form = LeadCreateSerializer(context={'telegram_bot': True}, data={
        'name': _CONTROL.sub('', full_name).strip()[:NAME_MAX] or FALLBACK_NAME,
        'phone': normalize_e164(phone),  # Telegram gives the full number with or without the plus
        'comment': data['comment'],
        'contact_method': ContactMethod.TELEGRAM,
        'source': LeadSource.TELEGRAM,
        'consent': 'data' in data['consents'],
        'partner_consent': 'partner' in data['consents'],
    })
    if not form.is_valid():
        logger.warning('lead.telegram result=invalid fields=%s', ','.join(sorted(form.errors)))
        return _final('prigon_bad_phone' if 'phone' in form.errors else 'prigon_failed')
    try:
        lead = create_lead(user=linked_user(telegram_id), data=dict(form.validated_data),
                           consent_method=ConsentMethod.TELEGRAM, expected_partner=data['partner'])
    except PartnerNotConfigured:
        return _final('prigon_unavailable')
    except AccountGone:
        return _final('prigon_failed')
    _count_lead(telegram_id)
    logger.info('lead.telegram result=created public_id=%s', lead.public_id)
    return _final('prigon_done', public_id=lead.public_id)


# ─── Handlers ────────────────────────────────────────────────────────────────

router = Router(name='prigon')
router.message.filter(F.chat.type == ChatType.PRIVATE, F.from_user)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)


@router.message.outer_middleware()
async def drop_on_command(handler, message: Message, data: dict):
    """Any command and the menu button abandon the request and an open question about an ad, whichever router answers it."""
    leaves = (message.text or '').startswith('/') or await is_menu_button(message)
    if leaves and message.chat.type == ChatType.PRIVATE and message.from_user:
        await sync_to_async(drop_request)(message.from_user.id)
        await sync_to_async(forget_edit)(message.from_user.id)
    return await handler(message, data)


@router.callback_query.outer_middleware()
async def drop_on_other_button(handler, query: CallbackQuery, data: dict):
    """Leaving for another section abandons the request: the ad form and the phone check ask for a contact too, and
    that contact would make a lead."""
    if (query.data or '').startswith(OTHER_SECTIONS):
        await sync_to_async(drop_request)(query.from_user.id)
    if not (query.data or '').startswith(('ad:', 'my:')):
        await sync_to_async(forget_edit)(query.from_user.id)
    return await handler(query, data)


async def _pending(message: Message) -> bool:
    return await sync_to_async(has_request)(message.from_user.id)


async def _send(message: Message, replies: list[Reply]) -> None:
    for reply in replies:
        await message.answer(reply.text, reply_markup=reply.markup, parse_mode='HTML')


@router.message(Command('prigon'))
@router.message(CommandStart(deep_link=True, magic=F.args == 'prigon'))
async def cmd_prigon(message: Message) -> None:
    await _send(message, await sync_to_async(start)(message.from_user.id))


@router.callback_query(ConsentButton.filter())
async def on_consent(query: CallbackQuery, callback_data: ConsentButton) -> None:
    replies = await sync_to_async(set_consent)(
        query.from_user.id, callback_data.token, callback_data.name, callback_data.on)
    if not replies:
        await query.answer(await aget_text('prigon_expired'), show_alert=True)
        return
    await query.answer()
    first, *rest = replies
    markup = first.markup if isinstance(first.markup, InlineKeyboardMarkup) else None
    content = {'text': first.text, 'parse_mode': 'HTML', 'reply_markup': markup}
    if markup is None or not await replaced(query.message, content):
        await query.bot.send_message(query.message.chat.id, first.text, parse_mode='HTML', reply_markup=first.markup)
    for reply in rest:
        await query.bot.send_message(query.message.chat.id, reply.text, parse_mode='HTML', reply_markup=reply.markup)


@router.message(F.contact, _pending)
async def on_request_contact(message: Message) -> None:
    contact = message.contact
    await _send(message, await sync_to_async(take_contact)(
        message.from_user.id, contact.user_id, contact.phone_number, message.from_user.full_name))


@router.message(F.text, ~F.text.startswith('/'), _pending)
async def on_request_text(message: Message) -> None:
    await _send(message, await sync_to_async(take_text)(message.from_user.id, message.text))
