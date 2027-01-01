"""Sending emails via the adapter (task 3.4a, 01-C3, 01-C7, 03-C10, N-28).

`send_email(to, subject, body)` - the single email sending point of the project. The sender is always
`settings.DEFAULT_FROM_EMAIL`. The mode - `EMAIL_MODE`:
- auto: real if `EMAIL_BACKEND` is smtp and `EMAIL_HOST` and `DEFAULT_FROM_EMAIL` are set; otherwise "not
  configured";
- real: emails go to the configured backend (smtp, locmem in tests); the console backend = a configuration
  error;
- demo: console + `OutboxMessage`, nothing goes outside;
- off: emails are not sent.

Sending is asynchronous (Celery `send_email_task`, timeout `EMAIL_TIMEOUT`). SMTP errors are written to
`IntegrationHealth`; the recipient address and secrets do not get into the log or the journal.
"""
import logging
import re
import smtplib

from django.conf import settings
from django.core.mail import EmailMessage, get_connection

from core.logging_filters import scrub
from core.test_runner import ExternalNetworkBlocked

from .base import (
    MODE_DEMO,
    MODE_REAL,
    BaseProvider,
    ModeResolution,
    configured_mode,
    is_placeholder,
    mask_secrets,
    record_error,
    record_success,
    resolve_mode,
)

logger = logging.getLogger(__name__)

CONSOLE_BACKEND = 'django.core.mail.backends.console.EmailBackend'
LOCMEM_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
EMAIL_UNAVAILABLE_DETAIL = 'Відправка листів тимчасово не налаштована, зверніться до підтримки'


class EmailDeliveryError(OSError):
    """A sending failure (network, SMTP). OSError: Celery `ResilientTask` retries such tasks."""


class EmailRecipientRefused(EmailDeliveryError):
    """The server refused this very address for good (a mistyped mailbox, say): not an outage of our mail."""


# A reply to RCPT is about the recipient by its code or by its enhanced status (RFC 3463): x.1.x the address, x.2.x
# the mailbox. x.1.7 and x.1.8 are about the sender, 5.7.x is policy (relaying, authentication): our side.
BAD_ADDRESS_CODES = (501, 550, 551, 553, 556)
_RECIPIENT_STATUS = re.compile(rb'[45]\.(?:1\.(?![78]\b)|2\.)\d')
_SENDER_OR_POLICY_STATUS = re.compile(rb'[45]\.1\.[78]\b|5\.7\.')


def _is_recipient_refusal(exc) -> bool:
    if not isinstance(exc, smtplib.SMTPRecipientsRefused) or not exc.recipients:
        return False
    return all(
        not _SENDER_OR_POLICY_STATUS.search(reply)
        and (code in BAD_ADDRESS_CODES or _RECIPIENT_STATUS.match(reply))
        for code, reply in exc.recipients.values()
    )


class EmailRejected(Exception):
    """The email was not accepted for a non-network reason (for example, an invalid header). It is not retried."""


def email_timeout() -> int:
    return int(getattr(settings, 'EMAIL_TIMEOUT', 10))


def _redact(text) -> str:
    """Removes addresses, phones and secrets: the recipient does not get into the journal and the log (03-S4,
A14)."""
    return scrub(mask_secrets(text))


class EmailProvider(BaseProvider):
    key = 'email'
    title = 'Пошта (SMTP)'
    env_vars = ('EMAIL_BACKEND', 'EMAIL_HOST', 'DEFAULT_FROM_EMAIL', 'EMAIL_HOST_USER', 'EMAIL_HOST_PASSWORD')
    checklist_anchor = '2.4'

    @staticmethod
    def _backend() -> str:
        return str(getattr(settings, 'EMAIL_BACKEND', '') or '')

    @staticmethod
    def _from_ok() -> bool:
        """The sender is set, not a placeholder and not a service domain (localhost, example.*): emails from it are
not delivered."""
        value = str(getattr(settings, 'DEFAULT_FROM_EMAIL', '') or '').strip()
        if is_placeholder(value):
            return False
        domain = value.rsplit('@', 1)[-1].rstrip('>').lower()
        if domain in ('localhost', 'example') or domain.startswith('example.'):
            return False
        return not domain.endswith(('.localhost', '.example', '.local', '.invalid'))

    def _smtp_ok(self) -> bool:
        """smtp backend with a set host (without a host, emails fail in the worker)."""
        host_ok = not is_placeholder(getattr(settings, 'EMAIL_HOST', ''))
        return 'smtp' in self._backend().lower() and host_ok

    def _real_backend_ok(self) -> bool:
        """The working backend for real: smtp with a host; locmem - only in tests (IS_TESTING)."""
        if self._smtp_ok():
            return True
        return self._backend() == LOCMEM_BACKEND and bool(getattr(settings, 'IS_TESTING', False))

    def has_credentials(self) -> bool:
        return self._smtp_ok() and self._from_ok()

    def resolution(self) -> ModeResolution:
        if configured_mode(self.key) == 'real':
            if not self._from_ok():
                return ModeResolution(MODE_REAL, False, 'Помилка конфігурації: EMAIL_MODE=real, але немає DEFAULT_FROM_EMAIL')
            if self._backend() == CONSOLE_BACKEND:
                return ModeResolution(
                    MODE_REAL, False, 'Помилка конфігурації: EMAIL_MODE=real, але EMAIL_BACKEND - консольний',
                )
            if not self._real_backend_ok():
                return ModeResolution(
                    MODE_REAL, False, 'Помилка конфігурації: EMAIL_MODE=real потребує smtp-бекенд і EMAIL_HOST',
                )
            return ModeResolution(MODE_REAL, True, 'Налаштовано')
        res = resolve_mode(self.key, self.has_credentials(), env_vars=('EMAIL_BACKEND', 'EMAIL_HOST', 'DEFAULT_FROM_EMAIL'))
        if res.valid and not res.configured and res.reason.startswith('Не налаштовано'):
            return ModeResolution(
                res.mode, False, 'Не налаштовано: потрібні EMAIL_BACKEND (smtp), EMAIL_HOST, DEFAULT_FROM_EMAIL',
            )
        return res


def email_configured() -> bool:
    return EmailProvider().is_configured()


def _outbox_body(body) -> str:
    """The email body for the Outbox: query strings of links (uid, token) and secrets are replaced with `***`."""
    return scrub(mask_secrets(body))


def _deliver_demo(to, subject, body) -> None:
    """Demo: the address and the body go into OutboxMessage (admin superuser), but the links and tokens are masked
(A6).

    Only the subject goes to stdout and the log. A working password reset link is not stored anywhere.
    """
    from .models import write_outbox

    write_outbox('email', recipient=to, subject=subject, body=_outbox_body(body))
    logger.info('Email (demo): «%s» written to Outbox; the address and the body are not written to the log', subject)


def deliver_email(to, subject, body, headers=None) -> str:
    """Synchronous delivery according to the current mode. Returns 'real', 'demo' or 'skipped'.

    Errors are not swallowed: they are written to IntegrationHealth (without the address) and re-raised in a
    depersonalised form, so that Celery retries the task, and the final failure gets into the failed-task
    accounting (8.9). `headers` - optional email headers (for example `List-Unsubscribe`, 4.9); None for old
    queue messages.
    """
    res = EmailProvider().resolution()
    if not res.configured:
        # A9: a silent skip = a lost email; it is visible in the integration status and in the log.
        record_error('email', EmailDeliveryError(f'письмо не отправлено: {res.reason}'))
        logger.warning('Email not sent: %s', res.reason)
        return 'skipped'
    if res.mode == MODE_DEMO:
        _deliver_demo(to, subject, body)
        return 'demo'
    try:
        connection = get_connection(timeout=email_timeout())
        EmailMessage(
            subject, body, settings.DEFAULT_FROM_EMAIL, [to], connection=connection, headers=headers or None,
        ).send()
    except ExternalNetworkBlocked:
        raise
    except Exception as exc:
        safe = f'{type(exc).__name__}: {_redact(exc)}'
        record_error('email', EmailDeliveryError(safe))
        logger.warning('Email: sending error (%s)', type(exc).__name__)
        if isinstance(exc, OSError):
            error = EmailRecipientRefused if _is_recipient_refusal(exc) else EmailDeliveryError
            raise error(safe) from None
        raise EmailRejected(safe) from None
    record_success('email')
    return 'real'


def send_email(to, subject, body, *, sync=False, raise_errors=False, headers=None, critical=False) -> dict:
    """Puts the email into the queue. Never raises an exception: a business operation does not fail because of
mail.

    Answer: {'configured', 'queued', 'mode', 'reason'|'error'}. `configured: False` - the email was not
    queued,
    the calling code may offer a fallback channel (2.12) or show "not configured".
    `sync=True` - deliver at once (the «Надіслати тестовий лист» button), the error is returned in `error`.
    `raise_errors=True` (together with sync) - for code inside the worker: the error is re-raised, Celery
    retries.
    `headers` - a dict of additional email headers; it goes into the queue only if set (backward
    compatibility).
    `critical=True` - a queued letter whose failure alerts the owner at once (the lead code).
    """
    res = EmailProvider().resolution()
    if not res.configured:
        return {'configured': False, 'queued': False, 'mode': res.mode, 'reason': res.reason}
    if not to:  # an account without an address (9.94): nothing to deliver and nothing broken
        return {'configured': True, 'queued': False, 'mode': res.mode}
    result = {'configured': True, 'queued': True, 'mode': res.mode}
    try:
        if sync:
            deliver_email(to, subject, body, headers) if headers else deliver_email(to, subject, body)
        else:
            from .tasks import send_email_task, send_lead_code_email_task
            task = send_lead_code_email_task if critical else send_email_task
            if headers:
                task.delay(to, subject, body, headers)
            else:
                task.delay(to, subject, body)
    except ExternalNetworkBlocked:
        raise
    except Exception as exc:
        if raise_errors:
            raise
        logger.warning('Email: message not sent (%s)', type(exc).__name__)
        return {**result, 'queued': False, 'error': type(exc).__name__}
    return result
