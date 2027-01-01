"""Linking a Telegram chat to an account by the one-time token from the cabinet.

The link with the token can be sent to somebody else, whose Telegram would then belong to the sender's account. So
/start only checks the token and asks; the chat is linked by a button under a question that names the account.
"""
from aiogram.filters.callback_data import CallbackData
from django.db import IntegrityError, transaction

from audit.models import AuditAction
from audit.services import log_action
from telegram_bot.ad_dialog import Screen, button
from telegram_bot.models import TelegramLinkToken
from telegram_bot.phone_verify import LINKABLE_ACCOUNT
from telegram_bot.texts import get_text
from users.display import public_display_name
from users.emails import mask_email, send_telegram_linked_notice
from users.models import CustomUser

OK, ALREADY, TAKEN, EXPIRED, INVALID = 'ok', 'already', 'taken', 'expired', 'invalid'


class LinkButton(CallbackData, prefix='lk'):
    action: str
    token: str = ''


def ask(telegram_id: int, raw_token: str) -> Screen:
    """Changes nothing: the question, or at once the reason why there is nothing to ask."""
    token_hash = TelegramLinkToken.hash_token(raw_token)
    user = _accounts(token_hash).first()
    state = _state(user, TelegramLinkToken.objects.filter(token_hash=token_hash).first(), telegram_id)
    if state != OK:
        return _answer(state)
    # Without an address the number and the name still let a stranger's link be recognised. The fixed words come first:
    # a name like «v***@gmail.com» must not pass for a masked address.
    account = (mask_email(user.email) if user.email
               else f'без email, №{user.pk}, ім\'я «{public_display_name(user)}»')
    return Screen(get_text('link_ask', email=account), [[
        button(get_text('btn_link_yes'), LinkButton(action='yes', token=raw_token)),
        button(get_text('btn_no'), LinkButton(action='no')),
    ]], home=False)


def confirm(telegram_id: int, raw_token: str) -> Screen:
    return _answer(_link(telegram_id, raw_token))


def _answer(state: str) -> Screen:
    linked = state in (OK, ALREADY)
    return Screen(get_text(f'link_{state}'), home=not linked, ask_contact=linked)


def _accounts(token_hash: str):
    return CustomUser.objects.filter(
        pk__in=TelegramLinkToken.objects.filter(token_hash=token_hash).values('user_id'), **LINKABLE_ACCOUNT)


def _state(user, token, telegram_id: int) -> str:
    if user is None or token is None:
        return INVALID
    if user.telegram_id == telegram_id:  # before the token: the second tap of the button finds it used
        return ALREADY
    if not token.is_valid():
        return EXPIRED
    if CustomUser.objects.filter(telegram_id=telegram_id).exclude(pk=user.pk).exists():
        return TAKEN
    return OK


def _link(telegram_id: int, raw_token: str) -> str:
    token_hash = TelegramLinkToken.hash_token(raw_token)
    # The check and the redemption are atomic: of two parallel presses with one token the second sees used=True.
    with transaction.atomic():
        # Lock order is user -> token, the same as in account deletion and unlinking (no deadlock).
        # A ban or a deletion request cannot slip in between this check and the save.
        user = _accounts(token_hash).select_for_update().first()
        token = TelegramLinkToken.objects.select_for_update().filter(token_hash=token_hash).first()
        state = _state(user, token, telegram_id)
        if state != OK:
            return state
        # A conditional update covers a database without row locks (SQLite).
        if not TelegramLinkToken.objects.filter(pk=token.pk, used=False).update(used=True):
            return EXPIRED
        replaced = user.telegram_id is not None
        update_fields = ['telegram_id']
        if replaced:  # 10.23: the phone was confirmed in the previous chat
            user.verified_phone = None
            user.phone_verified_at = None
            update_fields += ['verified_phone', 'phone_verified_at']
        user.telegram_id = telegram_id
        try:
            with transaction.atomic():  # a savepoint: IntegrityError does not break the outer transaction
                user.save(update_fields=update_fields)
        except IntegrityError:
            transaction.set_rollback(True)  # the redemption too: the token stays unused
            return TAKEN
        log_action(user, AuditAction.USER_TELEGRAM_LINK, user, after={'replaced': replaced})
        transaction.on_commit(lambda: send_telegram_linked_notice(user, replaced=replaced))
    return OK
