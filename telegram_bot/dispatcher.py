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
    One dispatcher per process - for polling and for webhook.

    The router from handlers.py is a module-level object, and aiogram lets a router
    be attached to only one parent. Previously the webhook view built a new
    Dispatcher on each request: the first update passed, every next one
    failed with RuntimeError 'Router is already attached' and returned 500.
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
