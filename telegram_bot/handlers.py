import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, KeyboardButton, Message, ReplyKeyboardMarkup
from asgiref.sync import sync_to_async

from core.c2c import c2c_enabled
from core.modules import module_enabled
from telegram_bot import linking, menu
from telegram_bot.ad_dialog import Screen, section_open_for
from telegram_bot.linking import LinkButton
from telegram_bot.show import is_menu_button, menu_keyboard, show_screen
from telegram_bot.texts import aget_text

logger = logging.getLogger(__name__)
router = Router(name='autoforyou')


# ─── /start ──────────────────────────────────────────────────────────────────

@router.message(CommandStart(deep_link=True))
async def cmd_start_deeplink(message: Message, command: CommandObject) -> None:
    payload = command.args or ''
    if payload.startswith('link_') and message.chat.type == 'private':  # the question names an account
        await show_with_contact(message, await sync_to_async(linking.ask)(message.from_user.id, payload[5:]))
    else:
        screen = await sync_to_async(menu.other_link)()
        screen.home = message.chat.type == 'private'  # the menu answers there only
        await show_screen(message, screen)


@router.message(Command('start'), F.chat.type == 'private')  # the menu has personal counters
async def cmd_start(message: Message) -> None:
    await message.answer(
        await aget_text('welcome'), reply_markup=await sync_to_async(menu_keyboard)(), parse_mode='HTML')
    await cmd_menu(message)


@router.message(Command('menu'), F.chat.type == 'private')
@router.message(is_menu_button, F.chat.type == 'private')
async def cmd_menu(message: Message) -> None:
    await show_screen(message, await sync_to_async(menu.home)(message.from_user.id))


# ─── /help ───────────────────────────────────────────────────────────────────

@router.message(Command('help'))
async def cmd_help(message: Message) -> None:
    from saved_searches.kinds import available_kinds

    text = await aget_text('help')
    if message.chat.type == 'private':
        if await sync_to_async(available_kinds)():
            text += '\n' + await aget_text('help_searches')
        if await sync_to_async(section_open_for)(message.from_user.id):
            text += '\n' + await aget_text('help_ads')
        if await sync_to_async(c2c_enabled)():
            text += '\n' + await aget_text('help_find')
        if await sync_to_async(module_enabled)('services'):
            text += '\n' + await aget_text('help_master')
    await show_screen(message, Screen(text, home=message.chat.type == 'private'))


# ─── /unlink ─────────────────────────────────────────────────────────────────

@router.message(Command('unlink'))
async def cmd_unlink(message: Message) -> None:
    from telegram_bot.models import unlink_telegram
    from users.models import CustomUser

    @sync_to_async
    def _unlink(telegram_id: int) -> bool:
        user_id = CustomUser.objects.filter(telegram_id=telegram_id).values_list('pk', flat=True).first()
        return user_id is not None and unlink_telegram(user_id)

    unlinked = await _unlink(message.from_user.id)
    await message.answer(await aget_text('unlink_ok' if unlinked else 'unlink_not_linked'), parse_mode='HTML')


# ─── /latest ─────────────────────────────────────────────────────────────────

@router.message(Command('latest'))
async def cmd_latest(message: Message) -> None:
    await show_screen(message, await sync_to_async(menu.fresh_in_group if message.chat.type != 'private' else menu.fresh)(
        message.from_user.id if message.from_user else 0))


# ─── Linking the account ─────────────────────────────────────────────────────

@router.callback_query(LinkButton.filter(), F.message.chat.type == 'private')
async def on_link_answer(query: CallbackQuery, callback_data: LinkButton) -> None:
    if callback_data.action == 'yes':
        screen = await sync_to_async(linking.confirm)(query.from_user.id, callback_data.token)
    else:
        screen = Screen(await aget_text('link_cancelled'))
    await show_with_contact(query, screen)


# ─── Phone confirmation with a contact (4.10) ─────────────────────────────────

async def ask_contact(message: Message) -> None:
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=await aget_text('btn_share_contact'), request_contact=True)]],
        resize_keyboard=True, one_time_keyboard=True,
    )
    await message.answer(await aget_text('phone_ask'), reply_markup=kb, parse_mode='HTML')


async def show_with_contact(event: Message | CallbackQuery, screen: Screen | None) -> None:
    """The screen, and after it the button that shares the phone when the screen needs it."""
    await show_screen(event, screen)
    message = event.message if isinstance(event, CallbackQuery) else event
    if screen is not None and screen.ask_contact and isinstance(message, Message):
        await ask_contact(message)


@router.message(F.contact, F.chat.type == 'private')
async def on_contact(message: Message) -> None:
    from telegram_bot.phone_verify import TelegramContactVerifier

    contact = message.contact
    if message.from_user is None or contact is None:
        return
    result = await sync_to_async(TelegramContactVerifier().confirm)(
        telegram_id=message.from_user.id, contact_user_id=contact.user_id, phone_number=contact.phone_number,
    )
    key = {
        'ok': 'phone_ok', 'not_own': 'phone_not_own', 'not_linked': 'phone_not_linked', 'taken': 'phone_taken',
        'bad_country': 'phone_country',
    }.get(result, 'phone_bad')
    logger.info('phone verify via telegram: result=%s', result)  # without number and id
    await message.answer(await aget_text(key), reply_markup=await sync_to_async(menu_keyboard)(), parse_mode='HTML')
    if result == 'ok':
        await show_screen(message, await sync_to_async(menu.home)(message.from_user.id))
