"""Safe representation of the task arguments for FailedTask (8.9)."""
import re
import uuid

from django.conf import settings

from core.logging_filters import scrub

_DETAIL_RE = re.compile(r'DETAIL:.*', re.DOTALL)


def _max_len() -> int:
    return int(getattr(settings, 'FAILED_TASK_ARG_MAX_LEN', 64))


# 2.17 (E11): only the values of arguments with these names are stored openly (object ids, flags) -
# the operator needs to understand WHICH record the failed task was processing. Everything else is masked.
# Add a new name only if the value is definitely not personal data (not email, phone, token, IBAN, VIN, text).
SAFE_ARG_NAMES = frozenset({'lead_id', 'listing_id', 'user_id', 'seller_id', 'force'})


def mask(value) -> str:
    """The default mask: type and size, without content."""
    if isinstance(value, str):
        return f'<str:{len(value)}>'
    if isinstance(value, (int, float)):
        return f'<{type(value).__name__}>'
    try:
        size = len(value)
    except TypeError:
        return f'<{type(value).__name__}>'
    return f'<{type(value).__name__}:{size}>'


def safe_repr(value):
    """A value from the allowlist of names: int/bool/None/float - as is; a short string without spaces - after
scrub;
    a long one or one with spaces - only <str:length>; anything else - type and length."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        if len(value) > _max_len() or any(ch.isspace() for ch in value):
            return f'<str:{len(value)}>'
        return scrub(value)
    return mask(value)


def _is_plain_id(value) -> bool:
    """For allowlist names only a number, a string of digits or a UUID is shown openly; other strings (tokens) -
masked."""
    if not isinstance(value, str):
        return True
    if value.isascii() and value.isdigit():
        return True
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def _arg(name, value):
    # None and bool are stored openly under ANY name: they carry no information about the user's data.
    if value is None or isinstance(value, bool):
        return value
    if name in SAFE_ARG_NAMES and _is_plain_id(value):
        return safe_repr(value)
    return mask(value)


def safe_args(args, names=None) -> list:
    """names - the task parameter names in order (from the signature); a positional argument without a name -
masked."""
    names = list(names or ())
    return [_arg(names[i] if i < len(names) else None, a) for i, a in enumerate(args or ())]


def safe_kwargs(kwargs) -> dict:
    return {str(k)[:50]: _arg(str(k), v) for k, v in (kwargs or {}).items()}


def safe_error(exc) -> str:
    from integrations.base import mask_secrets  # locally: integrations.base pulls in models/settings
    text = _DETAIL_RE.sub('', str(exc))  # PG: «DETAIL:  Key (vin)=(...) already exists» - field values
    text = scrub(mask_secrets(text))
    limit = 1000
    return text if len(text) <= limit else text[:limit] + '…'
