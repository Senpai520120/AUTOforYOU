from functools import lru_cache

from aiogram import Dispatcher

from telegram_bot.ad_handlers import router as ads_router
from telegram_bot.handlers import router
from telegram_bot.menu_handlers import fallback_router
from telegram_bot.menu_handlers import router as menu_router
from telegram_bot.moderation_handlers import router as moderation_router
from telegram_bot.prigon import router as prigon_router
from telegram_bot.search_handlers import router as searches_router


@lru_cache(maxsize=1)
def get_dispatcher() -> Dispatcher:
    """
    Один диспетчер на процесс — для polling и для webhook.

    Роутер из handlers.py — модульный объект, а aiogram позволяет подключить
    роутер только к одному родителю. Раньше webhook-вью собирало новый
    Dispatcher на каждый запрос: первый апдейт проходил, каждый следующий
    падал с RuntimeError 'Router is already attached' и отдавал 500.
    """
    dp = Dispatcher()
    dp.include_router(prigon_router)  # first: while a request is open it takes the text and the contact
    dp.include_router(router)
    dp.include_router(searches_router)
    dp.include_router(menu_router)
    dp.include_router(moderation_router)
    dp.include_router(ads_router)  # after the menu: it reads free text while a form is open
    dp.include_router(fallback_router)  # last: an answer to everything the others passed by
    return dp
