"""Buttons of the moderator. Photos cannot be put into the message being edited, so a card is sent anew."""
import logging

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile, CallbackQuery, InputMediaPhoto
from asgiref.sync import sync_to_async

from telegram_bot import moderation
from telegram_bot.moderation import Card, ModerationButton
from telegram_bot.show import show_screen
from telegram_bot.texts import aget_text

logger = logging.getLogger(__name__)

ALBUM_MAX = 10  # photos in one Telegram album
STEPS = {
    'next': lambda data: (moderation.show_next, data.pk),
    'show': lambda data: (moderation.show_again, data.pk),
    'ok': lambda data: (moderation.approve, data.pk, data.value),
    'no': lambda data: (moderation.ask_reason, data.pk),
    'why': lambda data: (moderation.reject, data.pk, data.value),
}

router = Router(name='moderation')
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)


@router.callback_query(ModerationButton.filter(F.action.in_(STEPS)))
async def on_moderation(query: CallbackQuery, callback_data: ModerationButton) -> None:
    card = await sync_to_async(moderation.run_step)(query.from_user.id, *STEPS[callback_data.action](callback_data))
    try:
        await _send_ad(query, card)
    except TelegramAPIError as exc:  # no decision about what the moderator has not seen
        logger.warning('moderation card was not sent whole: %s', type(exc).__name__)
        card.screen.text = f"{await aget_text('md_send_failed')}\n\n{card.screen.text}"
        card.screen.rows = [[item for item in row if not (item.callback_data or '').startswith('md:ok:')]
                            for row in card.screen.rows]
    await show_screen(query, card.screen, anew=bool(card.photos or card.texts))


async def _send_ad(query: CallbackQuery, card: Card) -> None:
    chat_id = query.message.chat.id
    for start in range(0, len(card.photos), ALBUM_MAX):
        album = [InputMediaPhoto(media=BufferedInputFile(photo, f'{number}.jpg'))
                 for number, photo in enumerate(card.photos[start:start + ALBUM_MAX], start)]
        if len(album) == 1:  # Telegram takes no album of one photo
            await query.bot.send_photo(chat_id, album[0].media)
        else:
            await query.bot.send_media_group(chat_id, album)
    for text in card.texts:
        await query.bot.send_message(chat_id, text, parse_mode='HTML')
