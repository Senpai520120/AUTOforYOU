"""Launch readiness: the single source of truth for `manage.py launch_check` and the template completeness
test (task 7.7a).

- `REQUIRED_VARS` - variables required for production (group -> list). Used by both `launch_check` and
  the test `core/tests_env_templates.py` (each one is in `.env.example` and in `docs/LAUNCH_CHECKLIST.md`).
- `PROD_TEMPLATE_VALUES` / `DEV_TEMPLATE_VALUES` - values that must be set in the `.env` templates.
- `run_checks(wave, ...)` - read-only: not a single DB write and not a single network call.
  Secrets are not printed: only "set / not set".

Mode `wave=1` (WAVE-1) is the only one in 7.7a; the WAVE-2 mode is task 7.7b.
"""
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parseaddr
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings
from django.http.request import validate_host
from django.utils import timezone

from core.c2c import c2c_in_environment, c2c_public_posting_in_environment, payments_in_environment
from core.secret_key import MIN_PROD_KEY_LENGTH, PLACEHOLDER_MARKERS
from integrations.base import MODE_DEMO, is_placeholder

ERROR = 'error'
WARNING = 'warning'
OK = 'ok'
INFO = 'info'

# Source of the value: 'settings' - Django settings (replaced by override_settings in tests),
# 'env' - os.environ (variables that Django settings do not store: read by nginx, backup, Sentry).
SETTINGS = 'settings'
ENV = 'env'

# Required for production: group -> [(name, source, what it is)]. An empty value or a placeholder = error.
REQUIRED_VARS = {
    'Django і безпека': [
        ('SECRET_KEY', SETTINGS, 'секретний ключ Django (не коротше 50 символів, без заглушок)'),
        ('ALLOWED_HOSTS', SETTINGS, 'домен сайту'),
        ('CORS_ALLOWED_ORIGINS', SETTINGS, 'origin сайту для API'),
        ('CSRF_TRUSTED_ORIGINS', SETTINGS, 'origin для POST з cookie-сесією'),
    ],
    'Домен і HTTPS': [
        ('DOMAIN', ENV, 'домен сайту без http/https'),
        ('SITE_URL', SETTINGS, 'повна адреса сайту (https://домен)'),
    ],
    'БД і Redis': [
        ('DATABASE_URL', ENV, 'адреса PostgreSQL'),
        ('POSTGRES_PASSWORD', ENV, 'пароль PostgreSQL'),
        ('REDIS_URL', ENV, 'адреса Redis'),
        ('REDIS_PASSWORD', ENV, 'пароль Redis'),
    ],
    'Пошта': [
        ('EMAIL_HOST', SETTINGS, 'SMTP-сервер'),
        ('EMAIL_HOST_USER', SETTINGS, 'користувач SMTP'),
        ('EMAIL_HOST_PASSWORD', SETTINGS, 'пароль SMTP'),
        ('DEFAULT_FROM_EMAIL', SETTINGS, 'адреса відправника на вашому домені'),
    ],
    'Моніторинг': [
        ('SENTRY_DSN', ENV, 'Sentry/GlitchTip DSN'),
        ('CELERY_HEARTBEAT_URL', ENV, 'адреса сервісу-сторожа для Celery (Healthchecks.io тощо)'),
        ('BACKUP_HEARTBEAT_URL', ENV, 'https-адреса сервісу-сторожа для бекапу (Healthchecks.io тощо; задається в .env, '
                                      'її пінгує docker/backup/backup.sh після успішного бекапу)'),
    ],
    'Резервні копії поза сервером': [
        ('BACKUP_S3_BUCKET', ENV, 'bucket R2/S3 для бекапів'),
        ('BACKUP_S3_ENDPOINT_URL', ENV, 'endpoint R2/S3'),
        ('BACKUP_S3_ACCESS_KEY_ID', ENV, 'ключ доступу до bucket бекапів'),
        ('BACKUP_S3_SECRET_ACCESS_KEY', ENV, 'секрет доступу до bucket бекапів'),
        ('BACKUP_ENCRYPTION_PASSPHRASE', ENV, 'пароль шифрування бекапів (gpg)'),
    ],
}

# Default values in .env templates (checked by the template completeness test).
PROD_TEMPLATE_VALUES = dict(
    ANTISPAM_MODE='hard', PAYMENTS_ENABLED='false', C2C_ENABLED='false', C2C_PUBLIC_POSTING_ENABLED='false',
    DEBUG='false', TURNSTILE_SECRET_KEY='', LIQPAY_SANDBOX='false', PAYMENTS_LEGACY_CHECKOUT_ENABLED='false',
)
DEV_TEMPLATE_VALUES = dict(ANTISPAM_MODE='soft', C2C_ENABLED='true', PAYMENTS_ENABLED='false')

# Modules frozen in WAVE-1: settings flag -> variable name (2.8, 3.2a, Q7).
FROZEN_MODULE_FLAGS = (
    'LOTS_ENABLED', 'B2B_ENABLED', 'DEALERS_ENABLED', 'SHIPMENTS_ENABLED', 'VIN_REPORTS_ENABLED',
    'LEGACY_CARS_API_ENABLED',
)

# A fresh backup marker older than this is a warning (the backup service healthcheck uses the same 26 hours).
BACKUP_STALE_HOURS = 26
# Metrics 8.7 with no records for longer than this is a warning that writing the counters does not work.
METRICS_STALE_DAYS = 3

# Integrations that may be "off" at launch (analytics is off until its IDs are set; payments and frozen
# modules follow their own flags). Other unconfigured ones are warnings.
OPTIONAL_PROVIDERS = {'ga4', 'posthog', 'cloudflare_analytics'}


@dataclass
class Finding:
    level: str
    text: str


LOCAL_HOSTS = ('localhost', '127.0.0.1', '0.0.0.0', 'backend')  # noqa: S104 - a host name to compare with, nothing listens on it


def _value(name: str, source: str) -> str:
    if source == ENV:
        return str(os.environ.get(name, '') or '').strip()
    raw = getattr(settings, name, '')
    if isinstance(raw, (list, tuple)):
        raw = ','.join(str(x) for x in raw)
    return str(raw or '').strip()


def _is_filled(name: str, value: str) -> bool:
    if name == 'DEFAULT_FROM_EMAIL':
        value = parseaddr(value)[1]  # "Name <address>" is the usual form, not a placeholder
    if is_placeholder(value) or '<' in value or '>' in value:
        return False
    if name == 'SECRET_KEY':
        low = value.lower()
        return len(value) >= MIN_PROD_KEY_LENGTH and not any(m.lower() in low for m in PLACEHOLDER_MARKERS)
    return True


def required_var_names() -> list:
    return [name for items in REQUIRED_VARS.values() for name, _src, _hint in items]


def _flag(name: str) -> bool:
    return bool(getattr(settings, name, False))


# ─── Checks ──────────────────────────────────────────────────────────────────

def check_required_vars() -> list:
    findings = []
    for group, items in REQUIRED_VARS.items():
        for name, source, hint in items:
            value = _value(name, source)
            if name == 'ALLOWED_HOSTS' and not settings.DEBUG:
                hosts = [h for h in value.split(',') if h]
                if hosts and all(h.lstrip('.') in LOCAL_HOSTS for h in hosts):
                    findings.append(Finding(ERROR, f'{name}: лише localhost-хости, потрібен домен сайту ({group})'))
                    continue
            if name == 'SITE_URL' and value and not settings.DEBUG:
                parsed = urlparse(value)
                if parsed.scheme != 'https' or (parsed.hostname or 'localhost') in LOCAL_HOSTS:
                    findings.append(Finding(ERROR, f'{name}: потрібна адреса https://домен ({group})'))
                    continue
            if name == 'BACKUP_HEARTBEAT_URL' and _is_filled(name, value):
                # The address may contain a secret token in the path: only the host goes into the output.
                parsed = urlparse(value)
                if parsed.scheme != 'https' or not parsed.hostname:
                    findings.append(Finding(ERROR, f'{name}: потрібна адреса https://... ({group})'))
                else:
                    findings.append(Finding(OK, f'{name}: задано (хост {parsed.hostname})'))
                continue
            if _is_filled(name, value):
                findings.append(Finding(OK, f'{name}: задано'))
            elif value:
                findings.append(Finding(ERROR, f'{name}: заглушка або слабке значення - {hint} ({group})'))
            else:
                findings.append(Finding(ERROR, f'{name}: не задано - {hint} ({group})'))
    return findings


def check_ssr_access() -> list:
    """Next renders pages by calling Django at http://backend:8000 (INTERNAL_API_URL, docker-compose.yml).

    Such a call has Host `backend` and no X-Forwarded-Proto: it gets 400 without the host in ALLOWED_HOSTS
    and 301 to https://backend:8000 with a redirect in Django. Either way pages are rendered without data.
    """
    findings = []
    if not settings.DEBUG and not validate_host('backend', settings.ALLOWED_HOSTS):
        findings.append(Finding(ERROR, 'ALLOWED_HOSTS: немає backend - серверний рендер Next отримає 400, '
                                       'сторінки будуть без даних; додайте backend до списку'))
    # With TLS_MODE set Django redirects only when SECURE_SSL_REDIRECT is given explicitly.
    mode = os.environ.get('TLS_MODE', '').strip().lower()
    if mode and settings.SECURE_SSL_REDIRECT:
        findings.append(Finding(ERROR, f'SECURE_SSL_REDIRECT=true при TLS_MODE={mode}: серверний рендер Next '
                                       'отримає 301 на https://backend:8000; приберіть SECURE_SSL_REDIRECT з .env'))
    return findings


def check_flags() -> list:
    """WAVE-1 flags: payments and public posting are closed, frozen modules are off, anti-spam is strict."""
    findings = []
    prod = not settings.DEBUG
    if settings.DEBUG:
        findings.append(Finding(WARNING, 'DEBUG=true: режим розробки, прод-перевірки прапорців пом\'якшено'))
    posting = c2c_public_posting_in_environment()
    if posting and prod:
        findings.append(Finding(ERROR, 'C2C_PUBLIC_POSTING_ENABLED=true: публічна подача оголошень не повинна '
                                       'бути відкрита на ВОЛНІ-1 (режим «засів»: false)'))
    else:
        findings.append(Finding(OK, f'C2C_PUBLIC_POSTING_ENABLED={str(posting).lower()}'))
    if c2c_in_environment():
        findings.append(Finding(INFO, 'C2C_ENABLED=true: розділ видно (режим «засів»)'))
        if not getattr(settings, 'PHONE_VERIFICATION_REQUIRED', True):
            # 10.23 (F1): without phone confirmation a foreign number can be written into a listing
            level = ERROR if prod else WARNING
            findings.append(Finding(level, 'PHONE_VERIFICATION_REQUIRED=false при C2C_ENABLED=true: у оголошенні можна '
                                           'вказати чужий номер (знахідка F1, задача 10.23); верніть true'))
    else:
        findings.append(Finding(OK, 'C2C_ENABLED=false: розділ «Оголошення по Україні» вимкнено'))
    if payments_in_environment() and prod:
        findings.append(Finding(ERROR, 'PAYMENTS_ENABLED=true: платежі на ВОЛНІ-1 мають бути вимкнені '
                                       '(умови увімкнення - docs/LAUNCH_CHECKLIST.md)'))
    elif payments_in_environment():
        findings.append(Finding(WARNING, 'PAYMENTS_ENABLED=true (режим розробки)'))
    else:
        findings.append(Finding(OK, 'PAYMENTS_ENABLED=false'))
    if os.environ.get('E2E_SEED_ALLOWED', '').strip().lower() == 'true' and prod:
        findings.append(Finding(ERROR, 'E2E_SEED_ALLOWED=true: дозвіл e2e_seed і послаблення лімітів лише для e2e-стека, '
                                       'на сервері його треба прибрати з .env (задача 9.58)'))
    if getattr(settings, 'E2E_RELAX_THROTTLES_REQUESTED', False) and prod:
        findings.append(Finding(ERROR, 'E2E_RELAX_THROTTLES=true: прапорець послаблення лімітів лише для e2e-стека, '
                                       'на сервері його треба прибрати з .env (задача 9.58)'))
    elif getattr(settings, 'E2E_RELAX_THROTTLES_REQUESTED', False):
        findings.append(Finding(WARNING, 'E2E_RELAX_THROTTLES=true (режим розробки): ліміти послаблено'))
    if _flag('PAYMENTS_LEGACY_CHECKOUT_ENABLED') and prod:
        findings.append(Finding(ERROR, 'PAYMENTS_LEGACY_CHECKOUT_ENABLED=true: старий checkout (сума від клієнта) '
                                       'має бути закритий (знахідка F2, задача 1.15)'))
    if payments_in_environment() and prod and getattr(settings, 'LIQPAY_SANDBOX', False):
        findings.append(Finding(WARNING, 'LIQPAY_SANDBOX=true при увімкнених платежах: оплата йде тестовою карткою '
                                         '(для бойових ключів задайте LIQPAY_SANDBOX=false)'))
    if prod:
        from integrations.base import MODE_DEMO
        from payments.providers import LiqPayProvider
        provider = LiqPayProvider()
        res = provider.resolution()
        if res.configured and res.mode == MODE_DEMO and not provider._public_key().startswith('sandbox_'):
            findings.append(Finding(ERROR, 'LiqPay працює в режимі sandbox, але LIQPAY_PUBLIC_KEY не sandbox_-ключ: '
                                           'бойові ключі в тестовому режимі (задайте LIQPAY_SANDBOX=false / LIQPAY_MODE=real)'))
    for name in FROZEN_MODULE_FLAGS:
        if _flag(name):
            findings.append(Finding(WARNING, f'{name}=true: модуль заморожено на ВОЛНІ-1, тримайте false'))
    mode = str(getattr(settings, 'ANTISPAM_MODE', '') or '').strip().lower()
    if mode == 'hard':
        findings.append(Finding(OK, 'ANTISPAM_MODE=hard'))
    elif prod:
        findings.append(Finding(ERROR, f'ANTISPAM_MODE={mode or "(порожньо)"}: у проді має бути hard'))
    else:
        findings.append(Finding(INFO, f'ANTISPAM_MODE={mode} (режим розробки)'))
    return findings


def check_proxy_access() -> list:
    """What depends on the proxy in front of Django: the client address for limits and who may open /admin/."""
    if settings.DEBUG:
        return []
    findings = []
    proxies = getattr(settings, 'NUM_PROXIES_COUNT', 0)
    if proxies != 1:
        findings.append(Finding(ERROR, f'NUM_PROXIES={proxies}: за nginx із docker-compose (і з Cloudflare перед ним) '
                                       'має бути 1, інакше всі відвідувачі ділять один ліміт за IP або IP підроблюється; '
                                       'задайте NUM_PROXIES=1 у .env'))
    else:
        findings.append(Finding(OK, 'NUM_PROXIES=1'))
    if _value('ADMIN_ALLOWED_IPS', ENV).strip(' ,'):
        findings.append(Finding(OK, 'ADMIN_ALLOWED_IPS: задано'))
    elif settings.ADMIN_EMAIL_CODE_ENABLED:
        findings.append(Finding(OK, 'ADMIN_EMAIL_CODE_ENABLED=true: вхід в /admin/ підтверджується кодом із листа'))
    else:
        findings.append(Finding(ERROR, 'ADMIN_ALLOWED_IPS порожній: /admin/ відкрита всьому інтернету без другого '
                                       'фактора; задайте в .env ADMIN_EMAIL_CODE_ENABLED=true (код на email після '
                                       'пароля) або ADMIN_ALLOWED_IPS (статична IP чи адреса VPN, через кому) і '
                                       'виконайте docker compose up -d'))
    return findings


def check_captcha() -> list:
    findings = []
    provider = str(getattr(settings, 'CAPTCHA_PROVIDER', '') or '').strip().lower()
    secret = _value('TURNSTILE_SECRET_KEY', SETTINGS)
    if provider == 'off' and not settings.DEBUG:
        findings.append(Finding(ERROR, 'CAPTCHA_PROVIDER=off при DEBUG=false: захист форм вимкнено повністю'))
    elif provider == 'turnstile' and bool(secret) != bool(_value('TURNSTILE_SITE_KEY', SETTINGS)):
        # With one key of the pair the widget or the server check fails, and every form is refused.
        missing = 'TURNSTILE_SITE_KEY' if secret else 'TURNSTILE_SECRET_KEY'
        findings.append(Finding(ERROR, f'{missing} не задано, а другий ключ Turnstile є: заявки й реєстрація '
                                       'відхилятимуться; задайте обидва ключі або жодного'))
    elif provider != 'turnstile' or not secret:
        findings.append(Finding(
            WARNING, 'TURNSTILE_SECRET_KEY не задано або CAPTCHA_PROVIDER не turnstile: капча - тільки honeypot '
                     'і ліміт за IP (прийнятно на запуску, див. чек-лист)',
        ))
    else:
        findings.append(Finding(OK, 'Капча Turnstile: ключ задано'))
    return findings


def check_phone_log_salt() -> list:
    """4.5a (N-33): HMAC salt for a guest's IP. Without it a guest gets 503. The salt must not equal
SECRET_KEY: rotating the key would break the log.

    WAVE-1 mode: an empty salt with the section open is a warning (guests just get no phone, no leak);
    task 7.7b makes it an error for WAVE-2.
    """
    salt = str(getattr(settings, 'PHONE_LOG_IP_SALT', '') or '')
    if salt and salt == settings.SECRET_KEY:
        return [Finding(ERROR, 'PHONE_LOG_IP_SALT збігається з SECRET_KEY: задайте окрему випадкову сіль')]
    if not salt:
        level = WARNING if c2c_in_environment() else INFO
        return [Finding(level, 'PHONE_LOG_IP_SALT не задано: гостям телефон не показується (503), '
                               'згенеруйте сіль і додайте в .env')]
    return [Finding(OK, 'PHONE_LOG_IP_SALT: задано')]


def check_internal_ssr_key() -> list:
    """12.4: key of the Next.js server for the shared anonymous limit. Without it, all SSR traffic shares one counter.

    Empty is a warning (public pages may return 429 under load), shorter than the minimum is an error (the exemption
    is disabled and the value is weak). The value is never put into the message.
    """
    from core.throttles import MIN_INTERNAL_SSR_KEY_LENGTH
    key = _value('INTERNAL_SSR_KEY', SETTINGS)
    if settings.DEBUG:
        return [Finding(INFO, 'INTERNAL_SSR_KEY: перевірка пропущена (DEBUG=true)')]
    if not key:
        return [Finding(WARNING, 'INTERNAL_SSR_KEY не задано: усі SSR-запити Next ділять один анонімний ліміт (429 '
                                 'живим відвідувачам). Згенеруйте ключ, див. чек-лист')]
    if len(key) < MIN_INTERNAL_SSR_KEY_LENGTH:
        return [Finding(ERROR, f'INTERNAL_SSR_KEY коротший за {MIN_INTERNAL_SSR_KEY_LENGTH} символів: виключення з '
                               'ліміту не діє. Згенеруйте довший ключ')]
    findings = [Finding(OK, 'INTERNAL_SSR_KEY: задано')]
    # The frontend sends the key only to INTERNAL_API_URL; a public address (https or a dotted host) would leak it.
    internal_url = _value('INTERNAL_API_URL', ENV)
    if internal_url:
        parsed = urlparse(internal_url)
        if parsed.scheme == 'https' or '.' in (parsed.hostname or ''):
            findings.append(Finding(WARNING, 'INTERNAL_API_URL схожий на зовнішню адресу (https або хост із крапкою): '
                                             'ключ SSR піде назовні. Має бути внутрішня адреса docker-мережі '
                                             '(http://backend:8000)'))
    return findings


def check_integrations() -> list:
    """Integration statuses from the registry 3.1 (no DB and no network)."""
    from integrations.registry import get_statuses

    findings = []
    payments_on = payments_in_environment()
    for status in get_statuses(with_health=False):
        label = f'{status.title} ({status.key}): режим {status.mode_label}'
        if status.key in OPTIONAL_PROVIDERS:
            findings.append(Finding(INFO, f'{label}, {"налаштовано" if status.configured else "вимкнено"}'))
        elif status.key == 'liqpay' and not payments_on:
            findings.append(Finding(INFO, f'{label} - платежі вимкнено прапорцем PAYMENTS_ENABLED=false'))
        elif status.key in ('vin_report', 'opendatabot') and not _flag('VIN_REPORTS_ENABLED'):
            findings.append(Finding(INFO, f'{label} - модуль заморожено'))
        elif status.key == 'lots' and not _flag('LOTS_ENABLED'):
            findings.append(Finding(INFO, f'{label} - модуль лотів заморожено'))
        elif status.configured and status.mode != MODE_DEMO:
            findings.append(Finding(OK, f'{label}, налаштовано'))
        else:
            findings.append(Finding(WARNING, f'{label}, не налаштовано: {status.reason or "немає ключів"}'))
    return findings


def check_carvertical_url() -> list:
    if _value('CARVERTICAL_PARTNER_URL', SETTINGS):
        return [Finding(OK, 'CARVERTICAL_PARTNER_URL: задано')]
    return [Finding(WARNING, 'партнерське посилання carVertical не задано, блок не показується (CARVERTICAL_PARTNER_URL)')]


def check_site_settings() -> list:
    from site_settings.models import SiteSettings

    findings = []
    obj = SiteSettings.objects.filter(pk=1).first()  # load() creates a record - not here
    if obj is None:
        return [Finding(ERROR, 'Налаштування сайту (адмінка) ще не створені: реквізити, контакти, партнер, документи')]
    missing = [label for label, value in (
        ('правова форма', obj.owner_legal_form), ('юридична назва', obj.owner_legal_name),
        ('ЄДРПОУ/РНОКПП', obj.owner_code), ('адреса власника', obj.owner_address),
        ('email підтримки', obj.support_email), ('email для звернень щодо ПДн', obj.privacy_email),
        ('телефон', obj.phone),
    ) if not str(value or '').strip()]
    if missing:
        findings.append(Finding(ERROR, 'Налаштування сайту: не заповнено реквізити/контакти: ' + ', '.join(missing)))
    else:
        findings.append(Finding(OK, 'Налаштування сайту: реквізити й контакти заповнені'))
    if not (obj.partner_name or '').strip():
        findings.append(Finding(ERROR, 'назва партнера не заповнена: чекбокс згоди на передачу контактів неактивний, замість форми заявки відвідувач бачить запасний контакт'))
    else:
        findings.append(Finding(OK, 'Назва партнера задана'))
    if obj.deletion_outruns_email_undo:
        findings.append(Finding(ERROR, f'Налаштування сайту: період скасування видалення акаунта '
                                       f'({obj.account_deletion_grace_days} дн.) коротший за EMAIL_CHANGE_UNDO_DAYS '
                                       f'({settings.EMAIL_CHANGE_UNDO_DAYS} дн.): акаунт можуть стерти раніше, ніж '
                                       'попередня адреса його поверне. Збільште період в адмінці'))
    if not (obj.legal_docs_version or '').strip():
        findings.append(Finding(ERROR, 'версія юридичних документів не задана (Налаштування сайту -> Версія документів)'))
    else:
        findings.append(Finding(OK, f'Версія юридичних документів: {obj.legal_docs_version}'))
    if not obj.legal_docs_approved:
        findings.append(Finding(WARNING, 'юридичні документи не відмічені як перевірені юристом (на сторінках плашка «Шаблон»)'))
    if obj.data_retention_years is None:
        findings.append(Finding(WARNING, 'строк зберігання платіжних документів не заданий (чекає відповіді бухгалтера)'))
    return findings


def _active(qs, today):
    from django.db.models import Q

    return qs.filter(valid_from__lte=today).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today))


def check_tariffs() -> list:
    """Active tariffs exist (error if none); unconfirmed ones are a warning, and with PAYMENTS_ENABLED an error.

    Pricing tariffs use their own flags (`is_verified`, `CustomsCalcRule.confirmed_by_broker`);
    promotion tariffs use `payments.services.unconfirmed_tariffs()` (task 4.1).
    """
    from pricing.models import (
        AuctionFeeTier,
        AuctionFixedFee,
        BrokerServiceFee,
        CustomsCalcRule,
        CustomsExciseRate,
        EuToUaDeliveryRate,
        ExchangeRate,
        OceanFreightRate,
        PensionFundBracket,
        UaDeliveryRate,
        UsLandRoute,
    )

    today = timezone.localdate()
    required = (
        (AuctionFeeTier, 'аукціонні збори'), (AuctionFixedFee, 'фіксовані збори аукціону'),
        (UsLandRoute, 'доставка по США'), (OceanFreightRate, 'морський фрахт'),
        (EuToUaDeliveryRate, 'доставка ЄС-Україна'), (CustomsExciseRate, 'акциз'),
        (PensionFundBracket, 'пенсійний збір'),
    )
    optional = ((UaDeliveryRate, 'доставка по Україні'), (BrokerServiceFee, 'послуги брокера'),
                (CustomsCalcRule, 'правило розмитнення'))
    findings = []
    unconfirmed = []
    for model, title in required + optional:
        rows = _active(model.objects.all(), today)
        total = rows.count()
        if total == 0:
            level = ERROR if (model, title) in required else WARNING
            findings.append(Finding(level, f'Тарифи: немає активних записів «{title}» ({model.__name__}, адмінка «Тарифи»)'))
            continue
        findings.append(Finding(OK, f'Тарифи «{title}»: активних записів {total}'))
        if model is CustomsCalcRule:
            if rows.filter(confirmed_by_broker=False).exists():
                unconfirmed.append(f'{title} (не звірено з брокером)')
        elif rows.filter(is_verified=False).exists():
            unconfirmed.append(title)
    brackets = _active(PensionFundBracket.objects.all(), today)
    # The thresholds follow the living wage of 1 January, so each year needs its own rows.
    if brackets.exists() and not brackets.filter(valid_from__year__gte=today.year).exists():
        findings.append(Finding(
            WARNING, f'Тарифи: пороги пенсійного збору не заведені на {today.year} рік (165 і 290 прожиткових '
                     'мінімумів на 1 січня, адмінка «Тарифи»)'))
    if not ExchangeRate.objects.exists():
        findings.append(Finding(ERROR, 'Курси валют: немає жодного курсу (ExchangeRate)'))
    else:
        findings.append(Finding(OK, 'Курси валют: є'))
    if unconfirmed:
        level = ERROR if payments_in_environment() else WARNING
        findings.append(Finding(
            level, 'Тарифи не підтверджені власником/брокером, розрахунок лишається орієнтовним: ' + '; '.join(unconfirmed)))
    else:
        findings.append(Finding(OK, 'Усі активні тарифи підтверджені'))
    from payments.services import overlapping_tariffs, unconfirmed_tariffs

    promo = unconfirmed_tariffs()
    if promo:
        level = ERROR if payments_in_environment() else WARNING
        findings.append(Finding(
            level, 'Тарифи просування без «Підтвердити ціни» (адмінка «Тарифи просування»): ' + ', '.join(promo)))
    else:
        findings.append(Finding(OK, 'Тарифи просування: ціни підтверджені'))
    if overlapping := overlapping_tariffs():
        level = ERROR if payments_in_environment() else WARNING
        findings.append(Finding(level, 'Тарифи просування з перетином періодів (покупець бачить дві ціни однієї '
                                       'послуги; закрийте один датою «по» або вимкніть): ' + '; '.join(overlapping)))
    return findings


def check_roles() -> list:
    from users.models import CustomUser

    findings = []
    for role, title in ((CustomUser.Role.BROKER, 'брокер'), (CustomUser.Role.MODERATOR, 'модератор')):
        if CustomUser.objects.filter(role=role, is_active=True).exists():
            findings.append(Finding(OK, f'Є користувач з роллю {title}'))
        else:
            findings.append(Finding(WARNING, f'Немає користувача з роллю {title} (призначається в адмінці користувачів)'))
    return findings


def check_lead_notifications() -> list:
    from leads.models import LeadNotificationSettings

    row = LeadNotificationSettings.objects.filter(pk=1).first()
    chat = (row.telegram_chat_id if row else '') or _value('TELEGRAM_BROKER_CHAT_ID', SETTINGS)
    emails = (row.broker_emails if row else '') or _value('BROKER_NOTIFY_EMAIL', SETTINGS)
    findings = []
    if str(chat).strip():
        findings.append(Finding(OK, 'Telegram chat_id брокера для заявок: задано'))
    else:
        findings.append(Finding(ERROR, 'TELEGRAM_BROKER_CHAT_ID не задано (і порожньо в «Налаштування сповіщень про '
                                       'заявки»): заявки нікуди не прийдуть'))
    if row and row.backup_telegram_chat_id.strip():
        findings.append(Finding(OK, 'Запасний Telegram chat_id для заявок: задано'))
    else:
        findings.append(Finding(WARNING, 'Запасний Telegram chat_id не задано («Налаштування сповіщень про заявки»): '
                                         'якщо чат брокера недоступний, заявка піде лише листом'))
    if str(emails).strip():
        findings.append(Finding(OK, 'Резервний email брокера: задано'))
    else:
        findings.append(Finding(ERROR, 'Резервний email брокера не задано (BROKER_NOTIFY_EMAIL або «Налаштування '
                                       'сповіщень про заявки»): заявки без запасного каналу'))
    if not _lead_channel_works(row):
        findings.append(Finding(ERROR, 'Заявки нікуди не дійдуть: не працює ні Telegram (увімкнено в «Налаштуваннях '
                                       'сповіщень», chat_id, TELEGRAM_BOT_TOKEN, TELEGRAM_MODE не off), ні email '
                                       '(адреса брокера, SMTP, EMAIL_MODE не off)'))
    return findings


def _lead_channel_works(row) -> bool:
    """The same conditions as at delivery, but on the row already read: `get_solo` would create it."""
    from integrations.email import email_configured
    from leads.models import LeadNotificationSettings
    from leads.notify import broker_emails
    from telegram_bot.provider import telegram_configured

    cfg = row or LeadNotificationSettings()
    chat = (cfg.telegram_chat_id.strip() or cfg.backup_telegram_chat_id.strip()
            or _value('TELEGRAM_BROKER_CHAT_ID', SETTINGS))
    if cfg.telegram_enabled and chat and telegram_configured():
        return True
    return bool(broker_emails(cfg)) and email_configured()


def check_owner_alerts() -> list:
    """Where the owner hears about failed tasks, a full disk, stale backups, unanswered requests and lost payments."""
    if _value('FAILED_TASK_ALERT_CHAT_ID', SETTINGS).strip() or _value('FAILED_TASK_ALERT_EMAIL', SETTINGS).strip():
        return [Finding(OK, 'Канал сповіщень власника про збої: задано')]
    text = ('FAILED_TASK_ALERT_CHAT_ID і FAILED_TASK_ALERT_EMAIL порожні: про збої, заявки без відповіді, '
            'диск і бекапи ніхто не дізнається')
    if payments_in_environment():
        text += ', а також про оплати без увімкненої послуги'
    return [Finding(ERROR, text)]


def check_photo_mode() -> list:
    hosts = getattr(settings, 'LOT_PHOTO_ALLOWED_HOSTS', [])
    if hosts:
        return [Finding(WARNING, 'Режим фото лотів: on (LOT_PHOTO_ALLOWED_HOSTS задано); на запуску має бути off (Q8)')]
    return [Finding(OK, 'Режим фото лотів: off (LOT_PHOTO_ALLOWED_HOSTS порожній)')]


def check_backup_mark(now: datetime | None = None) -> list:
    """The `.last_success` marker lives in BACKUP_DIR on the host;
the backend container usually cannot see it."""
    directory = os.environ.get('BACKUP_DIR', '').strip()
    mark = Path(directory) / '.last_success' if directory else None
    if mark is None or not mark.is_file():
        return [Finding(INFO, 'Мітка останнього бекапу (.last_success) недоступна з цього контейнера: перевіряйте '
                              'на хості (`ls -l backups/.last_success`), тут перевірено лише змінні')]
    now = now or timezone.now()
    age = now - datetime.fromtimestamp(mark.stat().st_mtime, tz=now.tzinfo)
    if age > timedelta(hours=BACKUP_STALE_HOURS):
        return [Finding(WARNING, f'Останній успішний бекап старший за {BACKUP_STALE_HOURS} год')]
    return [Finding(OK, 'Останній успішний бекап свіжий')]


def check_metrics_and_tasks() -> list:
    from metrics.models import DailyMetric
    from task_ledger.models import FailedTask

    findings = []
    last = DailyMetric.objects.order_by('-date').values_list('date', flat=True).first()
    if last is None:
        findings.append(Finding(WARNING, 'Лічильники (8.7): записів ще немає, перевірте запис після першого візиту'))
    elif (timezone.localdate() - last).days > METRICS_STALE_DAYS:
        findings.append(Finding(WARNING, f'Лічильники (8.7): останній запис {last}, запис, схоже, не працює'))
    else:
        findings.append(Finding(OK, f'Лічильники (8.7): останній запис {last}'))
    failed = FailedTask.objects.count()
    findings.append(Finding(INFO, f'Невдалі Celery-завдання (8.9) у журналі: {failed}'))
    return findings


def check_seeding(threshold: int | None) -> list:
    """With C2C_ENABLED=true: are there enough listings in the section.
The threshold is an argument or C2C_SEED_THRESHOLD."""
    if not c2c_in_environment():
        return []
    from local_listings.models import LocalListing

    if threshold is None:
        raw = os.environ.get('C2C_SEED_THRESHOLD', '').strip()
        threshold = int(raw) if raw.isdigit() else None
    if threshold is None:
        return [Finding(INFO, 'Поріг «засіву» не задано (C2C_SEED_THRESHOLD або --seed-threshold): перевірку пропущено')]
    count = LocalListing.objects.filter(status=LocalListing.Status.ACTIVE).count()
    if count < threshold:
        return [Finding(WARNING, f'Розділ оголошень увімкнено, але активних оголошень {count} - менше порога засіву {threshold}')]
    return [Finding(OK, f'Активних оголошень {count} (поріг засіву {threshold})')]


def check_landing_content() -> list:
    from landings.models import ModelLandingPage
    from landings.services import thin_published_pages

    if not ModelLandingPage.objects.filter(is_published=True).exists():
        return [Finding(WARNING, 'Сторінки «Пригон [модель] з США»: немає жодної опублікованої, '
                                 'пошук не приведе на них клієнтів')]
    thin = thin_published_pages()
    if thin:
        return [Finding(WARNING, f'Тонкий контент на {len(thin)} опублікованих сторінках: '
                                 f'{", ".join(p.slug for p in thin)}')]
    return [Finding(OK, 'Усі опубліковані сторінки моделей мають достатньо унікального тексту')]


def check_site_content() -> list:
    """Pages a visitor would find empty or with a placeholder text (9.76)."""
    from content.models import FaqItem, ImportStep, has_draft_marker
    from site_settings.models import SiteSettings

    findings = []
    for model, page in ((ImportStep, 'етапи «Як працює пригон»'), (FaqItem, 'питання та відповіді (FAQ)')):
        if not model.objects.filter(is_active=True).exists():
            findings.append(Finding(WARNING, f'Контент: немає жодного активного запису - {page}'))
    about = SiteSettings.objects.filter(pk=1).values_list('about_text', flat=True).first() or ''
    if not about.strip():
        findings.append(Finding(WARNING, 'Контент: текст «Про нас» порожній, сторінки немає'))
    elif has_draft_marker(about) or 'демо' in about.lower():
        findings.append(Finding(WARNING, 'Контент: текст «Про нас» схожий на демонстраційний, замініть його справжнім'))
    return findings or [Finding(OK, 'Контент: етапи пригону, FAQ і «Про нас» заповнені')]


def run_checks(wave: int = 1, seed_threshold: int | None = None) -> list:
    """All checks of WAVE-1 mode. Read only."""
    if wave != 1:
        raise ValueError('режим 2 - задача 7.7b')
    findings = []
    for check in (
        check_required_vars, check_ssr_access, check_proxy_access, check_flags, check_captcha, check_phone_log_salt, check_internal_ssr_key, check_integrations,
        check_carvertical_url, check_site_settings, check_tariffs, check_roles, check_lead_notifications, check_owner_alerts,
        check_photo_mode,
        check_backup_mark, check_metrics_and_tasks, check_landing_content,
        check_site_content,
    ):
        findings.extend(check())
    findings.extend(check_seeding(seed_threshold))
    return findings
