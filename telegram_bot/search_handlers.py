"""/searches (11.10): pause, resume and delete the saved searches of the linked account. Private chats only.

The id in a button is untrusted: every step reads the search among the ones of the account of this chat.
"""
from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from asgiref.sync import sync_to_async

from saved_searches.kinds import available_kinds
from saved_searches.models import SavedSearch
from saved_searches.serializers import SavedSearchSerializer
from telegram_bot.ad_dialog import Screen, button, link_rows, linked_user
from telegram_bot.ad_handlers import replaced
from telegram_bot.texts import aget_text, get_text

router = Router(name='saved_searches')
router.message.filter(F.chat.type == ChatType.PRIVATE, F.from_user)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)


class SearchButton(CallbackData, prefix='ss'):
    action: str
    pk: int = 0


def _button(key: str, action: str, pk: int = 0):
    return button(get_text(key), SearchButton(action=action, pk=pk))


def _list(searches, note: str = '') -> Screen:
    rows = [[button(f'{"🔔" if s.notify else "⏸"} {s.name}', SearchButton(action='open', pk=s.pk))] for s in searches]
    text = get_text('ss_list' if rows else 'ss_empty')
    return Screen('\n\n'.join(filter(None, [note, text])), rows)


def _card(search: SavedSearch) -> Screen:
    toggle = ('btn_ss_pause', 'pause') if search.notify else ('btn_ss_resume', 'resume')
    return Screen(get_text('ss_card' if search.notify else 'ss_card_paused', name=search.name), [
        [_button(*toggle, search.pk), _button('btn_ss_delete', 'delete', search.pk)],
        [_button('btn_ss_list', 'list')],
    ])


def _switch(search: SavedSearch, notify: bool) -> Screen:
    # The serializer of the API: resuming starts from now, the same as in the cabinet.
    serializer = SavedSearchSerializer(search, data={'notify': notify}, partial=True)
    serializer.is_valid(raise_exception=True)
    return _card(serializer.save())


def run_step(telegram_id: int, action: str, pk: int = 0) -> Screen:
    kinds = available_kinds()
    if not kinds:
        return Screen(get_text('ss_closed'), alert=True)
    user = linked_user(telegram_id)
    if user is None:
        return Screen(get_text('ss_need_link'), link_rows('btn_ad_cabinet', '/me/telegram'))
    searches = SavedSearch.objects.filter(user=user, kind__in=kinds)
    if action == 'list':
        return _list(searches)
    search = searches.filter(pk=pk).first()
    if search is None:
        return _list(searches, get_text('ss_not_found'))
    if action == 'delete':
        return Screen(get_text('ss_delete_ask', name=search.name), [
            [_button('btn_ss_delete_yes', 'delete_yes', pk), _button('btn_ad_cancel', 'open', pk)],
        ])
    if action == 'delete_yes':
        search.delete()
        return _list(searches.all(), get_text('ss_deleted'))
    if action in ('pause', 'resume'):
        return _switch(search, action == 'resume')
    return _card(search)


async def _show(event: Message | CallbackQuery, action: str, pk: int = 0) -> None:
    screen = await sync_to_async(run_step)(event.from_user.id, action, pk)
    content = {'text': screen.text, 'parse_mode': 'HTML', 'reply_markup': (
        InlineKeyboardMarkup(inline_keyboard=screen.rows) if screen.rows else None)}
    if isinstance(event, Message):
        await event.answer(**content)
        return
    await event.answer(screen.text if screen.alert else None, show_alert=screen.alert)
    if not screen.alert and not await replaced(event.message, content):
        await event.bot.send_message(event.message.chat.id, **content)


@router.message(Command('searches'))
async def cmd_searches(message: Message) -> None:
    await _show(message, 'list')


@router.callback_query(SearchButton.filter(F.action.in_({'list', 'open', 'pause', 'resume', 'delete', 'delete_yes'})))
async def on_search_button(query: CallbackQuery, callback_data: SearchButton) -> None:
    await _show(query, callback_data.action, callback_data.pk)


@router.callback_query(F.data.startswith('ss:'))
async def on_unknown_button(query: CallbackQuery) -> None:
    await query.answer(await aget_text('ss_not_found'), show_alert=True)
