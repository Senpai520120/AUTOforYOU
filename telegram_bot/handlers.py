import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

from telegram_bot.formatting import listing_card_html
from telegram_bot.texts import aget_text

logger = logging.getLogger(__name__)
router = Router(name='autoforyou')


# ─── /start ──────────────────────────────────────────────────────────────────

@router.message(CommandStart(deep_link=True))
async def cmd_start_deeplink(message: Message, command: CommandObject) -> None:
    payload = command.args or ''
    if payload.startswith('link_'):
        await _handle_link_token(message, payload[5:])
    else:
        await message.answer(await aget_text('start_other_payload'), parse_mode='HTML')


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(await aget_text('start'), parse_mode='HTML')


# ─── /help ───────────────────────────────────────────────────────────────────

@router.message(Command('help'))
async def cmd_help(message: Message) -> None:
    from asgiref.sync import sync_to_async

    from saved_searches.kinds import available_kinds
    from telegram_bot.ad_dialog import section_open_for

    text = await aget_text('help')
    if message.chat.type == 'private':
        if await sync_to_async(available_kinds)():
            text += '\n' + await aget_text('help_searches')
        if await sync_to_async(section_open_for)(message.from_user.id):
            text += '\n' + await aget_text('help_ads')
    await message.answer(text, parse_mode='HTML')


# ─── /unlink ─────────────────────────────────────────────────────────────────

@router.message(Command('unlink'))
async def cmd_unlink(message: Message) -> None:
    from asgiref.sync import sync_to_async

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
    from asgiref.sync import sync_to_async
    from django.conf import settings

    from core.modules import module_enabled

    @sync_to_async
    def _fetch():
        if not module_enabled('lots'):
            return []
        from listings.models import Listing
        qs = (
            Listing.objects
            .filter(status__in=['in_stock', 'in_transit'], channel='retail', availability='active', is_hidden=False)
            .select_related('vehicle')
            .prefetch_related('vehicle__images')
            .order_by('-created_at')[:5]
        )
        result = []
        for listing in qs:
            v = listing.vehicle
            img = (
                v.images.filter(is_primary=True).first()
                or v.images.first()
            )
            result.append({
                'id': listing.pk,
                'title_parts': (v.make, v.model, v.year),
                'price': listing.price,
                'currency': listing.currency,
                'status': listing.get_status_display(),
                'photo_url': (img.source_url or '') if img else '',
            })
        return result

    items = await _fetch()
    if not items:
        await message.answer(await aget_text('latest_empty'), parse_mode='HTML')
        return

    site_url = str(settings.SITE_URL).rstrip('/')
    button_text = await aget_text('btn_view')
    for item in items:
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(
                text=button_text,
                url=f'{site_url}/listings/{item["id"]}',
            )
        ]])
        # Шаблон читается из БД/кэша: вне async-потока ORM недоступен.
        text = await sync_to_async(listing_card_html)(
            item['title_parts'], item['price'], item['currency'], item['status'])
        await message.answer(text, reply_markup=kb, parse_mode='HTML')


# ─── Deep-link: привязка аккаунта ────────────────────────────────────────────

async def _handle_link_token(message: Message, token_str: str) -> None:
    from asgiref.sync import sync_to_async

    @sync_to_async
    def _process(telegram_id: int, token_str: str) -> str:
        from django.db import IntegrityError, transaction

        from telegram_bot.models import TelegramLinkToken
        from telegram_bot.phone_verify import LINKABLE_ACCOUNT
        from users.models import CustomUser

        # Проверка и погашение токена атомарны: строка блокируется на время транзакции,
        # из двух параллельных апдейтов с одним токеном второй увидит used=True.
        with transaction.atomic():
            token_hash = TelegramLinkToken.hash_token(token_str)
            # Lock order is user -> token, the same as in account deletion and unlinking (no deadlock).
            # A ban or a deletion request cannot slip in between this check and the save.
            user = CustomUser.objects.select_for_update().filter(
                pk__in=TelegramLinkToken.objects.filter(token_hash=token_hash).values('user_id'), **LINKABLE_ACCOUNT,
            ).first()
            token_obj = TelegramLinkToken.objects.select_for_update().filter(token_hash=token_hash).first()
            if user is None or token_obj is None:
                return 'invalid'

            if not token_obj.is_valid():
                return 'expired'

            if user.telegram_id == telegram_id:
                return 'already'
            if CustomUser.objects.filter(telegram_id=telegram_id).exclude(pk=user.pk).exists():
                return 'taken'

            # Условное погашение: страховка там, где блокировка строк недоступна (SQLite).
            if not TelegramLinkToken.objects.filter(pk=token_obj.pk, used=False).update(used=True):
                return 'expired'
            try:
                with transaction.atomic():  # savepoint: IntegrityError не ломает внешнюю транзакцию
                    update_fields = ['telegram_id']
                    if user.telegram_id is not None:
                        # 10.23: перепривязка на другой Telegram - подтверждение телефона было для прежнего чата
                        user.verified_phone = None
                        user.phone_verified_at = None
                        update_fields += ['verified_phone', 'phone_verified_at']
                    user.telegram_id = telegram_id
                    user.save(update_fields=update_fields)
            except IntegrityError:
                transaction.set_rollback(True)  # откатывается и погашение: токен остаётся неиспользованным
                return 'taken'
            return 'ok'

    result = await _process(message.from_user.id, token_str)
    key = {
        'ok': 'link_ok', 'already': 'link_already', 'taken': 'link_taken', 'expired': 'link_expired',
    }.get(result, 'link_invalid')
    await message.answer(await aget_text(key), parse_mode='HTML')
    if result in ('ok', 'already'):
        await ask_contact(message)


# ─── Подтверждение телефона контактом (4.10) ─────────────────────────────────

async def ask_contact(message: Message) -> None:
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=await aget_text('btn_share_contact'), request_contact=True)]],
        resize_keyboard=True, one_time_keyboard=True,
    )
    await message.answer(await aget_text('phone_ask'), reply_markup=kb, parse_mode='HTML')


@router.message(F.contact, F.chat.type == 'private')
async def on_contact(message: Message) -> None:
    from asgiref.sync import sync_to_async

    from telegram_bot.phone_verify import TelegramContactVerifier

    contact = message.contact
    if message.from_user is None or contact is None:
        return
    result = await sync_to_async(TelegramContactVerifier().confirm)(
        telegram_id=message.from_user.id, contact_user_id=contact.user_id, phone_number=contact.phone_number,
    )
    key = {
        'ok': 'phone_ok', 'not_own': 'phone_not_own', 'not_linked': 'phone_not_linked', 'taken': 'phone_taken',
    }.get(result, 'phone_bad')
    logger.info('phone verify via telegram: result=%s', result)  # без номера и id
    await message.answer(await aget_text(key), reply_markup=ReplyKeyboardRemove(), parse_mode='HTML')
