"""What the Telegram bot holds about a person, erased with the account (users.services.anonymize_user)."""
from django.db import transaction

from .ad_dialog import forget_dialog
from .models import TelegramLinkToken
from .prigon_state import drop_request


def erase_user_data(user) -> None:
    TelegramLinkToken.objects.filter(user=user).delete()


def forget_chat(telegram_id: int) -> None:
    """Drop the unfinished dialogs of the chat once the erasure is committed."""
    transaction.on_commit(lambda: forget_dialog(telegram_id))
    transaction.on_commit(lambda: drop_request(telegram_id))
