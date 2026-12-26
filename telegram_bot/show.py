"""How a ``Screen`` reaches the chat. The bot navigates inside one message: a pressed button edits it."""
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

from telegram_bot.ad_dialog import MenuButton, Screen
from telegram_bot.text_registry import REGISTRY
from telegram_bot.texts import aget_text, get_text


def menu_keyboard() -> ReplyKeyboardMarkup:
    """The button that stays under the input: the way back without typing a command."""
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=get_text('btn_menu'))]], resize_keyboard=True, is_persistent=True)


async def is_menu_button(message: Message) -> bool:
    """A keyboard sent before the text was edited in the admin keeps the old one."""
    return bool(message.text) and message.text in (await aget_text('btn_menu'), REGISTRY['btn_menu'].default)


async def replaced(message, content: dict) -> bool:
    """The form stays in one message while it is answered with buttons; an old one cannot be edited."""
    if not isinstance(message, Message):
        return False
    try:
        await message.edit_text(**content)
    except TelegramBadRequest as exc:
        return 'message is not modified' in exc.message
    return True


async def show_screen(event: Message | CallbackQuery, screen: Screen | None, anew: bool = False) -> None:
    """``anew``: below the messages just sent instead of in place of the pressed one."""
    is_button = isinstance(event, CallbackQuery)
    if is_button:
        alert = screen is not None and screen.alert
        try:
            await event.answer(screen.text if alert else None, show_alert=alert)
        except TelegramBadRequest:  # pressed too long ago (a queue after a restart): the step itself is done
            if alert:  # never the text of the alert: it may hold a phone that must not stay in the chat
                await event.bot.send_message(event.message.chat.id, await aget_text('menu_stale'))
        if alert:
            return
    if screen is None:
        return
    rows = [row for row in screen.rows if row]
    if screen.home:  # no dead ends: outside a question there is always a way to the menu
        rows.append([InlineKeyboardButton(
            text=await aget_text('btn_menu'), callback_data=MenuButton(action='home').pack())])
    content = {'text': screen.text, 'parse_mode': 'HTML',
               'reply_markup': InlineKeyboardMarkup(inline_keyboard=rows) if rows else None}
    if not is_button:
        await event.answer(**content)
    elif anew or not await replaced(event.message, content):
        await event.bot.send_message(event.message.chat.id, **content)
