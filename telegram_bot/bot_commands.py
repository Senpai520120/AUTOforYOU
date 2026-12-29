"""The bot command menu (`set_my_commands`, task 5.4) and the text above the Start button.
Descriptions come from `BotText` (keys `cmd_*`)."""
import logging

from asgiref.sync import sync_to_async

from core.c2c import c2c_enabled, c2c_public_posting_enabled
from core.modules import module_enabled
from saved_searches.kinds import available_kinds
from telegram_bot.texts import aget_text

logger = logging.getLogger(__name__)

# Order = the order in the Telegram menu. The description key is `cmd_<command>`.
BOT_COMMANDS = ('start', 'help', 'prigon', 'latest', 'unlink')
# Partner ads: shown only while anyone may post, the bot answers them to staff in the seeding mode as well.
AD_COMMANDS = ('sell', 'myads')


def _command_names() -> tuple[str, ...]:
    names = BOT_COMMANDS
    if c2c_enabled():
        names += ('find',)
    if c2c_public_posting_enabled():
        names += AD_COMMANDS
    if available_kinds():
        names += ('searches',)
    if module_enabled('services'):
        names += ('master',)
    return names


async def install_bot_commands(bot) -> None:
    """Sets the command menu. The exception is propagated: the caller decides whether it is critical."""
    from aiogram.types import BotCommand

    names = await sync_to_async(_command_names)()  # flags may read the database (core/switches.py)
    commands = [BotCommand(command=name, description=await aget_text(f'cmd_{name}')) for name in names]
    await bot.set_my_commands(commands)
    # An empty chat shows this text above the Start button, so the first step needs no command.
    await bot.set_my_description(await aget_text('bot_description'))
    await bot.set_my_short_description(await aget_text('bot_about'))
