"""Письма владельцу объявления (4.3a, G2.5).

TODO: замінить 4.9 (send_user_email, відписка) - после 4.9 этот модуль удалить, вызывать
`notifications.email.send_user_email(user, kind=..., ...)`: он сам не шлёт отписавшимся и добавляет
ссылку отписки и List-Unsubscribe. Пока отписки нет, письмо шлётся только подтверждённому адресу.
"""
import logging

from integrations.email import send_email

logger = logging.getLogger(__name__)


def send_listing_email(user, kind: str, subject: str, body: str) -> bool:
    """True - письмо поставлено в очередь. Не шлёт без подтверждённого email.

    SMTP не настроен: письма нет, в лог идёт предупреждение без адреса и текста (остальные каналы работают).
    Ошибка отправки пробрасывается вызывающему (он решает, ставить ли флаг напоминания).
    """
    if not getattr(user, 'is_email_verified', False) or not (user.email or '').strip():
        return False
    result = send_email(user.email, subject, body, sync=False)
    if not result.get('configured'):
        logger.warning('listing email skipped: kind=%s user=%s reason=not_configured', kind, user.pk)
        return False
    if result.get('error'):
        raise RuntimeError(f'listing email failed: {result["error"]}')
    return bool(result.get('queued'))
