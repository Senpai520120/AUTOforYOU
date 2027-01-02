"""Extensible registry of providers and their statuses (task 3.1).

An adapter registers itself: `register_provider(key, title, status_fn, env_vars, checklist_anchor)`
is called from `AppConfig.ready()` of its own application. The base 8 keys are registered here
(`register_builtin_providers`). Until a provider is moved to an adapter (3.2–3.4), its status
is computed from `settings`, without calling an external API and without accessing the DB.
"""
import logging
from dataclasses import dataclass
from typing import Callable

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from core.modules import module_enabled

from .base import (
    ENV_SET,
    MODE_OFF,
    MODE_REAL,
    ProviderStatus,
    env_state,
    mode_setting_name,
    resolve_mode,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RegisteredProvider:
    key: str
    title: str
    status_fn: Callable[[], ProviderStatus]
    env_vars: tuple = ()
    checklist_anchor: str = ''


_REGISTRY: dict = {}


def register_provider(key, title, status_fn, env_vars=(), checklist_anchor=''):
    if key in _REGISTRY:
        raise ImproperlyConfigured(f'Integration provider «{key}» is already registered.')
    _REGISTRY[key] = RegisteredProvider(key, title, status_fn, tuple(env_vars), checklist_anchor)


def unregister_provider(key):
    """For tests and re-registration."""
    _REGISTRY.pop(key, None)


def is_registered(key) -> bool:
    return key in _REGISTRY


def get_providers() -> list:
    return list(_REGISTRY.values())


def build_status(provider: RegisteredProvider) -> ProviderStatus:
    """Status of one provider. A failure of the status function does not break the page."""
    try:
        status = provider.status_fn()
    except Exception as exc:  # noqa: BLE001 - the status page must always open
        logger.warning('Status of provider %s not built: %s', provider.key, type(exc).__name__)
        return ProviderStatus(
            key=provider.key, title=provider.title, mode=MODE_OFF, configured=False,
            reason='Помилка перевірки статусу', env_vars=provider.env_vars,
            checklist_anchor=provider.checklist_anchor,
        )
    status.key = provider.key
    status.title = status.title or provider.title
    if not status.env_vars:
        status.env_vars = provider.env_vars
    status.checklist_anchor = status.checklist_anchor or provider.checklist_anchor
    return status


def get_statuses(with_health=True) -> list:
    """Statuses of all registered providers. with_health=False does not touch the DB (for checks)."""
    statuses = [build_status(p) for p in get_providers()]
    if with_health:
        from .models import IntegrationHealth
        rows = {h.provider_key: h for h in IntegrationHealth.objects.all()}
        for status in statuses:
            row = rows.get(status.key)
            if row:
                status.last_success_at = row.last_success_at
                status.last_error_at = row.last_error_at
                status.last_error = row.last_error
                status.skipped_count = row.skipped_count
    return statuses


def attention_needed() -> bool:
    return any(s.needs_attention for s in get_statuses())


# ─── Status by settings (until the providers are moved to adapters) ─────────

def settings_status(key, title, credentials=(), extra_vars=(), needs_credentials=True,
                    checklist_anchor='', has_credentials=None, notes=()) -> ProviderStatus:
    """Status by `settings`: which variables are needed, whether they are set, and whether they are
placeholders."""
    if has_credentials is None:
        has_credentials = bool(credentials) and all(env_state(n) == ENV_SET for n in credentials)
    res = resolve_mode(key, has_credentials, needs_credentials, env_vars=credentials)
    setting = mode_setting_name(key)
    names = tuple(credentials) + tuple(extra_vars) + (setting,)
    return ProviderStatus(
        key=key, title=title, mode=res.mode, configured=res.configured, reason=res.reason,
        env_vars=names, env_states={n: env_state(n) for n in names}, notes=list(notes),
        checklist_anchor=checklist_anchor, mode_setting=setting, mode_setting_valid=res.valid,
    )


def _nbu():
    from pricing.rates_provider import NbuRateProvider

    return NbuRateProvider().status()


def _vin_decode():
    return settings_status('vin_decode', 'VIN-декодер (NHTSA)', needs_credentials=False,
                           checklist_anchor='2.5')


FROZEN_REASON = 'Вимкнено (заморожено до розморозки, VIN_REPORTS_ENABLED=false). Налаштовувати не потрібно'


def _frozen_status(key, title) -> ProviderStatus:
    """Paid VIN providers are frozen by a flag: the status is "off", not "not configured" (3.2a)."""
    setting = mode_setting_name(key)
    return ProviderStatus(
        key=key, title=title, mode=MODE_OFF, configured=False, reason=FROZEN_REASON,
        env_vars=('VIN_REPORTS_ENABLED', setting), mode_setting=setting,
        env_states={n: env_state(n) for n in (setting,)},
        notes=['Заморожено: ключі не потрібні'], checklist_anchor='3.2a',
    )


def _nhtsa_recalls():
    return settings_status('nhtsa_recalls', 'Відкликання NHTSA', needs_credentials=False,
                           checklist_anchor='2.5')


def _nhtsa_safety():
    return settings_status('nhtsa_safety', 'Краш-тести NHTSA', needs_credentials=False,
                           checklist_anchor='2.5')


def _vin_report():
    if not module_enabled('vin_reports'):
        return _frozen_status('vin_report', 'VIN-звіт (carVertical)')
    return settings_status('vin_report', 'VIN-звіт (carVertical)', credentials=('CARVERTICAL_API_KEY',),
                           checklist_anchor='2.5')


def _opendatabot():
    if not module_enabled('vin_reports'):
        status = _frozen_status('opendatabot', 'Opendatabot (реєстри)')
        status.notes.append('Підказка модератору в картці оголошення вмикається окремо: OPENDATABOT_MODE і ключ')
        return status
    return settings_status('opendatabot', 'Opendatabot (реєстри)', credentials=('OPENDATABOT_API_KEY',),
                           checklist_anchor='2.5')


def _lots():
    return settings_status('lots', 'Джерело лотів (ручне введення / демо / CSV)', needs_credentials=False,
                           checklist_anchor='2.5',
                           notes=['Імпорт за посиланням з аукціонів не налаштований: джерело не обрано'])


def _liqpay():
    from payments.providers import LiqPayProvider

    return LiqPayProvider().status()


def _email():
    from .email import EmailProvider

    status = EmailProvider().status()
    from_state = env_state('DEFAULT_FROM_EMAIL')
    if from_state != ENV_SET:
        status.notes.append(f'Відправник (DEFAULT_FROM_EMAIL): {from_state}')
    return status


def _telegram():
    from telegram_bot.provider import TelegramProvider

    return TelegramProvider().status()


def _instagram():
    from instagram.provider import InstagramProvider

    return InstagramProvider().status()


def _analytics_status(key, title, value, var, note_on) -> ProviderStatus:
    from core.analytics import mask

    raw = str(getattr(settings, var, '') or '').strip()
    configured = bool(value)
    if configured:
        reason = note_on
    elif raw:
        reason = f'{var}: неправильний формат, провайдер вимкнено'
    else:
        reason = 'не налаштовано'
    notes = [f'ID: {mask(value)}'] if configured else []
    return ProviderStatus(
        key=key, title=title, mode=MODE_REAL if configured else MODE_OFF, configured=configured,
        reason=reason, env_vars=(var,), env_states={var: env_state(var)}, notes=notes,
        checklist_anchor='3.5',
    )


def _ga4():
    from core.analytics import ga4_measurement_id

    return _analytics_status('ga4', 'Google Analytics 4', ga4_measurement_id(), 'GA4_MEASUREMENT_ID',
                             'налаштовано (вмикається лише після згоди)')


def _posthog():
    from core.analytics import posthog_project_key

    return _analytics_status('posthog', 'PostHog', posthog_project_key(), 'POSTHOG_PROJECT_KEY',
                             'налаштовано (вмикається лише після згоди)')


def _cloudflare_analytics():
    from core.analytics import cloudflare_analytics_token

    return _analytics_status('cloudflare_analytics', 'Cloudflare Web Analytics', cloudflare_analytics_token(),
                             'CLOUDFLARE_ANALYTICS_TOKEN', 'налаштовано (без cookies)')


def register_builtin_providers():
    register_provider('nbu', 'Курс НБУ', _nbu, (), '2.5')
    register_provider('vin_decode', 'VIN-декодер (NHTSA)', _vin_decode, (), '2.5')
    register_provider('nhtsa_recalls', 'Відкликання NHTSA', _nhtsa_recalls, (), '2.5')
    register_provider('nhtsa_safety', 'Краш-тести NHTSA', _nhtsa_safety, (), '2.5')
    register_provider('vin_report', 'VIN-звіт (carVertical)', _vin_report, ('CARVERTICAL_API_KEY',), '2.5')
    register_provider('opendatabot', 'Opendatabot (реєстри)', _opendatabot, ('OPENDATABOT_API_KEY',), '2.5')
    register_provider('lots', 'Джерело лотів (ручне введення / демо / CSV)', _lots, (), '2.5')
    register_provider('liqpay', 'LiqPay (платежі)', _liqpay, ('LIQPAY_PUBLIC_KEY', 'LIQPAY_PRIVATE_KEY'), '2.6')
    register_provider('email', 'Пошта (SMTP)', _email, ('EMAIL_BACKEND', 'EMAIL_HOST', 'DEFAULT_FROM_EMAIL'), '2.4')
    register_provider('telegram', 'Telegram', _telegram, ('TELEGRAM_BOT_TOKEN',), '2.7')
    register_provider('instagram', 'Instagram', _instagram, ('INSTAGRAM_ACCESS_TOKEN', 'IG_USER_ID'), '2.7a')
    register_provider('ga4', 'Google Analytics 4', _ga4, ('GA4_MEASUREMENT_ID',), '3.5')
    register_provider('posthog', 'PostHog', _posthog, ('POSTHOG_PROJECT_KEY',), '3.5')
    register_provider('cloudflare_analytics', 'Cloudflare Web Analytics', _cloudflare_analytics,
                      ('CLOUDFLARE_ANALYTICS_TOKEN',), '3.5')
