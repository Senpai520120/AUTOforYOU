"""Письма пользователю (задача 1.6). Тексты - в users/templates/users/email/*.txt.

Отправитель - settings.DEFAULT_FROM_EMAIL. Ошибка отправки логируется и не валит вызывающего.
Доставка - через адаптер почты `integrations.email.send_email` (3.4a): режим `EMAIL_MODE`, очередь Celery.
"""
import logging

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from integrations.email import send_email
from site_settings.models import SiteSettings

from .tokens import email_verification_token

logger = logging.getLogger(__name__)


def _site_url():
    return (settings.SITE_URL or '').rstrip('/')


def build_verification_url(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token.make_token(user)
    return f'{_site_url()}/verify-email?uid={uid}&token={token}'


def _send(user, subject, template, context, kind, to=None, direct=False):
    if not _site_url():
        logger.warning('SITE_URL не задан: письмо %s не отправлено', kind)
        return False
    body = render_to_string(template, context)
    # Адрес и ссылки в лог не попадают. Почта не настроена или очередь недоступна - вызывающий не падает.
    result = send_email(to or user.email, subject, body, sync=direct, raise_errors=direct)
    if not result['queued']:
        logger.warning('Письмо %s не поставлено в очередь (configured=%s)', kind, result['configured'])
    return result['queued']


def send_verification_email(user):
    if not _site_url():
        logger.warning('SITE_URL не задан: письмо verify_email не отправлено')
        return False
    return _send(
        user, 'AUTOforYOU: підтвердіть email', 'users/email/verify_email.txt',
        {'url': build_verification_url(user), 'ttl_hours': settings.EMAIL_VERIFY_TTL_HOURS},
        'verify_email',
    )


def build_password_reset_url(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return f'{_site_url()}/password-reset/confirm?uid={uid}&token={token}'


def send_password_reset_email(user, direct=False):
    if not _site_url():
        logger.warning('SITE_URL не задан: письмо password_reset не отправлено')
        return False
    return _send(
        user, 'AUTOforYOU: скидання пароля', 'users/email/password_reset.txt',
        {'url': build_password_reset_url(user), 'ttl_minutes': max(1, settings.PASSWORD_RESET_TIMEOUT // 60)},
        'password_reset', direct=direct,
    )


def send_already_registered_email(user):
    return _send(
        user, 'AUTOforYOU: у вас вже є акаунт', 'users/email/already_registered.txt',
        {'login_url': f'{_site_url()}/login', 'reset_url': f'{_site_url()}/password-reset'},
        'already_registered',
    )


def send_account_deletion_scheduled_email(user, due_at):
    """Задача 1.8: письмо о запросе удаления со ссылкой на отмену (раздел «Мої дані»)."""
    return _send(
        user, 'AUTOforYOU: видалення акаунту заплановано', 'users/email/account_deletion_scheduled.txt',
        {'due_date': timezone.localtime(due_at).strftime('%d.%m.%Y'), 'cancel_url': f'{_site_url()}/me/data'},
        'account_deletion_scheduled',
    )


def send_account_deleted_email(email):
    """Задача 1.8: письмо после обезличивания. Адрес передаётся отдельно - в аккаунте его уже нет."""
    return _send(None, 'AUTOforYOU: акаунт видалено', 'users/email/account_deleted.txt', {}, 'account_deleted', to=email)


def mask_email(email):
    local, _, domain = email.partition('@')
    return f'{local[:1]}***@{domain}'


def send_email_change_confirmation(new_email, token, *, new_password_needed=False):
    """9.15: the link that applies the change, sent to the new address only."""
    return _send(
        None, 'AUTOforYOU: підтвердіть новий email', 'users/email/email_change_confirm.txt',
        {'url': f'{_site_url()}/email-change/confirm?token={token}', 'ttl_minutes': settings.EMAIL_CHANGE_TTL_MINUTES,
         'new_password_needed': new_password_needed, 'reset_url': f'{_site_url()}/password-reset'},
        'email_change_confirm', to=new_email,
    )


def send_email_change_notice(user, new_email, token):
    """9.15: tells the current address about the request and lets it cancel."""
    return _send(
        user, 'AUTOforYOU: запит на зміну email', 'users/email/email_change_notice.txt',
        {'url': f'{_site_url()}/email-change/cancel?token={token}', 'new_email': mask_email(new_email),
         'ttl_minutes': settings.EMAIL_CHANGE_TTL_MINUTES, 'reset_url': f'{_site_url()}/password-reset'},
        'email_change_notice',
    )


def _support_contacts():
    """Only what the owner has filled in the site settings."""
    site = SiteSettings.load()
    return [value for value in (site.support_email, site.phone) if value]


def send_email_changed_notice(old_email, new_email, token=None):
    """9.15: tells the previous address that the change happened; with a token, lets it take the account back."""
    return _send(
        None, 'AUTOforYOU: email акаунту змінено', 'users/email/email_changed.txt',
        {'url': token and f'{_site_url()}/email-change/undo?token={token}', 'new_email': mask_email(new_email),
         'undo_days': settings.EMAIL_CHANGE_UNDO_DAYS, 'contacts': _support_contacts()},
        'email_changed', to=old_email,
    )


def send_sign_in_method_notice(user, provider_label, *, connected):
    """9.68: the owner learns about every new or removed way into the account."""
    return _send(
        user, 'AUTOforYOU: спосіб входу ' + ('підключено' if connected else 'відключено'),
        'users/email/sign_in_method.txt',
        {'provider': provider_label, 'connected': connected, 'security_url': f'{_site_url()}/me/security',
         'reset_url': f'{_site_url()}/password-reset', 'contacts': _support_contacts()},
        'sign_in_method',
    )


def send_telegram_linked_notice(user, *, replaced):
    """The owner learns that a chat now gets the notices of the account and can act in it."""
    return _send(
        user, 'AUTOforYOU: Telegram ' + ('змінено' if replaced else 'прив\'язано'), 'users/email/telegram_linked.txt',
        {'replaced': replaced, 'telegram_url': f'{_site_url()}/me/telegram',
         'security_url': f'{_site_url()}/me/security', 'reset_url': f'{_site_url()}/password-reset',
         'contacts': _support_contacts()},
        'telegram_linked',
    )


def send_telegram_unlinked_notice(user):
    """Somebody with an open session could unlink the owner's chat and link their own one."""
    return _send(
        user, 'AUTOforYOU: Telegram відв\'язано', 'users/email/telegram_unlinked.txt',
        {'security_url': f'{_site_url()}/me/security', 'reset_url': f'{_site_url()}/password-reset',
         'contacts': _support_contacts()},
        'telegram_unlinked',
    )


def send_sign_in_methods_removed(user, providers, *, reason, chat_unlinked):
    """9.68: a new password or new rights removed the external ways into the account."""
    return _send(
        user, 'AUTOforYOU: ' + ('способи входу відключено' if providers else 'Telegram відв\'язано'),
        'users/email/sign_in_methods_removed.txt',
        {'providers': providers, 'reason': reason, 'chat_unlinked': chat_unlinked,
         'security_url': f'{_site_url()}/me/security', 'contacts': _support_contacts()},
        'sign_in_methods_removed',
    )


def send_email_restored_notice(replaced_email):
    """9.15: tells the address an undo has replaced that the account went back to the previous one."""
    return _send(
        None, 'AUTOforYOU: email акаунту повернуто', 'users/email/email_restored.txt',
        {'contacts': _support_contacts()}, 'email_restored', to=replaced_email,
    )
