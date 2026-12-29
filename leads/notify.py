"""Building the broker notification text and the in-app mailing. All guest values are escaped."""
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

from core.links import site_url
from notifications.models import Notification
from notifications.services import create_notification

from .models import ContactMethod, Lead, LeadNotificationSettings
from .services import journal_safe, lead_total_usd_full

logger = logging.getLogger(__name__)

TELEGRAM_LIMIT = 4096
DIRECT = 'пряме'
# Fields whose values are truncated when the limit is exceeded (the comment and the source first).
_GUEST_FIELDS = ('comment', 'source_details', 'utm_source', 'utm_medium', 'utm_campaign', 'utm_content',
                 'referrer', 'page_url', 'car', 'contact_handle', 'name', 'email')


# Fallback text if the template in the admin is cleared (the main one is in LeadNotificationSettings).
FALLBACK_TEMPLATE = '🆕 <b>Нова заявка #{id}</b>\n👤 {name}\n📞 {phone}\n🚗 {car}\n📍 Джерело: {source_details}\n💬 {comment}'


class MessageTooLong(Exception):
    """The template from the admin is itself longer than the Telegram limit."""


def tg_len(text: str) -> int:
    """Length in UTF-16 units, as Telegram counts it."""
    return len(text.encode('utf-16-le')) // 2


def broker_chat_id() -> str:
    return (LeadNotificationSettings.get_solo().telegram_chat_id.strip()
            or getattr(settings, 'TELEGRAM_BROKER_CHAT_ID', '').strip())


def backup_chat_id() -> str:
    """Fallback recipient (10.19): only from the admin, it is not in .env."""
    return LeadNotificationSettings.get_solo().backup_telegram_chat_id.strip()


def admin_url(lead: Lead) -> str:
    return site_url() + reverse('admin:leads_lead_change', args=[lead.pk])


def cabinet_url(lead: Lead) -> str:
    return f'{site_url()}/broker/leads/{lead.pk}'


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
    """Values without escaping. The guest's links are output as text, not <a>."""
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
    """
    Mark for a repeated lead (10.13): only the number of the first lead, no personal data. Empty for an
    ordinary lead.
"""
    if not lead.duplicate_of_id:
        return ''
    return f'🔁 Повтор заявки {lead.duplicate_of.public_id}'


def client_wishes(lead: Lead, city: str) -> list[str]:
    """Budget, wanted time and city, only what the client gave. Not placeholders: the template in the admin
    predates them."""
    lines = []
    if lead.budget_usd is not None:
        lines.append(f'💵 Бюджет: ${_money(lead.budget_usd)}')
    if lead.needed_when:
        lines.append(f'🗓 Коли потрібне авто: {lead.get_needed_when_display()}')
    if city:
        lines.append(f'📍 Місто: {_LINE_BREAKS.sub(" ", city)}')  # one line: it must not forge others
    return lines


def render_new_lead_text(lead: Lead, template: str) -> str:
    """Substitutes the escaped values. Fields are truncated BEFORE escaping, until the text fits the limit.
    An unknown placeholder gives an empty string. MessageTooLong if it does not fit even without the
    guest's fields."""
    template = template if template.strip() else FALLBACK_TEMPLATE
    raw = raw_context(lead)
    note = duplicate_note(lead)
    prefix = html.escape(note) + chr(10) if note else ''
    suffix = ''.join(chr(10) + html.escape(line) for line in client_wishes(lead, lead.city))
    caps = {k: 10 ** 6 for k in _GUEST_FIELDS}
    while True:
        text = prefix + _render(template, raw, caps) + suffix
        if tg_len(text) <= TELEGRAM_LIMIT:
            return text
        # Cut the fields in turn: the comment and the source first.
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


# Fallback mail texts if the templates in the admin are cleared (the main ones are the data-migration
# defaults).
FALLBACK_EMAIL_SUBJECT = 'Нова заявка {id}'
# A mail without personal data (9.56): the broker sees the client's contacts in the lead after logging in,
# not in the mail.
FALLBACK_EMAIL_BODY = (
    'Нова заявка {id}\n\nАвто: {car}\nПідсумок: ≈ ${total_usd_full} (з розмитненням, орієнтовно) / {total_uah} грн\n'
    'Спосіб звʼязку: {contact_method}\nДжерело: {source_details}\n\n'
    'Контакти клієнта — у заявці (потрібен вхід): {cabinet_url}\nЗаявка в адмінці: {admin_url}\n'
)
# Client fields that never go into the mail (even if the template in the admin asks for them).
EMAIL_PII_KEYS = ('name', 'phone', 'email', 'contact_handle', 'comment', 'referrer', 'page_url')
SUBJECT_MAX = 200
# CR, LF, VT, FF, Unicode line separators: they have no place in a subject (header injection).
_LINE_BREAKS = re.compile(r'[\r\n\x0b\x0c\x1c-\x1e\x85\u2028\u2029]+')


def broker_emails(cfg: LeadNotificationSettings | None = None) -> list[str]:
    """
    Addresses from the settings (one per line), otherwise BROKER_NOTIFY_EMAIL from .env. Invalid ones are
    dropped.
"""
    raw = (cfg or LeadNotificationSettings.get_solo()).broker_emails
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
    """
    Source without personal data: UTM tags, or only the referrer domain (the path and query may contain
    anything).
"""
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
    """
    Lead context for the broker mail (9.56): `raw_context` without client fields, source without path and
    query.
"""
    ctx = raw_context(lead)
    for key in EMAIL_PII_KEYS:
        ctx[key] = ''
    ctx['source_details'] = _email_source(lead)
    # The client writes the auto-signature: line breaks in the body would give them their own lines in the mail
    # to the broker.
    ctx['car'] = _LINE_BREAKS.sub(' ', ctx['car'])
    return ctx


def render_new_lead_email(lead: Lead, cfg: LeadNotificationSettings) -> tuple[str, str]:
    """Subject and text of the broker mail. The mail is plain text: values are inserted as they are, without
html.escape.
    An unknown placeholder gives an empty string; line breaks in the subject are replaced with a space.
    The name, phone, email, messenger contact and the client's comment do not go into the mail (9.56)."""
    raw = defaultdict(str, email_context(lead))
    subject_tpl = cfg.email_subject_template if cfg.email_subject_template.strip() else FALLBACK_EMAIL_SUBJECT
    body_tpl = cfg.email_body_template if cfg.email_body_template.strip() else FALLBACK_EMAIL_BODY
    subject = _LINE_BREAKS.sub(' ', subject_tpl.format_map(raw)).strip()
    body = body_tpl.format_map(raw)
    # The city is free text: in the mail it must not carry a phone number or an address (9.56).
    wishes = client_wishes(lead, journal_safe(lead.city) if lead.city else '')
    if wishes:
        body = body.rstrip(chr(10)) + chr(10) * 2 + chr(10).join(wishes) + chr(10)
    note = duplicate_note(lead)
    if note:
        subject = f'{note}: {subject}'
        body = note + chr(10) + chr(10) + body
    return subject[:SUBJECT_MAX], body


def email_channel_configured() -> bool:
    """There is an address and working mail sending (otherwise the channel is «не налаштовано»)."""
    from integrations.email import email_configured
    return bool(broker_emails()) and email_configured()


def telegram_channel_configured() -> bool:
    from telegram_bot.provider import telegram_configured
    return bool(LeadNotificationSettings.get_solo().telegram_enabled and broker_chat_id()
                and telegram_configured())


def admin_recipient_ids() -> list[int]:
    """Administrators: role admin with staff access, and superusers (as User.is_admin_role)."""
    return list(get_user_model().objects.filter(is_active=True).filter(
        Q(is_superuser=True) | Q(role='admin', is_staff=True)).values_list('pk', flat=True))


def alert_admins_undelivered(lead: Lead) -> int:
    """One in-app notification to each admin. The body has no personal data: only the lead number."""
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
    """
    One combined text to the owner: lead numbers and a link to the list. Name, phone, email, comment —
    never.
"""
    ids = ', '.join(lead.public_id for lead in leads)
    return (f'⚠ AUTOforYOU: не доставлено брокеру заявок: {len(leads)} ({ids}). Telegram і email не спрацювали '
            f'після всіх спроб.\nСписок в адмінці: {unanswered_list_url()}')


def alert_owner_undelivered(leads: list[Lead]) -> bool:
    """
    One combined alert to the owner in FAILED_TASK_ALERT_CHAT_ID / _EMAIL. Does not raise; False — not
    delivered.
"""
    ids = [lead.pk for lead in leads]
    if not owner_channel_configured():
        logger.warning('lead.undelivered lead_ids=%s: owner alert channel is not configured', ids)
        return False
    from core.tasks import _send_failed_task_alert  # import inside: no cycles
    try:
        delivered = _send_failed_task_alert(build_owner_undelivered_text(leads), OWNER_UNDELIVERED_SUBJECT, sync=True)
    except Exception as exc:
        logger.warning('lead.undelivered lead_ids=%s: alert to the owner not sent (%s)', ids, type(exc).__name__)
        return False
    if not delivered:
        logger.warning('lead.undelivered lead_ids=%s: alert to the owner was not delivered, will retry', ids)
    return delivered


OWNER_BACKUP_SUBJECT = 'AUTOforYOU: заявка пішла в запасний чат'
BACKUP_ALERT_KEY = 'leads:backup_used_alert'


def alert_owner_backup_used(lead: Lead, reason: str) -> bool:
    """10.19: the main chat did not accept the lead, so it went to the backup — one alert to the owner per
window (not per lead).
    Text without personal data: only public_id and the error code. Does not raise."""
    if not owner_channel_configured():
        return False
    from django.core.cache import cache

    from core.tasks import _send_failed_task_alert  # import inside: no cycles
    cooldown = int(settings.LEAD_UNANSWERED_ALERT_COOLDOWN_MINUTES) * 60
    try:
        if not cache.add(BACKUP_ALERT_KEY, 1, timeout=cooldown):
            return False
    except Exception:  # Redis unavailable: better to repeat the alert than to stay silent
        logger.warning('lead.backup: cache unavailable, no deduplication')
    text = (f'⚠ AUTOforYOU: основний Telegram-чат брокера не прийняв заявку {lead.public_id} ({reason}), '
            f'вона пішла в запасний чат. Перевірте основний chat_id.\nСписок в адмінці: {unanswered_list_url()}')
    try:
        delivered = _send_failed_task_alert(text, OWNER_BACKUP_SUBJECT, sync=True)
    except Exception as exc:
        logger.warning('lead.backup lead_id=%s: alert to the owner not sent (%s)', lead.pk, type(exc).__name__)
        delivered = False
    if not delivered:
        try:
            cache.delete(BACKUP_ALERT_KEY)
        except Exception:
            logger.warning('lead.backup: cache unavailable')
    return delivered


OWNER_CHANNEL_SUBJECT = 'AUTOforYOU: канал заявок не працює'
OWNER_CHANNEL_PROBLEMS = {
    'telegram_failed': 'Telegram не прийняв заявку {id}, брокер отримав лише лист. Перевірте токен бота й chat_id.',
    'no_channel': 'заявку {id} не надіслано нікуди: і Telegram, і email не налаштовані або вимкнені.',
}


def alert_owner_lead_channel(lead: Lead, problem: str) -> bool:
    """One alert per problem and pause, not per lead. No personal data: only public_id. Does not raise."""
    from core.tasks import send_owner_alert_once  # import inside: no cycles

    text = (f'⚠ AUTOforYOU: {OWNER_CHANNEL_PROBLEMS[problem].format(id=lead.public_id)}\n'
            f'Список в адмінці: {unanswered_list_url()}')
    return send_owner_alert_once(f'leads:channel_alert:{problem}', text, OWNER_CHANNEL_SUBJECT,
                                 int(settings.LEAD_UNANSWERED_ALERT_COOLDOWN_MINUTES) * 60)


BROKER_REMINDER_SUBJECT = 'AUTOforYOU: заявки без відповіді'


def remind_broker_unanswered(leads: list[Lead]) -> bool:
    """One combined reminder on the channel of the lead notice: Telegram (main chat, then the backup), else
    the mail. Only request codes and cabinet links. Does not raise; False: not delivered."""
    from integrations.email import send_email
    from telegram_bot import sender
    from telegram_bot.provider import telegram_configured

    lines = [f'⏰ Заявки без відповіді понад {settings.LEAD_UNANSWERED_WARN_HOURS} год:']
    lines += [f'{lead.public_id}: {cabinet_url(lead)}' for lead in leads]
    text = '\n'.join(lines)
    if LeadNotificationSettings.get_solo().telegram_enabled and telegram_configured():
        for chat_id in filter(None, (broker_chat_id(), backup_chat_id())):
            try:
                if sender.send_message(chat_id, text, parse_mode=None, demo_body='unanswered leads').ok:
                    return True
            except Exception as exc:  # the exception text may contain chat_id
                logger.warning('lead.reminder: Telegram not delivered (%s)', type(exc).__name__)
    delivered = False
    for address in broker_emails():
        delivered |= bool(send_email(address, BROKER_REMINDER_SUBJECT, text, sync=True).get('queued'))
    return delivered


def unanswered_list_url() -> str:
    return site_url() + reverse('admin:leads_lead_changelist')


def build_owner_unanswered_text(warn_count: int, critical_count: int) -> str:
    """Text to the owner: two numbers and a link to the leads list. No lead ids and no personal data."""
    return (f'⚠ AUTOforYOU: заявок без відповіді брокера понад {settings.LEAD_UNANSWERED_WARN_HOURS} год: '
            f'{warn_count}, понад {settings.LEAD_UNANSWERED_CRITICAL_HOURS} год: {critical_count}.\n'
            f'Список в адмінці: {unanswered_list_url()}')
