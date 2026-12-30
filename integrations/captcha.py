"""Anti-bot adapter (task 1.6, decision Q2).

Interface ``CaptchaVerifier.verify(token, ip) -> bool``. The provider - ``settings.CAPTCHA_PROVIDER``:

- ``turnstile`` - Cloudflare Turnstile (needs TURNSTILE_SECRET_KEY, otherwise only the honeypot remains
  and a warning in the log: an honest "not configured" status, the site does not crash);
- ``honeypot`` - without an external service: the hidden field ``website`` is empty + a signed timestamp of
  the form issue (``/auth/config/`` -> captcha.form_token) not younger than CAPTCHA_MIN_FILL_SECONDS;
- ``off`` - checks nothing (only DEBUG and tests, see the system check).

The honeypot field ``website`` is ALWAYS checked (except ``off``); Turnstile is added on top.

All points use only ``require_captcha(request, data, *, point)``. The refusal body:
``{"code": "captcha_failed", "captcha_token": ["..."]}`` (for login also ``captcha_required: true``).
The log gets ``point`` and the reason (missing | invalid | network | config | honeypot | reuse), but not the token
or the secret. A series of network or config failures alerts the owner: real visitors are being refused.

The Q2 register of points (the source of truth for 1.5, 1.7, 2.1, 2.3, 4.5):

| Point | When captcha is needed | Server | UI | Throttle |
|----------------|--------------------------------------------------------|--------|-----|----------------|
| register | always | 1.6 | 1.6 | register (1.5) |
| login | after CAPTCHA_LOGIN_AFTER_FAILURES failures or ON_LOGIN | 1.6 | 1.6 | login (1.5) |
| dealer_apply | always | 1.6 | 1.6 | existing |
| password_reset | reset request (the link from the email - without captcha) | 1.7 | 1.7 | password_reset |
| broker_lead | always, guest and logged-in (a filled honeypot - | 2.1 | 2.3 | lead (2.1) |
|                | silently 201 without a record) | | | |
| guest_phone | guest, POST /contact/ | 4.5 | 4.5 | contact_guest |
| feedback | always (the /contacts form; honeypot - silently 204) | 9.37 | 9.37 | feedback |
| complaint | no captcha | - | - | reports (4.5) |
"""
import logging
import secrets
import time
from typing import NamedTuple

import httpx
from django.conf import settings
from django.core import signing
from django.core.cache import cache
from rest_framework.exceptions import ValidationError
from rest_framework.throttling import BaseThrottle

logger = logging.getLogger(__name__)

TURNSTILE_VERIFY_URL = 'https://challenges.cloudflare.com/turnstile/v0/siteverify'
TURNSTILE_TIMEOUT = 5
TURNSTILE_TOKEN_MAX_LENGTH = 2048  # the limit Cloudflare documents for a token
# Error codes of siteverify that are about our keys or Cloudflare itself, not about the visitor's token.
TURNSTILE_CONFIG_ERRORS = {'missing-input-secret', 'invalid-input-secret'}
TURNSTILE_SERVICE_ERRORS = {'internal-error'}
# This many such failures within the window are an outage, not a blip.
OUTAGE_REASONS = ('network', 'config')
OUTAGE_THRESHOLD = 3
OUTAGE_WINDOW_SECONDS = 600
OUTAGE_COUNT_KEY = 'captcha:outage_count'
OUTAGE_ALERT_KEY = 'captcha:outage_alert'
OUTAGE_SUBJECT = 'AUTOforYOU: капча не працює, заявки відхиляються'
OUTAGE_TEXT = ('⚠ AUTOforYOU: перевірка Turnstile кілька разів поспіль не спрацювала ({reason}). Заявки, реєстрація й '
               'інші форми відхиляються. Перевірте ключі TURNSTILE_* і доступ до challenges.cloudflare.com.')
HONEYPOT_FIELD = 'website'
FORM_TOKEN_SALT = 'integrations.captcha.form'  # noqa: S105 - a signing salt is not secret, the key is SECRET_KEY
NONCE_CACHE_PREFIX = 'captcha:nonce:'
FAILURE_MESSAGE = 'Не вдалося пройти перевірку. Спробуйте ще раз.'


class CaptchaResult(NamedTuple):
    ok: bool
    reason: str = ''  # missing | invalid | network | config


def issue_form_token(ip=''):
    """Signed one-time form token for honeypot mode: time, nonce, issue IP."""
    payload = {'t': int(time.time()), 'n': secrets.token_hex(8), 'ip': ip or ''}
    return signing.dumps(payload, salt=FORM_TOKEN_SALT)


class CaptchaVerifier:
    def check(self, token, ip) -> CaptchaResult:
        raise NotImplementedError

    def verify(self, token, ip) -> bool:
        return self.check(token, ip).ok


class DisabledVerifier(CaptchaVerifier):
    def check(self, token, ip):
        return CaptchaResult(True)


class HoneypotVerifier(CaptchaVerifier):
    """Checks the form token: signature, age (min CAPTCHA_MIN_FILL_SECONDS, max
    CAPTCHA_FORM_TOKEN_MAX_AGE), binding to the IP and one-time use (the nonce is burned after success)."""

    def check(self, token, ip):
        if not token or not isinstance(token, str):
            return CaptchaResult(False, 'missing')
        try:
            payload = signing.loads(
                token, salt=FORM_TOKEN_SALT, max_age=settings.CAPTCHA_FORM_TOKEN_MAX_AGE,
            )
            issued, nonce, token_ip = int(payload['t']), str(payload['n']), payload['ip']
        except (signing.BadSignature, KeyError, TypeError, ValueError):
            return CaptchaResult(False, 'invalid')
        if (token_ip or '') != (ip or ''):
            return CaptchaResult(False, 'invalid')
        age = time.time() - issued
        if age < settings.CAPTCHA_MIN_FILL_SECONDS or age > settings.CAPTCHA_FORM_TOKEN_MAX_AGE:
            return CaptchaResult(False, 'invalid')
        # Burn the token only after a successful check; add is atomic - a race of two requests is cut off.
        if not cache.add(NONCE_CACHE_PREFIX + nonce, 1, settings.CAPTCHA_FORM_TOKEN_MAX_AGE):
            return CaptchaResult(False, 'reuse')
        return CaptchaResult(True)


class TurnstileVerifier(CaptchaVerifier):
    def __init__(self, secret):
        self._secret = secret

    def check(self, token, ip):
        if not token or not isinstance(token, str):
            return CaptchaResult(False, 'missing')
        # Not a token the widget could have issued: refuse here, so that junk never looks like our outage.
        if len(token) > TURNSTILE_TOKEN_MAX_LENGTH or not token.isascii():
            return CaptchaResult(False, 'invalid')
        payload = {'secret': self._secret, 'response': token}
        if ip and '/' not in ip:  # an IPv6 visitor is known by the network, and the field takes only an address
            payload['remoteip'] = ip
        try:
            response = httpx.post(TURNSTILE_VERIFY_URL, data=payload, timeout=TURNSTILE_TIMEOUT)
            body = response.json()
        except Exception as exc:  # network, timeout, non-JSON; the error text is not logged
            logger.warning('turnstile siteverify unavailable: %s', type(exc).__name__)
            return CaptchaResult(False, 'network')
        if isinstance(body, dict) and body.get('success') is True:
            return CaptchaResult(True)
        codes = set(body.get('error-codes') or []) if isinstance(body, dict) else set()
        if codes & TURNSTILE_CONFIG_ERRORS:
            return CaptchaResult(False, 'config')
        if not isinstance(body, dict) or codes & TURNSTILE_SERVICE_ERRORS:
            return CaptchaResult(False, 'network')
        return CaptchaResult(False, 'invalid')


def _note_outage(reason: str) -> None:
    """Counts the failure and queues one owner alert per pause. Never changes the refusal itself."""
    from core.tasks import send_owner_alert_task

    try:
        cache.add(OUTAGE_COUNT_KEY, 0, OUTAGE_WINDOW_SECONDS)
        if cache.incr(OUTAGE_COUNT_KEY) < OUTAGE_THRESHOLD:
            return
        # A second key so that a flood of requests queues one task, not one per request.
        if not cache.add(f'{OUTAGE_ALERT_KEY}:queued', 1, OUTAGE_WINDOW_SECONDS):
            return
        send_owner_alert_task.delay(
            OUTAGE_ALERT_KEY, OUTAGE_TEXT.format(reason=reason), OUTAGE_SUBJECT,
            settings.FAILED_TASK_ALERT_COOLDOWN_MINUTES * 60)
    except Exception as exc:
        logger.warning('captcha outage alert not queued (%s)', type(exc).__name__)


def _clear_outage_count() -> None:
    """The provider answers again, so earlier failures are no longer «in a row». Never fails the visitor."""
    try:
        if cache.get(OUTAGE_COUNT_KEY):  # a read on each success, a write only when there is something to clear
            cache.delete(OUTAGE_COUNT_KEY)
    except Exception as exc:
        logger.warning('captcha outage count not cleared (%s)', type(exc).__name__)


def get_captcha_verifier() -> CaptchaVerifier:
    provider = settings.CAPTCHA_PROVIDER
    if provider == 'off':
        return DisabledVerifier()
    if provider == 'turnstile':
        if settings.TURNSTILE_SECRET_KEY:
            return TurnstileVerifier(settings.TURNSTILE_SECRET_KEY)
        logger.warning('CAPTCHA_PROVIDER=turnstile, but TURNSTILE_SECRET_KEY is not set: honeypot only')
    return HoneypotVerifier()


def captcha_public_config(request=None):
    """Public part of the configuration for /auth/config/ (without secrets)."""
    verifier = get_captcha_verifier()
    if isinstance(verifier, TurnstileVerifier):
        effective = 'turnstile'
    elif isinstance(verifier, HoneypotVerifier):
        effective = 'honeypot'
    else:
        effective = 'off'
    config = {
        'provider': effective,
        'site_key': settings.TURNSTILE_SITE_KEY if effective == 'turnstile' else '',
        'login_after_failures': settings.CAPTCHA_LOGIN_AFTER_FAILURES,
        'on_login': settings.CAPTCHA_ON_LOGIN,
    }
    if effective == 'honeypot':
        config['form_token'] = issue_form_token(BaseThrottle().get_ident(request) if request else '')
    return config


class CaptchaFailed(ValidationError):
    def __init__(self, extra=None):
        super().__init__()
        # A flat dict: a bool in ValidationError turns into a string, so detail is set directly.
        self.detail = {'code': 'captcha_failed', 'captcha_token': [FAILURE_MESSAGE], **(extra or {})}


def require_captcha(request, data, *, point, extra=None):
    """Check the captcha or raise CaptchaFailed (400, code=captcha_failed).

    ``data`` - the request body (dict-like): ``captcha_token`` and the honeypot field ``website``.
    ``extra`` - additional keys of the refusal body (login: ``{'captcha_required': True}``).
    """
    verifier = get_captcha_verifier()
    if isinstance(verifier, DisabledVerifier):
        return
    getter = data.get if hasattr(data, 'get') else (lambda key, default=None: default)
    if getter(HONEYPOT_FIELD):
        logger.warning('captcha failed: point=%s reason=honeypot', point)
        raise CaptchaFailed(extra)
    ip = BaseThrottle().get_ident(request)
    result = verifier.check(getter('captcha_token'), ip)
    if not result.ok:
        logger.warning('captcha failed: point=%s reason=%s', point, result.reason)
        if result.reason in OUTAGE_REASONS:
            _note_outage(result.reason)
        raise CaptchaFailed(extra)
    _clear_outage_count()
