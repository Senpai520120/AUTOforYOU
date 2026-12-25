"""Handlers of the menu, the car search and the master's menu, and the answer to whatever nobody else has taken."""
from aiogram import F, Router
from aiogram.enums import ChatType, ContentType
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from asgiref.sync import sync_to_async
from django.core.cache import cache

from services.models import RequestStatus
from telegram_bot import car_search, master_menu, menu, prigon
from telegram_bot.ad_dialog import MenuButton, Screen, linked_user
from telegram_bot.handlers import ask_contact
from telegram_bot.prigon_state import OFFER, SEARCH, has_request
from telegram_bot.show import show_screen
from telegram_bot.texts import aget_text

ALBUM_SECONDS = 60
MENU_STEPS = {
    'home': menu.home, 'common': menu.common, 'find': car_search.start, 'fresh': menu.fresh,
    'requests': menu.requests, 'account': menu.account, 'unlink': menu.ask_unlink, 'unlink_yes': menu.unlink,
    'contacts': menu.contacts,
}
MASTER_STEPS = {
    'home': lambda data: (lambda telegram_id, profile: master_menu.home(profile),),
    'list': lambda data: (master_menu.show_list, data.pk),
    'open': lambda data: (master_menu.show_card, data.pk),
    'phone': lambda data: (master_menu.show_phone, data.pk),
    'accept': lambda data: (master_menu.set_status, data.pk, RequestStatus.ACCEPTED),
    'done': lambda data: (master_menu.set_status, data.pk, RequestStatus.DONE),
    'decline': lambda data: (master_menu.ask_decline, data.pk),
    'decline_yes': lambda data: (master_menu.set_status, data.pk, RequestStatus.DECLINED),
    'feed': lambda data: (master_menu.show_feed, data.pk),
    'offer': lambda data: (master_menu.start_offer, data.pk),
}

router = Router(name='menu')
router.message.filter(F.chat.type == ChatType.PRIVATE, F.from_user)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)


# ─── Menu ────────────────────────────────────────────────────────────────────

@router.message(Command('find'))
async def cmd_find(message: Message) -> None:
    await show_screen(message, await sync_to_async(car_search.start)(message.from_user.id))


@router.message(Command('master'))
async def cmd_master(message: Message) -> None:
    await show_screen(message, await sync_to_async(master_menu.run_step)(
        message.from_user.id, *MASTER_STEPS['home'](None)))


@router.callback_query(MenuButton.filter(F.action.in_(MENU_STEPS)))
async def on_menu(query: CallbackQuery, callback_data: MenuButton) -> None:
    await show_screen(query, await sync_to_async(MENU_STEPS[callback_data.action])(query.from_user.id))


@router.callback_query(MenuButton.filter(F.action == 'prigon'))
async def on_prigon(query: CallbackQuery) -> None:
    await query.answer()
    for reply in await sync_to_async(prigon.start)(query.from_user.id):
        await query.bot.send_message(query.message.chat.id, reply.text, parse_mode='HTML', reply_markup=reply.markup)


@router.callback_query(MenuButton.filter(F.action == 'phone'))
async def on_phone(query: CallbackQuery) -> None:
    if await sync_to_async(linked_user)(query.from_user.id) is None or not isinstance(query.message, Message):
        await show_screen(query, await sync_to_async(menu.account)(query.from_user.id))
        return
    await query.answer()
    await ask_contact(query.message)


# ─── Car search ──────────────────────────────────────────────────────────────

@router.callback_query(car_search.SearchButton.filter())
async def on_search(query: CallbackQuery, callback_data: car_search.SearchButton) -> None:
    if callback_data.action == 'save':
        screen = await sync_to_async(car_search.save)(query.from_user.id)
    else:
        screen = await sync_to_async(car_search.turn)(query.from_user.id, callback_data.page)
    await show_screen(query, screen)


async def _searching(message: Message) -> bool:
    return await sync_to_async(has_request)(message.from_user.id, SEARCH)


@router.message(F.text, ~F.text.startswith('/'), _searching)
async def on_query(message: Message) -> None:
    await show_screen(message, await sync_to_async(car_search.find)(message.from_user.id, message.text))


# ─── Master ──────────────────────────────────────────────────────────────────

@router.callback_query(master_menu.MasterButton.filter(F.action.in_(MASTER_STEPS)))
async def on_master(query: CallbackQuery, callback_data: master_menu.MasterButton) -> None:
    await show_screen(query, await sync_to_async(master_menu.run_step)(
        query.from_user.id, *MASTER_STEPS[callback_data.action](callback_data)))


@router.callback_query(master_menu.OfferButton.filter())
async def on_offer_button(query: CallbackQuery, callback_data: master_menu.OfferButton) -> None:
    await show_screen(query, await sync_to_async(master_menu.run_step)(
        query.from_user.id, master_menu.press_offer, callback_data.action, callback_data.pk))


async def _offering(message: Message) -> bool:
    return await sync_to_async(has_request)(message.from_user.id, OFFER)


@router.message(F.text, ~F.text.startswith('/'), _offering)
async def on_offer_text(message: Message) -> None:
    await show_screen(message, await sync_to_async(master_menu.run_step)(
        message.from_user.id, master_menu.take_text, message.text))


# ─── The last router: no message and no button is left without an answer ─────

fallback_router = Router(name='fallback')
fallback_router.message.filter(F.chat.type == ChatType.PRIVATE, F.from_user)
fallback_router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
# What a person sends. Service messages (a pinned one, a changed timer) stay unanswered.
FROM_A_PERSON = {
    ContentType.TEXT, ContentType.PHOTO, ContentType.VIDEO, ContentType.DOCUMENT, ContentType.AUDIO, ContentType.VOICE,
    ContentType.VIDEO_NOTE, ContentType.STICKER, ContentType.ANIMATION, ContentType.LOCATION, ContentType.VENUE,
    ContentType.POLL, ContentType.DICE, ContentType.STORY, ContentType.PAID_MEDIA, ContentType.LIVE_PHOTO,
    ContentType.CHECKLIST, ContentType.RICH_MESSAGE,
}


@fallback_router.message(F.content_type.in_(FROM_A_PERSON))
async def on_anything(message: Message) -> None:
    if message.media_group_id:  # an album comes as separate messages: one answer is enough
        first = await sync_to_async(cache.add)(f'tg:album:{message.chat.id}:{message.media_group_id}', 1, ALBUM_SECONDS)
        if not first:
            return
    await show_screen(message, await sync_to_async(menu.unknown)(message.from_user.id, message.text or ''))


@fallback_router.callback_query()
async def on_any_button(query: CallbackQuery) -> None:
    await show_screen(query, Screen(await aget_text('menu_stale'), alert=True))
