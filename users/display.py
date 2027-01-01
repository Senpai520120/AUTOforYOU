"""Public display name and photo of the user (task 1.9).

Never derived from an email or a phone: the counterparty, buyer, message sender and listing owner
see only this name.
"""

ANONYMOUS_NAME = 'Користувач'
DELETED_NAME = 'Користувач видалений'


def public_avatar_url(user, request=None) -> str | None:
    """The small profile photo as others see it next to the name; None — none, or it is not to be shown."""
    if user is None or user.deleted_at is not None or user.is_banned or not user.is_active:
        return None
    return media_url(user.avatar_thumbnail, request)


def media_url(file, request=None) -> str | None:
    if not file:
        return None
    return request.build_absolute_uri(file.url) if request else file.url


def public_display_name(user) -> str:
    """«Ім'я П.» (name + first letter of the surname); without a name — «Користувач»;
    for a deleted account — «Користувач видалений»."""
    if user is None or getattr(user, 'deleted_at', None) is not None:
        return DELETED_NAME
    # Only the first word of the name and the initial of the first word of the surname: people often
    # enter the full name into the name fields.
    first_words = (user.first_name or '').split()
    if not first_words:
        return ANONYMOUS_NAME
    last_words = (user.last_name or '').split()
    first = first_words[0]
    return f'{first} {last_words[0][0].upper()}.' if last_words else first
