"""Сборка текста уведомления брокеру и in-app рассылка. Все значения от гостя экранируются."""
import html
import logging
import re
from collections import defaultdict
from decimal import Decimal
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Q
from django.urls import reverse

from notifications.models import Notification
from notifications.services import create_notification

from .models import ContactMethod, Lead, LeadNotificationSettings
from .services import lead_total_usd_full

logger = logging.getLogger(__name__)

TELEGRAM_LIMIT = 4096
DIRECT = 'пряме'
# Поля, значения которых обрезаются при превышении лимита (комментарий и источник - первыми).
_GUEST_FIELDS = ('comment', 'source_details', 'utm_source', 'utm_medium', 'utm_campaign', 'utm_content',
                 'referrer', 'page_url', 'car', 'contact_handle', 'name', 'email')


# Запасной текст, если шаблон в админке очищен (основной - в LeadNotificationSettings).
FALLBACK_TEMPLATE = '🆕 <b>Нова заявка #{id}</b>\n👤 {name}\n📞 {phone}\n🚗 {car}\n📍 Джерело: {source_details}\n💬 {comment}'


class MessageTooLong(Exception):
    """Шаблон из админки сам длиннее лимита Telegram."""


def tg_len(text: str) -> int:
    """Длина в единицах UTF-16, как считает Telegram."""
    return len(text.encode('utf-16-le')) // 2


def broker_chat_id() -> str:
    return (LeadNotificationSettings.get_solo().telegram_chat_id.strip()
            or getattr(settings, 'TELEGRAM_BROKER_CHAT_ID', '').strip())


def backup_chat_id() -> str:
    """Запасной получатель (10.19): только из админки, в .env его нет."""
    return LeadNotificationSettings.get_solo().backup_telegram_chat_id.strip()


def admin_url(lead: Lead) -> str:
    return settings.SITE_URL.rstrip('/') + reverse('admin:leads_lead_change', args=[lead.pk])


def cabinet_url(lead: Lead) -> str:
    return f'{settings.SITE_URL.rstrip("/")}/broker/leads/{lead.pk}'


def _money(value) -> str:
    return f'{Decimal(value):,.0f}'.replace(',', ' ') if value is not None else '—'


def _car(lead: Lead) -> str:
    if lead.vehicle_label:
        return lead.vehicle_label
    inputs = (lead.calculation_snapshot or {}).get('inputs_snapshot') or {}
    parts = [str(inputs.get(k)) for k in ('make', 'model', 'year') if inputs.get(k)]
    return ' '.join(parts) or '—'


def _source_details(lead: Lead) -> str:
    utm = lead.utm or {}
    parts = [str(utm[k]) for k in ('source', 'medium', 'campaign') if utm.get(k)]
    if parts:
        return ' / '.join(parts)
    return lead.referrer or DIRECT


def raw_context(lead: Lead) -> dict[str, str]:
    """Значения без экранирования. Ссылки гостя выводятся текстом, не <a>."""
    utm = lead.utm or {}
    method = ContactMethod(lead.contact_method).label if lead.contact_method in ContactMethod.values else ''
    return {
        'id': lead.public_id, 'name': lead.name, 'phone': lead.phone, 'email': lead.email,
        'contact_method': method, 'contact_handle': lead.contact_handle,
        'car': _car(lead), 'total_usd': _money(lead.total_usd), 'total_usd_full': _money(lead_total_usd_full(lead)),
        'total_uah': _money(lead.total_uah),
        'source': lead.get_source_display(), 'source_details': _source_details(lead),
        'utm_source': str(utm.get('source', '')), 'utm_medium': str(utm.get('medium', '')),
        'utm_campaign': str(utm.get('campaign', '')), 'utm_content': str(utm.get('content', '')),
        'referrer': lead.referrer, 'page_url': lead.page_url, 'comment': lead.comment,
        'admin_url': admin_url(lead), 'cabinet_url': cabinet_url(lead),
    }


def _render(template: str, raw: dict[str, str], caps: dict[str, int]) -> str:
    safe = defaultdict(str)
    for key, value in raw.items():
        if key in caps:
            value = value[:caps[key]]
        safe[key] = html.escape(value)
    return template.format_map(safe)


def duplicate_note(lead: Lead) -> str:
    """Пометка для повтора заявки (10.13): только номер первой заявки, без ПДн. Для обычной заявки пусто."""
    if not lead.duplicate_of_id:
        return ''
    return f'🔁 Повтор заявки {lead.duplicate_of.public_id}'


def render_new_lead_text(lead: Lead, template: str) -> str:
    """Подставляет экранированные значения. Поля обрезаются ДО escape, пока текст не влезет в лимит.
    Неизвестный плейсхолдер даёт пустую строку. MessageTooLong, если не влезает и без полей гостя."""
    template = template if template.strip() else FALLBACK_TEMPLATE
    raw = raw_context(lead)
    note = duplicate_note(lead)
    prefix = html.escape(note) + chr(10) if note else ''
    caps = {k: 10 ** 6 for k in _GUEST_FIELDS}
    while True:
        text = prefix + _render(template, raw, caps)
        if tg_len(text) <= TELEGRAM_LIMIT:
            return text
        # Режем поля по очереди: сначала комментарий и источник.
        for key in _GUEST_FIELDS:
            current = min(caps[key], len(raw[key]))
            if current > 0:
                caps[key] = current // 2 if current > 40 else 0
                break
        else:
            raise MessageTooLong()


def notify_brokers_in_app(title: str, link: str, text: str = '') -> int:
    users = get_user_model().objects.filter(role='broker', is_active=True)
    count = 0
    for user_id in users.values_list('pk', flat=True):
        create_notification(user_id, Notification.Type.NEW_LEAD, title, text=text, link=link)
        count += 1
    return count


# Запасные тексты письма, если шаблоны в админке очищены (основные - дефолты data-миграции).
FALLBACK_EMAIL_SUBJECT = 'Нова заявка {id}'
# Письмо без ПДн (9.56): контакты клиента брокер видит в заявке после входа, а не в почте.
FALLBACK_EMAIL_BODY = (
    'Нова заявка {id}\n\nАвто: {car}\nПідсумок: ≈ ${total_usd_full} (з розмитненням, орієнтовно) / {total_uah} грн\n'
    'Спосіб звʼязку: {contact_method}\nДжерело: {source_details}\n\n'
    'Контакти клієнта — у заявці (потрібен вхід): {cabinet_url}\nЗаявка в адмінці: {admin_url}\n'
)
# Поля клиента, которые в письмо не попадают никогда (даже если шаблон в админке их просит).
EMAIL_PII_KEYS = ('name', 'phone', 'email', 'contact_handle', 'comment', 'referrer', 'page_url')
SUBJECT_MAX = 200
# CR, LF, VT, FF, разделители строк Unicode: в теме им не место (инъекция заголовков).
_LINE_BREAKS = re.compile(r'[\r\n\x0b\x0c\x1c-\x1e\x85\u2028\u2029]+')


def broker_emails() -> list[str]:
    """Адреса из настроек (по одному в строке), иначе BROKER_NOTIFY_EMAIL из .env. Невалидные отбрасываются."""
    raw = LeadNotificationSettings.get_solo().broker_emails
    if raw.strip():
        candidates = raw.splitlines()
    else:
        candidates = re.split(r'[\s,;]+', str(getattr(settings, 'BROKER_NOTIFY_EMAIL', '') or ''))
    result: list[str] = []
    for item in candidates:
        item = item.strip()
        if not item or item.lower() in {e.lower() for e in result}:
            continue
        try:
            validate_email(item)
        except ValidationError:
            continue
        result.append(item)
    return result


def _email_source(lead: Lead) -> str:
    """Источник без ПДн: UTM-метки или только домен referrer (путь и query могут содержать что угодно)."""
    utm = lead.utm or {}
    parts = [str(utm[k]) for k in ('source', 'medium', 'campaign') if utm.get(k)]
    if parts:
        return ' / '.join(parts)
    try:
        host = urlsplit(lead.referrer or '').hostname
    except ValueError:
        host = None
    return host or DIRECT


def email_context(lead: Lead) -> dict[str, str]:
    """Контекст письма брокеру (9.56): `raw_context` без полей клиента, источник без пути и query."""
    ctx = raw_context(lead)
    for key in EMAIL_PII_KEYS:
        ctx[key] = ''
    ctx['source_details'] = _email_source(lead)
    # Подпись авто пишет клиент: переводы строк в теле дали бы ему свои строки в письме брокеру.
    ctx['car'] = _LINE_BREAKS.sub(' ', ctx['car'])
    return ctx


def render_new_lead_email(lead: Lead, cfg: LeadNotificationSettings) -> tuple[str, str]:
    """Тема и текст письма брокеру. Письмо текстовое: значения вставляются как есть, без html.escape.
    Неизвестный плейсхолдер даёт пустую строку; переводы строк в теме заменяются пробелом.
    Имя, телефон, email, контакт в мессенджере, комментарий клиента в письмо не попадают (9.56)."""
    raw = defaultdict(str, email_context(lead))
    subject_tpl = cfg.email_subject_template if cfg.email_subject_template.strip() else FALLBACK_EMAIL_SUBJECT
    body_tpl = cfg.email_body_template if cfg.email_body_template.strip() else FALLBACK_EMAIL_BODY
    subject = _LINE_BREAKS.sub(' ', subject_tpl.format_map(raw)).strip()
    body = body_tpl.format_map(raw)
    note = duplicate_note(lead)
    if note:
        subject = f'{note}: {subject}'
        body = note + chr(10) + chr(10) + body
    return subject[:SUBJECT_MAX], body


def email_channel_configured() -> bool:
    """Есть адрес и рабочая отправка писем (иначе канал «не налаштовано»)."""
    from integrations.email import email_configured
    return bool(broker_emails()) and email_configured()


def telegram_channel_configured() -> bool:
    from telegram_bot.provider import telegram_configured
    return bool(LeadNotificationSettings.get_solo().telegram_enabled and broker_chat_id()
                and telegram_configured())


def admin_recipient_ids() -> list[int]:
    """Администраторы: роль admin со staff-доступом и суперпользователи (как User.is_admin_role)."""
    return list(get_user_model().objects.filter(is_active=True).filter(
        Q(is_superuser=True) | Q(role='admin', is_staff=True)).values_list('pk', flat=True))


def alert_admins_undelivered(lead: Lead) -> int:
    """Одно in-app уведомление каждому админу. Тело без ПДн: только номер заявки."""
    count = 0
    for user_id in admin_recipient_ids():
        create_notification(
            user_id, Notification.Type.LEAD_UNDELIVERED, f'Заявку {lead.public_id} не доставлено брокеру',
            text='Telegram і email не спрацювали після всіх спроб. Перевірте налаштування або надішліть повторно.',
            link=admin_url(lead))
        count += 1
    return count


OWNER_UNDELIVERED_SUBJECT = 'AUTOforYOU: заявку не доставлено брокеру'
OWNER_UNANSWERED_SUBJECT = 'AUTOforYOU: заявки без відповіді брокера'


def owner_channel_configured() -> bool:
    return bool(settings.FAILED_TASK_ALERT_CHAT_ID or settings.FAILED_TASK_ALERT_EMAIL)


def build_owner_undelivered_text(leads: list[Lead]) -> str:
    """Один сводный текст владельцу: номера заявок и ссылка на список. Имя, телефон, email, комментарий - никогда."""
    ids = ', '.join(lead.public_id for lead in leads)
    return (f'⚠ AUTOforYOU: не доставлено брокеру заявок: {len(leads)} ({ids}). Telegram і email не спрацювали '
            f'після всіх спроб.\nСписок в адмінці: {unanswered_list_url()}')


def alert_owner_undelivered(leads: list[Lead]) -> bool:
    """Один сводный алерт владельцу в FAILED_TASK_ALERT_CHAT_ID / _EMAIL. Не бросает исключений, False - не дошло."""
    ids = [lead.pk for lead in leads]
    if not owner_channel_configured():
        logger.warning('lead.undelivered lead_ids=%s: канал алерта владельцу не налаштовано', ids)
        return False
    from core.tasks import _send_failed_task_alert  # импорт внутри: без циклов
    try:
        delivered = _send_failed_task_alert(build_owner_undelivered_text(leads), OWNER_UNDELIVERED_SUBJECT, sync=True)
    except Exception as exc:
        logger.warning('lead.undelivered lead_ids=%s: алерт владельцу не відправлено (%s)', ids, type(exc).__name__)
        return False
    if not delivered:
        logger.warning('lead.undelivered lead_ids=%s: алерт владельцу не дійшов, буде повтор', ids)
    return delivered


OWNER_BACKUP_SUBJECT = 'AUTOforYOU: заявка пішла в запасний чат'
BACKUP_ALERT_KEY = 'leads:backup_used_alert'


def alert_owner_backup_used(lead: Lead, reason: str) -> bool:
    """10.19: основной чат не принял заявку, она ушла в запасной - владельцу один алерт на окно (не на каждую заявку).
    Текст без ПДн: только public_id и код ошибки. Не бросает исключений."""
    if not owner_channel_configured():
        return False
    from django.core.cache import cache

    from core.tasks import _send_failed_task_alert  # импорт внутри: без циклов
    cooldown = int(settings.LEAD_UNANSWERED_ALERT_COOLDOWN_MINUTES) * 60
    try:
        if not cache.add(BACKUP_ALERT_KEY, 1, timeout=cooldown):
            return False
    except Exception:  # Redis недоступен: лучше повторить алерт, чем промолчать
        logger.warning('lead.backup: кэш недоступен, дедупликации нет')
    text = (f'⚠ AUTOforYOU: основний Telegram-чат брокера не прийняв заявку {lead.public_id} ({reason}), '
            f'вона пішла в запасний чат. Перевірте основний chat_id.\nСписок в адмінці: {unanswered_list_url()}')
    try:
        delivered = _send_failed_task_alert(text, OWNER_BACKUP_SUBJECT, sync=True)
    except Exception as exc:
        logger.warning('lead.backup lead_id=%s: алерт владельцу не відправлено (%s)', lead.pk, type(exc).__name__)
        delivered = False
    if not delivered:
        try:
            cache.delete(BACKUP_ALERT_KEY)
        except Exception:
            logger.warning('lead.backup: кэш недоступен')
    return delivered


def unanswered_list_url() -> str:
    return settings.SITE_URL.rstrip('/') + reverse('admin:leads_lead_changelist')


def build_owner_unanswered_text(warn_count: int, critical_count: int) -> str:
    """Текст владельцу: два числа и ссылка на список заявок. Без id заявок и ПДн."""
    return (f'⚠ AUTOforYOU: заявок без відповіді брокера понад {settings.LEAD_UNANSWERED_WARN_HOURS} год: '
            f'{warn_count}, понад {settings.LEAD_UNANSWERED_CRITICAL_HOURS} год: {critical_count}.\n'
            f'Список в адмінці: {unanswered_list_url()}')
