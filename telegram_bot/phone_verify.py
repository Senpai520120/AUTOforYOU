"""Phone confirmation (task 4.10, part 1): the Telegram contact and an SMS stub.

The phone is confirmed only for a chat already linked to the account (one-time token 5.4), and only
by the sender's own contact: ``contact.user_id == from_user.id``. A forwarded card, someone else's
contact and a contact without ``user_id`` are rejected. The number is stored in E.164 and is unique among
confirmed ones (``CustomUser.verified_phone``); the profile field ``phone`` the user edits themselves and is
not
used for trust.
SMS is the "Growth" stage: ``SmsVerifier`` raises ``NotConfigured`` when ``SMS_VERIFY_ENABLED=false``.
"""
import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.phones import COUNTRIES, normalize_phone

OK, NOT_OWN, NOT_LINKED, TAKEN, BAD_PHONE, BAD_COUNTRY = 'ok', 'not_own', 'not_linked', 'taken', 'bad_phone', 'bad_country'

# 10.32: a banned account or one waiting for deletion neither links Telegram nor verifies a phone.
LINKABLE_ACCOUNT = {
    'is_active': True, 'is_banned': False, 'deleted_at__isnull': True, 'deletion_scheduled_at__isnull': True,
}


class NotConfigured(RuntimeError):
    pass


def normalize_e164(raw: str) -> str:
    """Telegram gives the full number with or without the plus. '' for a number the site does not accept."""
    digits = re.sub(r'\D', '', raw or '')
    try:
        return normalize_phone(f'+{digits}')
    except ValidationError:
        return ''


def mask_phone(phone: str) -> str:
    """For logs and replies: +380******67."""
    if len(phone) < 6:
        return '***'
    return f'{phone[:4]}{"*" * (len(phone) - 6)}{phone[-2:]}'


class PhoneVerifier:
    """Interface of the phone confirmation adapter."""

    def start(self, user):
        raise NotImplementedError

    def confirm(self, **kwargs) -> str:
        raise NotImplementedError


class TelegramContactVerifier(PhoneVerifier):
    """start - deep link of linking (TelegramLinkTokenView, 5.4); confirm - contact from the bot."""

    def confirm(self, *, telegram_id: int, contact_user_id, phone_number: str) -> str:
        from users.models import CustomUser
        from users.services import lift_expired_ban_of

        if not contact_user_id or int(contact_user_id) != int(telegram_id):
            return NOT_OWN
        phone = normalize_e164(phone_number)
        if not phone:
            # The countries are the same as in the phone field of the site.
            known = re.sub(r'\D', '', phone_number or '').startswith(tuple(COUNTRIES))
            return BAD_PHONE if known else BAD_COUNTRY
        lift_expired_ban_of(telegram_id=telegram_id)
        with transaction.atomic():
            user = CustomUser.objects.select_for_update().filter(
                telegram_id=telegram_id, **LINKABLE_ACCOUNT,
            ).first()
            if user is None:
                return NOT_LINKED
            if CustomUser.objects.filter(verified_phone=phone).exclude(pk=user.pk).exists():
                return TAKEN
            user.verified_phone = phone
            user.phone_verified_at = timezone.now()
            try:
                with transaction.atomic():
                    user.save(update_fields=['verified_phone', 'phone_verified_at'])
            except IntegrityError:  # race: the same number was confirmed in parallel on another account
                return TAKEN
        return OK


class SmsVerifier(PhoneVerifier):
    """Stub until the "Growth" stage: no real SMS provider is connected."""

    def _check(self):
        if not getattr(settings, 'SMS_VERIFY_ENABLED', False):
            raise NotConfigured('SMS-підтвердження вимкнено (SMS_VERIFY_ENABLED=false).')
        raise NotConfigured('SMS-провайдер не підключено (етап «Ріст»).')

    def start(self, user):
        self._check()

    def confirm(self, **kwargs) -> str:
        self._check()
