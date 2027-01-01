"""What the demo outbox holds about a person, erased with the account (users.services.anonymize_user)."""
from .models import OutboxMessage


def erase_letters(addresses) -> None:
    """The demo outbox keeps the address and the body of a letter (reset links)."""
    for address in filter(None, addresses):  # `iexact=None` is IS NULL
        OutboxMessage.objects.filter(recipient__iexact=address).delete()


def erase_chat_messages(telegram_id: int) -> None:
    OutboxMessage.objects.filter(provider='telegram', recipient=str(telegram_id)).delete()
