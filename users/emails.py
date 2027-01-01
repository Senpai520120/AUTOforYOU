"""Emails to the user (task 1.6). Texts are in users/templates/users/email/*.txt.

The sender is settings.DEFAULT_FROM_EMAIL. A sending error is logged and does not fail the caller.
Delivery goes through the mail adapter `integrations.email.send_email` (3.4a): the `EMAIL_MODE` mode, the
Celery queue.
"""
import logging

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from core.links import site_url
from integrations.email import send_email
from site_settings.models import SiteSettings

from .tokens import email_verification_token

logger = logging.getLogger(__name__)


def build_verification_url(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token.make_token(user)
    return f'{site_url()}/verify-email?uid={uid}&token={token}'


def _send(user, subject, template, context, kind, to=None, direct=False):
    if not site_url():
        logger.warning('SITE_URL is not set: email %s not sent', kind)
        return False
    recipient = to or (user and user.email)
    if not recipient:  # an account without an address (9.94)
        return False
    body = render_to_string(template, context)
    # The address and links do not go into the log. If mail is not configured or the queue is unavailable, the
    # caller does not fail.
    result = send_email(recipient, subject, body, sync=direct, raise_errors=direct)
    if not result['queued']:
        logger.warning('Email %s not queued (configured=%s)', kind, result['configured'])
    return result['queued']


def send_verification_email(user):
    if not site_url():
        logger.warning('SITE_URL is not set: verify_email email not sent')
        return False
    return _send(
        user, 'AUTOforYOU: підтвердіть email', 'users/email/verify_email.txt',
        {'url': build_verification_url(user), 'ttl_hours': settings.EMAIL_VERIFY_TTL_HOURS},
        'verify_email',
    )


def build_password_reset_url(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return f'{site_url()}/password-reset/confirm?uid={uid}&token={token}'


def send_password_reset_email(user, direct=False):
    if not site_url():
        logger.warning('SITE_URL is not set: password_reset email not sent')
        return False
    return _send(
        user, 'AUTOforYOU: скидання пароля', 'users/email/password_reset.txt',
        {'url': build_password_reset_url(user), 'ttl_minutes': max(1, settings.PASSWORD_RESET_TIMEOUT // 60)},
        'password_reset', direct=direct,
    )


def send_already_registered_email(user):
    return _send(
        user, 'AUTOforYOU: у вас вже є акаунт', 'users/email/already_registered.txt',
        {'login_url': f'{site_url()}/login', 'reset_url': f'{site_url()}/password-reset'},
        'already_registered',
    )


def send_account_deletion_scheduled_email(user, due_at):
    """Task 1.8: email about a deletion request with a link to cancel (the "My data" section)."""
    return _send(
        user, 'AUTOforYOU: видалення акаунту заплановано', 'users/email/account_deletion_scheduled.txt',
        {'due_date': timezone.localtime(due_at).strftime('%d.%m.%Y'), 'cancel_url': f'{site_url()}/me/data'},
        'account_deletion_scheduled',
    )


def send_account_deleted_email(email):
    """Task 1.8: email after anonymization. The address is passed separately — the account no longer has it."""
    return _send(None, 'AUTOforYOU: акаунт видалено', 'users/email/account_deleted.txt', {}, 'account_deleted', to=email)


def mask_email(email):
    local, _, domain = email.partition('@')
    return f'{local[:1]}***@{domain}'


def send_email_change_confirmation(new_email, token, *, new_password_needed=False, first_email=False):
    """9.15: the link that applies the change, sent to the new address only."""
    subject = 'AUTOforYOU: підтвердіть email' if first_email else 'AUTOforYOU: підтвердіть новий email'
    return _send(
        None, subject, 'users/email/email_change_confirm.txt',
        {'url': f'{site_url()}/email-change/confirm?token={token}', 'ttl_minutes': settings.EMAIL_CHANGE_TTL_MINUTES,
         'first_email': first_email, 'new_password_needed': new_password_needed,
         'reset_url': f'{site_url()}/password-reset'},
        'email_change_confirm', to=new_email,
    )


def send_email_change_notice(user, new_email, token):
    """9.15: tells the current address about the request and lets it cancel."""
    return _send(
        user, 'AUTOforYOU: запит на зміну email', 'users/email/email_change_notice.txt',
        {'url': f'{site_url()}/email-change/cancel?token={token}', 'new_email': mask_email(new_email),
         'ttl_minutes': settings.EMAIL_CHANGE_TTL_MINUTES, 'reset_url': f'{site_url()}/password-reset'},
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
        {'url': token and f'{site_url()}/email-change/undo?token={token}', 'new_email': mask_email(new_email),
         'undo_days': settings.EMAIL_CHANGE_UNDO_DAYS, 'contacts': _support_contacts()},
        'email_changed', to=old_email,
    )


def send_sign_in_method_notice(user, provider_label, *, connected):
    """9.68: the owner learns about every new or removed way into the account."""
    return _send(
        user, 'AUTOforYOU: спосіб входу ' + ('підключено' if connected else 'відключено'),
        'users/email/sign_in_method.txt',
        {'provider': provider_label, 'connected': connected, 'security_url': f'{site_url()}/me/security',
         'reset_url': f'{site_url()}/password-reset', 'contacts': _support_contacts()},
        'sign_in_method',
    )


def send_telegram_linked_notice(user, *, replaced):
    """The owner learns that a chat now gets the notices of the account and can act in it."""
    return _send(
        user, 'AUTOforYOU: Telegram ' + ('змінено' if replaced else 'прив\'язано'), 'users/email/telegram_linked.txt',
        {'replaced': replaced, 'telegram_url': f'{site_url()}/me/telegram',
         'security_url': f'{site_url()}/me/security', 'reset_url': f'{site_url()}/password-reset',
         'contacts': _support_contacts()},
        'telegram_linked',
    )


def send_telegram_unlinked_notice(user, *, bot_blocked=False, phone_hidden=False):
    """Somebody with an open session could unlink the owner's chat and link their own one.

    `bot_blocked`: the chat was unlinked because it refuses the bot; `phone_hidden`: it had confirmed the
    phone of the ads.
    """
    return _send(
        user, 'AUTOforYOU: Telegram відв\'язано', 'users/email/telegram_unlinked.txt',
        {'bot_blocked': bot_blocked, 'phone_hidden': phone_hidden, 'telegram_url': f'{site_url()}/me/telegram',
         'security_url': f'{site_url()}/me/security', 'reset_url': f'{site_url()}/password-reset',
         'contacts': _support_contacts()},
        'telegram_unlinked',
    )


def send_sign_in_methods_removed(user, providers, *, reason, chat_unlinked):
    """9.68: a new password or new rights removed the external ways into the account."""
    return _send(
        user, 'AUTOforYOU: ' + ('способи входу відключено' if providers else 'Telegram відв\'язано'),
        'users/email/sign_in_methods_removed.txt',
        {'providers': providers, 'reason': reason, 'chat_unlinked': chat_unlinked,
         'security_url': f'{site_url()}/me/security', 'contacts': _support_contacts()},
        'sign_in_methods_removed',
    )


def send_email_restored_notice(replaced_email):
    """9.15: tells the address an undo has replaced that the account went back to the previous one."""
    return _send(
        None, 'AUTOforYOU: email акаунту повернуто', 'users/email/email_restored.txt',
        {'contacts': _support_contacts()}, 'email_restored', to=replaced_email,
    )
