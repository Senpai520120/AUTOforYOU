"""Partner ads in the bot: who may use the section, the state of the dialogue, and what is shown.

The state lives in the Django cache, not in aiogram's in-memory FSM: with a webhook the next message is handled by
another process. It expires by itself, so nothing about an unfinished ad has to be cleaned up.
"""
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from uuid import uuid4

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton
from django.core.cache import cache
from django.http import Http404
from rest_framework.exceptions import APIException

from core.c2c import c2c_enabled, c2c_public_posting_enabled
from core.links import site_url
from local_listings.models import LocalListing
from local_listings.permissions import PHONE_NOT_VERIFIED, posting_allowed
from telegram_bot.formatting import esc
from telegram_bot.phone_verify import LINKABLE_ACCOUNT
from telegram_bot.texts import get_text

logger = logging.getLogger(__name__)

DRAFT_DAYS = 7
EDIT_SECONDS = 3600       # after that a message is no longer taken for a new price
LOCK_SECONDS = 30
LOCK_WAIT_SECONDS = 10
BUTTON_TEXT_MAX = 60



class FormButton(CallbackData, prefix='ad'):
    action: str
    field: str = ''
    value: str = ''


class MineButton(CallbackData, prefix='my'):
    action: str
    pk: int = 0
    value: str = ''


class MenuButton(CallbackData, prefix='mn'):
    action: str


@dataclass
class Screen:
    """One answer of the bot. ``text`` is HTML, ready to send; an alert is shown over the chat as plain text."""
    text: str
    rows: list[list[InlineKeyboardButton]] = field(default_factory=list)
    alert: bool = False
    home: bool = True  # False inside a question: there «Cancel» is the way out
    ask_contact: bool = False
    # runs when the state is saved and unlocked; a screen it returns is shown instead of this one
    after: Callable[[], 'Screen | None'] | None = None


class Stop(Exception):
    """Ends a step with this screen."""

    def __init__(self, screen: Screen):
        super().__init__()
        self.screen = screen


# ─── Access ──────────────────────────────────────────────────────────────────

def linked_user(telegram_id: int):
    """The account of this chat; None for an unlinked, banned or closing one."""
    from users.models import CustomUser
    from users.services import lift_expired_ban_of

    lift_expired_ban_of(telegram_id=telegram_id)
    return CustomUser.objects.filter(telegram_id=telegram_id, **LINKABLE_ACCOUNT).first()


def section_open_for(telegram_id: int) -> bool:
    return c2c_public_posting_enabled() or (c2c_enabled() and posting_allowed(linked_user(telegram_id)))


# ─── State ───────────────────────────────────────────────────────────────────

@dataclass
class State:
    user_id: int | None = None
    draft: dict | None = None  # see ad_editor.new_draft
    edit: dict | None = None   # {'pk', 'field', 'until'}: the next message is a new value of an own ad
    queue: list[dict] = field(default_factory=list)  # drafts of the next cars, in the order they were sent

    def clear(self) -> None:
        self.user_id = self.draft = self.edit = None
        self.queue = []


def _key(telegram_id: int) -> str:
    return f'tg:ads:{telegram_id}'


def _load(telegram_id: int) -> State:
    state = State(**(cache.get(_key(telegram_id)) or {}))
    if state.edit and state.edit['until'] < time.time():
        state.edit = None
    return state


def has_dialog(telegram_id: int) -> bool:
    state = _load(telegram_id)
    return state.draft is not None or state.edit is not None


@contextmanager
def locked_state(telegram_id: int) -> Iterator[State]:
    """The state for reading and writing. An album comes as parallel updates: without the lock photos are lost."""
    lock, deadline = f'{_key(telegram_id)}:lock', time.monotonic() + LOCK_WAIT_SECONDS
    while not cache.add(lock, 1, LOCK_SECONDS):
        if time.monotonic() > deadline:
            raise TimeoutError('ad dialog is locked')
        time.sleep(0.05)
    try:
        state = _load(telegram_id)
        yield state
        if state.draft is None and state.queue:  # the current ad is sent or dropped: the next car takes its place
            state.draft = state.queue.pop(0)
        if state.draft is None and state.edit is None:
            cache.delete(_key(telegram_id))
        else:
            cache.set(_key(telegram_id), vars(state), DRAFT_DAYS * 86400)
    finally:
        cache.delete(lock)


def forget_edit(telegram_id: int) -> None:
    """The chat went to another section: a number typed there must not become the price of an ad. The draft stays.
    Never raises: it runs in front of the other handlers."""
    try:
        if _load(telegram_id).edit is not None:
            with locked_state(telegram_id) as state:
                state.edit = None
    except Exception as exc:  # noqa: BLE001
        logger.error('ad edit was not dropped: %s', type(exc).__name__)


def forget_dialog(telegram_id: int) -> None:
    """The account left this chat: its draft holds a VIN, a price and photo ids. Under the lock, or a step that is
    running would write the draft back. Never raises: the account change is committed already."""
    try:
        with locked_state(telegram_id) as state:
            state.clear()
    except Exception as exc:  # noqa: BLE001
        logger.error('ad dialog was not deleted: %s', type(exc).__name__)


def claim_key(token: str) -> str:
    """Mark of one submission: 0 while the ad is being created, then its id."""
    return f'tg:ads:sent:{token}'


def created_listing(token: str) -> LocalListing | None:
    """The ad this submission has already created, though the draft was not closed after it."""
    listing_id = cache.get(claim_key(token))
    return LocalListing.objects.filter(pk=listing_id).first() if listing_id else None


# ─── One step ────────────────────────────────────────────────────────────────

def run_step(telegram_id: int, action: Callable[..., Screen | None], *args) -> Screen | None:
    """``action(user, state, *args)`` with the account read anew: a ban or an unlink stops an open dialogue."""
    if not c2c_enabled():
        return Screen(get_text('ad_closed'), alert=True)
    with locked_state(telegram_id) as state:
        user = linked_user(telegram_id)  # under the lock: after forget_dialog() no step may still hold the old account
        if user is None:
            state.clear()
            return Screen(get_text('ad_need_link'), link_rows('btn_ad_cabinet', '/me/telegram'))
        if not posting_allowed(user):
            return Screen(get_text('ad_closed'), alert=True)
        if state.user_id != user.pk:  # the chat has been linked to another account
            state.clear()
            state.user_id = user.pk
        screen = _act(user, state, action, args)
    if screen is not None and screen.after is not None:
        return screen.after() or screen
    return screen


def _act(user, state, action, args) -> Screen | None:
    try:
        return action(user, state, *args)
    except Stop as stop:
        return stop.screen
    except Http404:
        return Screen(get_text('my_not_found'), [[mine('btn_ad_list', 'list')]])
    except APIException as exc:
        needs_phone = isinstance(exc.detail, dict) and exc.detail.get('code') == PHONE_NOT_VERIFIED['code']
        return Screen(esc(error_text(exc)), ask_contact=needs_phone)


def error_text(exc: APIException) -> str:
    """Texts of a DRF refusal in one line, without field names and codes."""
    def texts(detail):
        if isinstance(detail, dict):
            nested = [detail['detail']] if 'detail' in detail else detail.values()
        elif isinstance(detail, list):
            nested = detail
        else:
            return [str(detail)]
        return [text for item in nested for text in texts(item)]

    return ' '.join(dict.fromkeys(texts(exc.detail)))


# ─── Buttons ─────────────────────────────────────────────────────────────────

def _short(text: str) -> str:
    return text if len(text) <= BUTTON_TEXT_MAX else text[:BUTTON_TEXT_MAX - 1] + '…'


def button(text: str, data: CallbackData) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=_short(text), callback_data=data.pack())


def form(key: str, action: str, field: str = '', value: str = '') -> InlineKeyboardButton:
    return button(get_text(key), FormButton(action=action, field=field, value=value))


def mine(key: str, action: str, pk: int = 0, value: str = '') -> InlineKeyboardButton:
    return button(get_text(key), MineButton(action=action, pk=pk, value=value))


def link_rows(key: str, path: str, title: str = '') -> list[list[InlineKeyboardButton]]:
    """A row with a link to the site, ``title`` after its text.

    Nothing on a dev address: Telegram refuses the whole message with it.
    """
    site = site_url()
    if not site.startswith('https://'):
        return []
    text = f'{get_text(key)}: {title}' if title else get_text(key)
    return [[InlineKeyboardButton(text=_short(text), url=site + path)]]


def in_pairs(buttons: list[InlineKeyboardButton]) -> list[list[InlineKeyboardButton]]:
    return [buttons[i:i + 2] for i in range(0, len(buttons), 2)]


def new_token() -> str:
    return uuid4().hex
