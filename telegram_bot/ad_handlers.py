"""Handlers of partner ads: /sell, /myads, their buttons, and free text or photos while a dialogue is open.

They only translate an update into a step (``ad_editor``, ``my_ads``) and show its screen. The account, the section
flag and the owner of the ad are checked inside the step, on every update. Private chats only.
"""
from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from asgiref.sync import sync_to_async

from core.c2c import c2c_enabled
from local_listings.models import LocalListing
from telegram_bot import ad_editor, my_ads
from telegram_bot.ad_dialog import FormButton, MineButton, Screen, has_dialog, run_step
from telegram_bot.handlers import ask_contact
from telegram_bot.texts import aget_text


async def _section_open(message: Message) -> bool:
    return await sync_to_async(c2c_enabled)()  # may read the database (core/switches.py)


router = Router(name='partner_ads')
router.message.filter(F.chat.type == ChatType.PRIVATE, F.from_user, _section_open)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

Status = LocalListing.Status

FORM_STEPS = {
    'new': lambda data: (ad_editor.start,),
    'restart': lambda data: (ad_editor.restart,),
    'resume': lambda data: (ad_editor.resume,),
    'cancel': lambda data: (ad_editor.ask_cancel,),
    'drop': lambda data: (ad_editor.drop,),
    'set': lambda data: (ad_editor.choose, data.field, data.value),
    'skip': lambda data: (ad_editor.skip, data.field),
    'back': lambda data: (ad_editor.go_back, data.field),
    'next': lambda data: (ad_editor.go_next,),
    'change': lambda data: (ad_editor.change, data.field),
    'photos': lambda data: (ad_editor.photos, data.value),
    'agree': lambda data: (ad_editor.agree, data.field),
    'send': lambda data: (ad_editor.send,),
}
MINE_STEPS = {
    'list': lambda data: (my_ads.show_list, data.value),
    'open': lambda data: (my_ads.show_card, data.pk),
    'price': lambda data: (my_ads.ask_value, data.pk, 'price'),
    'description': lambda data: (my_ads.ask_value, data.pk, 'description'),
    'hide': lambda data: (my_ads.set_status, data.pk, Status.HIDDEN),
    'show': lambda data: (my_ads.set_status, data.pk, Status.ACTIVE),
    'sold': lambda data: (my_ads.ask_sold, data.pk),
    'sold_yes': lambda data: (my_ads.mark_sold, data.pk, data.value),
    'delete': lambda data: (my_ads.ask_delete, data.pk),
    'delete_yes': lambda data: (my_ads.delete, data.pk),
}


async def _show(event: Message | CallbackQuery, step: tuple) -> None:
    screen: Screen | None = await sync_to_async(run_step)(event.from_user.id, *step)
    is_button = isinstance(event, CallbackQuery)
    if is_button:
        alert = screen is not None and screen.alert
        await event.answer(screen.text if alert else None, show_alert=alert)
        if alert:
            return
    if screen is None:
        return
    rows = [row for row in screen.rows if row]
    content = {'text': screen.text, 'parse_mode': 'HTML',
               'reply_markup': InlineKeyboardMarkup(inline_keyboard=rows) if rows else None}
    message = event.message if is_button else event
    if not is_button:
        await message.answer(**content)
    elif not await replaced(message, content):
        await event.bot.send_message(message.chat.id, **content)
    if screen.ask_contact and isinstance(message, Message):
        await ask_contact(message)


async def replaced(message, content: dict) -> bool:
    """The form stays in one message while it is answered with buttons; an old one cannot be edited."""
    if not isinstance(message, Message):
        return False
    try:
        await message.edit_text(**content)
    except TelegramBadRequest as exc:
        return 'message is not modified' in exc.message
    return True


@router.message(Command('sell'))
async def cmd_sell(message: Message) -> None:
    await _show(message, (ad_editor.start,))


@router.message(Command('myads'))
async def cmd_my_ads(message: Message) -> None:
    await _show(message, (my_ads.show_list,))


@router.callback_query(FormButton.filter(F.action.in_(FORM_STEPS)))
async def on_form_button(query: CallbackQuery, callback_data: FormButton) -> None:
    await _show(query, FORM_STEPS[callback_data.action](callback_data))


@router.callback_query(MineButton.filter(F.action.in_(MINE_STEPS)))
async def on_my_ads_button(query: CallbackQuery, callback_data: MineButton) -> None:
    await _show(query, MINE_STEPS[callback_data.action](callback_data))


@router.callback_query(F.data.startswith('ad:') | F.data.startswith('my:'))
async def on_unknown_button(query: CallbackQuery) -> None:
    await query.answer(await aget_text('my_not_found'), show_alert=True)


async def _dialog_open(message: Message) -> bool:
    return await sync_to_async(has_dialog)(message.from_user.id)


def _take_text(user, state, text: str) -> Screen:
    return (my_ads.save_value if state.edit else ad_editor.answer_text)(user, state, text)


@router.message(F.text, ~F.text.startswith('/'), _dialog_open)
async def on_text(message: Message) -> None:
    await _show(message, (_take_text, message.text))


@router.message(F.photo | F.document, _dialog_open)
async def on_photo(message: Message) -> None:
    # Telegram always sends a photo as JPEG; the largest size is the last one.
    file, mime = (message.photo[-1], 'image/jpeg') if message.photo else (message.document, message.document.mime_type)
    await _show(message, (ad_editor.add_photo, file.file_id, file.file_size or 0, mime or '',
                          message.media_group_id or ''))
