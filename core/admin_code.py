"""Second step of the admin sign-in: a one-time code sent to the account's email (9.96).

The code and all counters live in the cache: production has Redis, which the gunicorn workers and the server
command share, and everything there expires by itself. A session would not do: the command could not write
into it, and a new session would reset the counters. A Redis outage therefore keeps the admin closed.

Passing the step is remembered in the session as a mark bound to the user id and the session auth hash, so it
does not matter how the person signed in. A password change voids it, and it expires after
ADMIN_EMAIL_CODE_SESSION_HOURS.
"""
import logging
import secrets
import time
from enum import Enum, auto

from django.conf import settings
from django.core.cache import cache
from django.template.loader import render_to_string
from django.utils.crypto import constant_time_compare, salted_hmac

from integrations.base import MODE_REAL
from integrations.email import EmailProvider, send_email
from users.lockout import count_attempt

logger = logging.getLogger(__name__)

CODE_TTL = 10 * 60
MAX_TRIES_PER_CODE = 5
MAX_WRONG_PER_HOUR = 15
SEND_PAUSE = 60
MAX_SENDS_PER_HOUR = 5
HOUR = 60 * 60
SESSION_KEY = 'admin_code_passed'
EMAIL_SUBJECT = 'AUTOforYOU: код входу в керування'


class SendResult(Enum):
    SENT = auto()
    NO_EMAIL = auto()
    NO_MAIL = auto()
    TOO_SOON = auto()
    HOUR_LIMIT = auto()
    FAILED = auto()


class CheckResult(Enum):
    OK = auto()
    WRONG = auto()
    NO_CODE = auto()  # never issued, expired, used or replaced by a password change
    SPENT = auto()  # too many wrong tries for this code
    BLOCKED = auto()  # too many wrong tries within the hour


def needs_code(request) -> bool:
    if not settings.ADMIN_EMAIL_CODE_ENABLED or not request.user.is_authenticated:
        return False
    mark, passed_at = request.session.get(SESSION_KEY) or ('', 0)
    fresh = time.time() - passed_at < settings.ADMIN_EMAIL_CODE_SESSION_HOURS * HOUR
    return not (fresh and constant_time_compare(mark, _mark(request.user)))


def mark_passed(request) -> None:
    request.session.cycle_key()  # a new session id once the session is worth more than before
    request.session[SESSION_KEY] = [_mark(request.user), time.time()]


def email_is_second_factor(user) -> bool:
    """Then the password alone must not be enough to move the account to another address."""
    return settings.ADMIN_EMAIL_CODE_ENABLED and (user.is_staff or user.is_superuser)


def clear_wrong_tries(user) -> None:
    """For the server command: whoever knows the password must not be able to keep the owner locked out."""
    cache.delete(_wrong_key(user))


def has_pending_code(user) -> bool:
    return _pending(user) is not None


def issue_code(user) -> str:
    """A new code that replaces the previous one."""
    code = _new_code()
    _store(user, code)
    return code


def send_code(user) -> SendResult:
    if not user.email:
        return SendResult.NO_EMAIL
    mail = EmailProvider().resolution()
    if not mail.configured or mail.mode != MODE_REAL:  # a demo letter never reaches the person
        return SendResult.NO_MAIL
    pause_key = f'admin-code-pause:{user.pk}'
    if not cache.add(pause_key, 1, SEND_PAUSE):
        return SendResult.TOO_SOON
    if count_attempt(f'admin-code-sent:{user.pk}', HOUR) > MAX_SENDS_PER_HOUR:
        return SendResult.HOUR_LIMIT
    code = _new_code()
    body = render_to_string('core/email/admin_code.txt', {'code': code, 'ttl_minutes': CODE_TTL // 60})
    # Not through the queue: the page has to say whether the letter left. EMAIL_TIMEOUT bounds the wait.
    sent = send_email(user.email, EMAIL_SUBJECT, body, sync=True)
    if not sent['queued']:
        cache.delete(pause_key)  # "send again" must work at once; the hourly limit still counts
        return SendResult.FAILED
    _store(user, code)  # only a delivered code replaces the pending one
    return SendResult.SENT


def check_code(user, code) -> CheckResult:
    record = _pending(user)
    if record is None:
        return CheckResult.NO_CODE
    # Both tries are taken before the comparison: parallel requests cannot get past the limits.
    wrong_key = _wrong_key(user)
    if count_attempt(wrong_key, HOUR) > MAX_WRONG_PER_HOUR:
        logger.warning('admin code blocked: user=%s', user.pk)
        return CheckResult.BLOCKED
    tries = count_attempt(f'admin-code-tries:{record["id"]}', CODE_TTL)
    if tries > MAX_TRIES_PER_CODE:
        return CheckResult.SPENT
    if not constant_time_compare(record['digest'], _digest(user, code)):
        logger.warning('admin code wrong: user=%s', user.pk)
        if tries < MAX_TRIES_PER_CODE:
            return CheckResult.WRONG
        cache.delete(_code_key(user))
        return CheckResult.SPENT
    # Single use: of two parallel requests with the right code only one gets in.
    if not cache.add(f'admin-code-used:{record["id"]}', 1, CODE_TTL):
        return CheckResult.NO_CODE
    cache.delete(_code_key(user))
    try:
        cache.decr(wrong_key)  # a right code is not a wrong try
    except ValueError:  # the hour is over
        pass
    return CheckResult.OK


def _mark(user) -> str:
    value = f'{user.pk}|{user.get_session_auth_hash()}'
    return salted_hmac('core.admin_code.session', value, algorithm='sha256').hexdigest()


def _digest(user, code) -> str:
    return salted_hmac('core.admin_code.code', f'{user.pk}|{code}', algorithm='sha256').hexdigest()


def _new_code() -> str:
    return f'{secrets.randbelow(10 ** 6):06d}'


def _code_key(user) -> str:
    return f'admin-code:{user.pk}'


def _wrong_key(user) -> str:
    return f'admin-code-wrong:{user.pk}'


def _store(user, code) -> None:
    record = {'id': secrets.token_hex(8), 'owner': _mark(user), 'digest': _digest(user, code)}
    cache.set(_code_key(user), record, CODE_TTL)


def _pending(user):
    record = cache.get(_code_key(user))
    if record is None or record['owner'] != _mark(user):
        return None
    return record
