"""Messaging errors (4.7): the view maps them to response codes, not to 500/403 «нет доступа» (no access)."""


class ConversationRefused(ValueError):
    """The request cannot be carried out: no such ad, writing to oneself, blocking is not offered. 400."""


class NotParticipant(PermissionError):
    """The sender does not take part in the dialog. Answered with 403."""


class ListingUnavailable(LookupError):
    """The lot does not exist or is closed to the user (one answer for both, 404)."""


class ContactsInTextError(ValueError):
    """ANTISPAM_MODE=hard: the text contains contacts. Response 400 {"text": [...]} (06-Q1)."""

    message = 'Повідомлення містить контактні дані (телефон, посилання, месенджер). Видаліть їх.'

    def __init__(self, message: str | None = None):
        super().__init__(message or self.message)


class ConversationClosed(PermissionError):
    """The listing is sold or removed: replies to the dialog are closed (E5). Response 403 «Діалог закрито»."""


class RecipientDeleted(ValueError):
    """The interlocutor deleted the account (Q3). Response 400 «Користувач видалений»."""


class MessagingBlocked(PermissionError):
    """One of the two has blocked the other (9.14). Answered with 403."""


class RecipientUnavailable(LookupError):
    """9.71: nobody to write to. One answer (404) for unknown, blocked, deleted and closed to strangers."""

    message = 'Написати цій людині неможливо.'

    def __init__(self):
        super().__init__(self.message)


class DirectRefused(PermissionError):
    """9.71: a rule of direct dialogs stops the message. Answered with 403."""


class DirectContentError(ValueError):
    """9.71: links or photos before the first answer. Answered with 400 under the field."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field
