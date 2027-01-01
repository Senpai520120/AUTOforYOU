"""
Dealer application service.

Business rules:
- You cannot submit a new application while one is pending.
- Approval: user.is_verified_dealer=True, role='dealer'.
- The decision on an application: email (dev: console backend), a notification on the site and in Telegram.
"""
import logging
import re
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from core.links import site_url
from integrations.email import send_email
from notifications.models import Notification
from notifications.services import notify

from .consents import record_consents
from .models import (
    ConsentDocument,
    ConsentMethod,
    CustomUser,
    DealerApplication,
    UserSession,
    default_account_types,
)


class DuplicatePendingError(Exception):
    pass


class PrivilegedApplicantError(Exception):
    """The applicant holds a role: approval would replace it, or add dealer rights to it unnoticed."""


def apply_for_dealer(user, company_name, full_name, contact_phone, documents=''):
    """
    Creates a pending application. Raises DuplicatePendingError if a pending one exists.

    The consent timestamp is set here: an application without consent must not be accepted,
    and the serializer will not pass it without agreed_to_processing=True.
    """
    duplicate = DuplicatePendingError('У вас уже є заявка на розгляді.')
    if DealerApplication.objects.filter(user=user, status=DealerApplication.Status.PENDING).exists():
        raise duplicate
    try:
        # IntegrityError is caught outside atomic: inside it the transaction on Postgres is already broken.
        with transaction.atomic():
            application = DealerApplication.objects.create(
                user=user,
                company_name=company_name,
                full_name=full_name,
                contact_phone=contact_phone,
                documents=documents,
                status=DealerApplication.Status.PENDING,
                agreed_to_processing_at=timezone.now(),
            )
            record_consents(
                user, [ConsentDocument.DEALER_PROCESSING, ConsentDocument.AGE_18], ConsentMethod.DEALER_FORM,
            )
    except IntegrityError as exc:  # race of two POSTs: partial UniqueConstraint (D8)
        raise duplicate from exc
    return application


def _decide(application, status, admin_user, reason='') -> bool:
    """Store the decision; False when another admin has already made one. The row lock keeps the first decision."""
    pending = DealerApplication.objects.select_for_update().filter(
        pk=application.pk, status=DealerApplication.Status.PENDING).first()
    if pending is None:
        return False
    application.status = status
    application.reviewed_by = admin_user
    application.reviewed_at = timezone.now()
    application.review_notes = reason
    application.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'review_notes'])
    return True


@transaction.atomic
def approve_application(application, admin_user) -> bool:
    """Make the applicant a verified dealer. False when the application is already decided.

    Raises PrivilegedApplicantError for a broker, moderator or admin; nothing is changed then.
    """
    from local_listings.dealer_limits import drop_old_terms

    from .new_account import lock_users

    if not _decide(application, DealerApplication.Status.APPROVED, admin_user):
        return False

    user = application.user
    lock_users(user.pk)
    user.refresh_from_db(fields=['role', 'is_verified_dealer', 'is_partner_dealer'])
    if user.role in ROLE_GROUPS:
        raise PrivilegedApplicantError(
            f'Заявка №{application.pk}: заявник має роль «{user.get_role_display()}», спершу зніміть роль.')
    if not user.is_verified_dealer:
        drop_old_terms(user, admin_user)
    user.is_verified_dealer = True
    user.role = CustomUser.Role.DEALER
    user.save(update_fields=['is_verified_dealer', 'role'])

    _notify(user, approved=True)
    return True


@transaction.atomic
def reject_application(application, admin_user, reason) -> bool:
    """Reject with a reason: the applicant sees it on the site, by e-mail and in Telegram.

    False when the application is already decided.
    """
    if not _decide(application, DealerApplication.Status.REJECTED, admin_user, reason):
        return False
    _notify(application.user, approved=False, reason=reason)
    return True


def _notify(user, *, approved, reason=''):
    subject = 'AUTOforYOU: заявку схвалено' if approved else 'AUTOforYOU: заявку відхилено'
    body = (
        'Вашу заявку на статус дилера схвалено.'
        if approved else
        f'Вашу заявку на статус дилера відхилено.\nПричина: {reason}\n\nВиправте дані й подайте заявку ще раз.'
    )
    # A decision has no notification group: like other moderation decisions it cannot be switched off.
    notify(user.pk, Notification.Type.DEALER_DECISION, {},
           '/me/dealer-page' if approved else '/dealers/apply', override=(
               ('Заявку дилера схвалено', 'Тепер ви перевірений дилер.') if approved else
               ('Заявку дилера відхилено', f'Причина: {reason}\nВиправте дані й подайте заявку ще раз.')))
    to = user.email
    # After the commit: a rollback of the approval must not leave a sent email.
    transaction.on_commit(lambda: send_email(to, subject, body))  # does not raise


# ─── Sessions and ban ────────────────────────────────────────────────────────────

def _lock_account(pk):
    """The account row for a change of its non-key fields.

    FOR NO KEY UPDATE: whoever holds an ad and writes its journal row needs FOR KEY SHARE on the actor at
    COMMIT; FOR UPDATE here, while waiting for that ad, would be a deadlock.
    """
    return get_user_model().objects.select_for_update(no_key=True).get(pk=pk)


def revoke_all_sessions(user):
    """Revokes all user sessions (task 1.7).

    session_version += 1 kills live access tokens and any refresh of the old version (incl. one rotated
    in parallel: refresh takes the same user row lock, see users/jwt.py).
    All refreshes are additionally put into the blacklist. Works also for an inactive user
    (ban, anonymization 1.8). The version on the passed object is updated.
    """
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

    from telegram_bot.models import TelegramLinkToken

    with transaction.atomic():
        locked = _lock_account(user.pk)
        locked.session_version += 1
        locked.save(update_fields=['session_version'])
        for outstanding in OutstandingToken.objects.filter(user=locked):
            BlacklistedToken.objects.get_or_create(token=outstanding)
        UserSession.objects.filter(user=locked).delete()
        # A bot link issued in a session that has just ended must not work afterwards.
        TelegramLinkToken.objects.filter(user=locked, used=False).delete()
        user.session_version = locked.session_version


BLOCK_REASON_REQUIRED = "Причину блокування вказати обов'язково"
UNBLOCK_REASON_REQUIRED = "Причину розблокування вказати обов'язково"


def _hide_listings_of(user, actor, reason, request=None):
    """Blocks the listings of a blocked user (4.3a, G1.3): blocked with the source user_ban.

    A single point; the actor's rights are already checked in block_user. Returns the number of blocked
    listings.
    """
    from local_listings.services import block_listings_of_user
    return block_listings_of_user(user, actor, reason, request=request)


BLOCK_TERM_PAST = 'Строк блокування має закінчуватися в майбутньому.'
BLOCK_EXPIRED_REASON = 'Строк блокування завершився'


def block_until_text(expires_at) -> str:
    if expires_at is None:
        return 'без строку'
    return f'до {timezone.localtime(expires_at):%d.%m.%Y %H:%M}'


def _check_term(expires_at) -> None:
    from django.core.exceptions import ValidationError

    if expires_at is not None and expires_at <= timezone.now():
        raise ValidationError(BLOCK_TERM_PAST)


def _mail_block(user, subject, block) -> None:
    """A blocked person cannot sign in, so the term and the reason go by email.

    An unconfirmed address may be somebody else's: it learns no reason.
    """
    from .emails import _support_contacts

    if user.deleted_at is not None:
        return
    lines = [f'Ваш акаунт заблоковано {block_until_text(block.expires_at)}.']
    if user.is_email_verified:
        lines.append(f'Причина: {block.reason}')
    contacts = ', '.join(_support_contacts()) or f'{site_url()}/contacts'
    body = '\n'.join(lines) + f'\n\nЯкщо вважаєте це помилкою, зверніться до підтримки: {contacts}'
    to = user.email
    transaction.on_commit(lambda: send_email(to, subject, body))


def _mail_block_ended(user) -> None:
    text = (
        'Блокування вашого акаунта знято, ви знову можете увійти. Приховані блокуванням оголошення повернуто, '
        'якщо їх строк не минув і їх не приховано з іншої причини.'
    )
    to = user.email
    transaction.on_commit(lambda: send_email(to, 'AUTOforYOU: доступ відновлено', text))


def block_user(target, actor, reason, request=None, expires_at=None):
    """Block (1.13): UserBlock + is_banned/is_active, revocation of sessions, hiding of listings, journal.

    Returns UserBlock, or None if the user is already blocked. Staff, a superuser
    and oneself cannot be blocked (first remove the role). The reason is mandatory.
    ``expires_at`` (9.5): when the block ends by itself; None - permanent.
    Anonymization (1.8) keeps UserBlock and the user row, but replaces the email with a random one and
    keeps nothing of the old address: after deletion a blocked person can register with it again.
    """
    from django.core.exceptions import ValidationError

    from audit.models import AuditAction
    from audit.services import log_action
    from services.booking import cancel_for

    from .models import UserBlock

    reason = (reason or '').strip()
    if not reason:
        raise ValidationError(BLOCK_REASON_REQUIRED)
    if actor is not None and actor.pk == target.pk:
        raise ValidationError('Не можна заблокувати самого себе.')
    _check_term(expires_at)
    lift_expired_ban(target)  # a block that has run out must not count as the present one
    with transaction.atomic():
        locked = _lock_account(target.pk)
        if locked.is_staff or locked.is_superuser:
            raise ValidationError('Співробітника не можна заблокувати: спершу зніміть роль.')
        if UserBlock.objects.filter(user=locked, unblocked_at__isnull=True).exists():
            return None
        before = {'is_banned': locked.is_banned, 'is_active': locked.is_active}
        block = UserBlock.objects.create(
            user=locked, reason=reason, blocked_by=actor, expires_at=expires_at, was_active=locked.is_active,
            reason_shown=True,
        )
        locked.is_banned = True
        locked.is_active = False
        locked.save(update_fields=['is_banned', 'is_active'])
        revoke_all_sessions(locked)
        cancel_for(locked.pk)
        hidden = _hide_listings_of(locked, actor, reason, request=request)
        log_action(
            actor, AuditAction.USER_BLOCK, locked, reason=reason, request=request, before=before,
            after={'is_banned': True, 'is_active': False, 'hidden_listings': hidden, 'block_id': block.pk,
                   'expires_at': expires_at and expires_at.isoformat()},
        )
        _mail_block(locked, 'AUTOforYOU: акаунт заблоковано', block)
    target.is_banned, target.is_active = True, False
    target.session_version = locked.session_version
    return block


def unblock_user(target, actor, reason, request=None):
    """Unblock (1.13): closes the active UserBlock, clears the flags, writes the journal.

    Returns True if the user was blocked. Listings blocked by the ban (source=user_ban) are returned
    with their status from before the block; other blocks remain. is_active is restored only for
    users blocked as banned (is_banned).
    """
    from django.core.exceptions import ValidationError

    from .models import UserBlock

    reason = (reason or '').strip()
    if not reason:
        raise ValidationError(UNBLOCK_REASON_REQUIRED)
    with transaction.atomic():
        locked = _lock_account(target.pk)
        block = UserBlock.objects.select_for_update().filter(user=locked, unblocked_at__isnull=True).first()
        if block is None and not locked.is_banned:
            return False
        _end_block(locked, block, actor, reason, request=request)
    target.is_banned, target.is_active = False, locked.is_active
    return True


def _end_block(locked, block, actor, reason, request=None) -> None:
    """Closes the block and puts back what it changed. ``locked`` is the user row, locked by the caller."""
    from audit.models import AuditAction
    from audit.services import log_action
    from local_listings.services import unblock_listings_of_user

    if block is not None:
        block.unblocked_at = timezone.now()
        block.unblocked_by = actor
        block.unblock_reason = reason
        block.save(update_fields=['unblocked_at', 'unblocked_by', 'unblock_reason'])
    before = {'is_banned': locked.is_banned, 'is_active': locked.is_active}
    locked.is_banned = False
    # An anonymized (1.8) account stays inactive, as does a disabled one even before the block.
    locked.is_active = locked.deleted_at is None and (block is None or block.was_active is not False)
    locked.save(update_fields=['is_banned', 'is_active'])
    # 4.3a: only the listings blocked by the ban itself are returned; manual blocks by a moderator remain.
    restored = unblock_listings_of_user(locked, actor, request=request)
    log_action(
        actor, AuditAction.USER_UNBLOCK, locked, reason=reason, request=request, before=before,
        after={'is_banned': False, 'is_active': locked.is_active, 'block_id': getattr(block, 'pk', None),
               'restored_listings': restored},
    )
    if locked.is_active:  # an account that stays switched off cannot sign in
        _mail_block_ended(locked)


def lift_expired_ban(user) -> bool:
    """Ends a temporary block whose term is over. Every way in calls it, so a stopped worker bans nobody longer.

    True - ended now; ``user`` gets the restored flags.
    """
    from .models import UserBlock

    if user is None or not user.is_banned:
        return False
    with transaction.atomic():
        locked = _lock_account(user.pk)
        # Read under the lock: the term may have been prolonged meanwhile.
        block = UserBlock.objects.select_for_update().filter(
            user=locked, unblocked_at__isnull=True, expires_at__lte=timezone.now(),
        ).first()
        if block is None:
            return False
        _end_block(locked, block, None, BLOCK_EXPIRED_REASON)
    user.is_banned, user.is_active = False, locked.is_active
    return True


def lift_expired_ban_of(**lookup) -> None:
    """The same for the ways in that find the account by a filter which skips banned ones."""
    lift_expired_ban(get_user_model().objects.filter(is_banned=True, **lookup).first())


def block_or_prolong(target, actor, reason, request=None, expires_at=None) -> str:
    """A new decision to block: 'blocked', or for a blocked person 'prolonged' / 'kept' - never shortened."""
    if block_user(target, actor, reason, request=request, expires_at=expires_at):
        return 'blocked'
    prolonged = change_block_term(target, actor, expires_at, reason, request=request, only_longer=True)
    return 'prolonged' if prolonged else 'kept'


def change_block_term(target, actor, expires_at, reason, request=None, *, only_longer=False) -> bool:
    """Prolongs or shortens the present block; None makes it permanent.

    False - nothing changed: the person is not blocked, or ``only_longer`` and the new term is not longer.
    """
    from django.core.exceptions import ValidationError

    from audit.models import AuditAction
    from audit.services import log_action

    from .models import UserBlock

    reason = (reason or '').strip()
    if not reason:
        raise ValidationError(BLOCK_REASON_REQUIRED)
    if actor is not None and actor.pk == target.pk:
        raise ValidationError('Не можна заблокувати самого себе.')
    _check_term(expires_at)
    lift_expired_ban(target)  # a term that is over cannot be prolonged: that is a new block
    with transaction.atomic():
        locked = get_user_model().objects.select_for_update().get(pk=target.pk)
        if locked.is_staff or locked.is_superuser:
            raise ValidationError('Співробітника не можна заблокувати: спершу зніміть роль.')
        block = UserBlock.objects.select_for_update().filter(user=locked, unblocked_at__isnull=True).first()
        if block is None:
            return False
        longer = block.expires_at is not None and (expires_at is None or expires_at > block.expires_at)
        if only_longer and not longer:
            return False
        before = {'expires_at': block.expires_at and block.expires_at.isoformat()}
        block.expires_at = expires_at
        block.reason, block.reason_shown = reason, True
        block.save(update_fields=['expires_at', 'reason', 'reason_shown'])
        log_action(
            actor, AuditAction.USER_BLOCK_TERM, locked, reason=reason, request=request, before=before,
            after={'expires_at': expires_at and expires_at.isoformat(), 'block_id': block.pk},
        )
        _mail_block(locked, 'AUTOforYOU: строк блокування змінено', block)
    return True


def keep_disabled_after_block(target, actor, request=None) -> bool:
    """The account stays switched off when its block ends. False - not blocked, or it would stay off already."""
    from audit.models import AuditAction
    from audit.services import log_action

    from .models import UserBlock

    with transaction.atomic():
        locked = _lock_account(target.pk)
        block = UserBlock.objects.select_for_update().filter(user=locked, unblocked_at__isnull=True).first()
        if block is None or block.was_active is False:
            return False
        block.was_active = False
        block.save(update_fields=['was_active'])
        log_action(
            actor, AuditAction.USER_KEEP_DISABLED, locked, request=request, after={'block_id': block.pk},
        )
    return True


# ─── Account deletion and anonymization (task 1.8, Q3) ───────────────────────

logger = logging.getLogger(__name__)


class AccountDeletionError(Exception):
    """The account cannot be scheduled for deletion or anonymized (a superuser, already deleted)."""


def deletion_grace_days() -> int:
    from site_settings.models import SiteSettings
    return SiteSettings.load().account_deletion_grace_days


def deletion_due_at(user):
    """When the cancellation period ends (None — deletion is not requested)."""
    if user.deletion_scheduled_at is None:
        return None
    days = user.deletion_grace_days
    if days is None:  # requested before the term was stored
        days = deletion_grace_days()
    return user.deletion_scheduled_at + timedelta(days=days)


def _hide_active_listings(user):
    from local_listings.models import LocalListing
    from local_listings.status import Trigger, change_status_bulk
    from telegram_bot.channel import on_local_listings_bulk_status
    qs = LocalListing.objects.filter(
        owner=user, status__in=[LocalListing.Status.ACTIVE, LocalListing.Status.PENDING],
    )
    on_local_listings_bulk_status(list(qs.only('pk', 'status', 'owner')), LocalListing.Status.HIDDEN)  # 5.3b
    return len(change_status_bulk(qs, LocalListing.Status.HIDDEN, Trigger.ACCOUNT_DELETION, actor=user))


def schedule_account_deletion(user):
    """Deletion request: the start of the cancellation period, listings removed, all sessions revoked, email.

    A repeated request does not move the date. Returns the final deletion date.
    """
    if user.is_superuser:
        raise AccountDeletionError('Акаунт суперкористувача видаляється вручну.')
    from services.booking import cancel_for

    newly = False
    with transaction.atomic():
        locked = _lock_account(user.pk)
        if locked.deleted_at is not None:
            raise AccountDeletionError('Акаунт уже видалено.')
        if locked.deletion_scheduled_at is None:
            locked.deletion_scheduled_at = timezone.now()
            locked.deletion_grace_days = deletion_grace_days()
            locked.save(update_fields=['deletion_scheduled_at', 'deletion_grace_days'])
            newly = True
        user.deletion_scheduled_at = locked.deletion_scheduled_at
        user.deletion_grace_days = locked.deletion_grace_days
        _hide_active_listings(locked)
        cancel_for(locked.pk)
        revoke_all_sessions(user)
    due = deletion_due_at(user)
    if newly:
        from .emails import send_account_deletion_scheduled_email
        transaction.on_commit(lambda: send_account_deletion_scheduled_email(user, due))
        logger.info('account deletion scheduled: user=%s', user.pk)
    return due


def cancel_account_deletion(user) -> bool:
    """Cancellation during the cancellation period. False — nothing to cancel."""
    updated = get_user_model().objects.filter(
        pk=user.pk, deletion_scheduled_at__isnull=False, deleted_at__isnull=True,
    ).update(deletion_scheduled_at=None)
    user.deletion_scheduled_at = None
    if updated:
        logger.info('account deletion cancelled: user=%s', user.pk)
    return bool(updated)


def _delete_files(names):
    from django.core.files.storage import default_storage
    for name in names:
        try:
            default_storage.delete(name)
        except Exception as exc:  # the file is already deleted/storage unavailable - the DB row does not return it
            logger.warning('anonymize: photo file not deleted: %s', type(exc).__name__)


def forget_email_in_admin_history(user, email):
    """Django's admin log keeps `str(object)`: for the account and its related rows that is the email."""
    from django.contrib.admin.models import LogEntry
    from django.contrib.contenttypes.models import ContentType

    placeholder = f'customuser#{user.pk}'
    LogEntry.objects.filter(
        content_type=ContentType.objects.get_for_model(user), object_id=str(user.pk)).update(object_repr=placeholder)
    if not email:  # there is no address to look for, and an empty one would match every entry
        return
    # The whole address only: deleting n@example.com must not touch the history of ivan@example.com.
    address = re.compile(rf"(?<![\w.!#$%&'*+/=?^`{{|}}~-]){re.escape(email)}(?![\w-]|\.\w)", re.IGNORECASE)
    mentions = models.Q(object_repr__icontains=email) | models.Q(change_message__icontains=email)
    for entry in LogEntry.objects.filter(mentions):
        # The column holds 200 characters, and the placeholder can be longer than a short address.
        entry.object_repr = address.sub(placeholder, entry.object_repr)[:200]
        entry.change_message = address.sub(placeholder, entry.change_message)
        entry.save(update_fields=['object_repr', 'change_message'])


def anonymize_user(user, *, due_before=None) -> bool:
    """Account anonymization: one service for the Celery task and the admin (06-S11).

    Rows that other people refer to (deals, reviews, correspondence, complaints, payments)
    are not deleted — the other party sees «Користувач видалений» (deleted_at, users/display.py).
    ConsentRecord is not deleted: user is set to NULL by an explicit UPDATE bypassing the immutable manager.
    due_before (Celery task): anonymize only if the deletion is still requested and its term ends no
    later than this moment — otherwise the user managed to cancel it while the task was going through the list.
    Returns False if the account is already anonymized or the deletion is cancelled.
    """
    from favorites import privacy as favorites_privacy
    from feedback import privacy as feedback_privacy
    from integrations import privacy as integrations_privacy
    from leads.services import anonymize_user_leads
    from local_listings import privacy as local_listings_privacy
    from local_listings.dealer_limits import close_periods
    from messaging import privacy as messaging_privacy
    from notifications import privacy as notifications_privacy
    from pricing import privacy as pricing_privacy
    from saved_searches import privacy as saved_searches_privacy
    from services.account import anonymize_services_data
    from shipments import privacy as shipments_privacy
    from telegram_bot import privacy as telegram_privacy

    from .emails import send_account_deleted_email
    from .models import (
        ConsentRecord,
        EmailChangeRequest,
        EmailChangeUndo,
        ExternalIdentity,
        OidcIdentity,
        TrustedShop,
    )

    with transaction.atomic():
        locked = _lock_account(user.pk)
        if locked.is_superuser:
            raise AccountDeletionError('Акаунт суперкористувача видаляється вручну.')
        if locked.deleted_at is not None:
            return False
        if due_before is not None:
            due = deletion_due_at(locked)
            if due is None or due > due_before:
                return False
        email = locked.email

        anonymize_user_leads(locked)
        anonymize_services_data(locked)
        local_listings_privacy.erase_dealer_data(locked)
        feedback_privacy.erase_user_data(locked)
        TrustedShop.objects.filter(owner=locked).delete()
        saved_searches_privacy.erase_user_data(locked)
        favorites_privacy.erase_user_data(locked)
        messaging_privacy.erase_user_data(locked)
        notifications_privacy.erase_user_data(locked)
        telegram_privacy.erase_user_data(locked)
        DealerApplication.objects.filter(user=locked).delete()
        OidcIdentity.objects.filter(user=locked).delete()  # the Keycloak id leads back to the person
        ExternalIdentity.objects.filter(user=locked).delete()  # so do the Google and Telegram ids
        forget_email_in_admin_history(locked, email)
        EmailChangeRequest.objects.filter(user=locked).delete()
        # Previous addresses too (9.15): they are still reserved for this account, so the letters are its own.
        undos = EmailChangeUndo.objects.filter(user=locked)
        integrations_privacy.erase_letters((email, *undos.values_list('old_email', flat=True)))
        undos.delete()

        files = local_listings_privacy.erase_ads(locked)
        files += [photo.name for photo in (locked.avatar, locked.avatar_thumbnail) if photo]
        locked.avatar = locked.avatar_thumbnail = ''
        pricing_privacy.erase_user_data(locked)
        shipments_privacy.erase_user_data(locked)
        # The consent journal is immutable for ConsentRecord.objects; the record remains as proof.
        models.QuerySet(model=ConsentRecord).filter(user=locked).update(user=None)

        was_broker = locked.role == CustomUser.Role.BROKER
        locked.groups.clear()
        locked.user_permissions.clear()
        # A random address: a predictable deleted-<pk>@… could have been taken by registration and broken
        # the anonymization (unique email).
        locked.email = f'deleted-{uuid.uuid4().hex}@deleted.invalid'
        locked.first_name = locked.last_name = locked.phone = ''
        locked.account_types = default_account_types()
        locked.import_regions = []
        locked.verified_phone = None  # 4.10: the number is freed, the confirmation is removed
        locked.phone_verified_at = None
        if locked.telegram_id:
            integrations_privacy.erase_chat_messages(locked.telegram_id)
            telegram_privacy.forget_chat(locked.telegram_id)
        locked.telegram_id = None
        locked.first_touch_utm = {}
        locked.first_touch_referrer = locked.first_touch_entry_url = ''
        locked.role = CustomUser.Role.BUYER
        locked.is_verified_dealer = False
        locked.is_partner_dealer = False
        close_periods(locked)
        locked.is_staff = False
        locked.is_active = False
        locked.is_email_verified = False
        locked.last_login = None
        locked.set_unusable_password()
        locked.deleted_at = timezone.now()
        locked.save()  # set_unusable_password above: CustomUser.save revokes sessions itself (D1)
        if was_broker:  # as when a role is removed: import dialogs are passed to another broker/admin
            _release_import_conversations(locked)

        transaction.on_commit(lambda: _delete_files(files))
        transaction.on_commit(lambda: send_account_deleted_email(email))
    user.refresh_from_db()
    logger.info('account anonymized: user=%s', user.pk)
    return True


# ─── Assigning roles (admin only) ───────────────────────────────────────

ROLE_GROUPS = {
    CustomUser.Role.BROKER: 'Брокери',
    CustomUser.Role.MODERATOR: 'Модератори',
    CustomUser.Role.ADMIN: 'Адміністратори',
}


def _audit(actor, user, action, role, request=None):
    # Audit log (1.13): the same transaction as the role change (assign_role/revoke_role - atomic).
    from audit.models import AuditAction
    from audit.services import log_action

    code = AuditAction.USER_ROLE_ASSIGN if action == 'assign' else AuditAction.USER_ROLE_REVOKE
    log_action(actor, code, user, request=request, after={'role': role, 'current_role': user.role})


NO_EMAIL_RIGHTS = (
    'Акаунт без email: призначення прав відключає вхід через Telegram, тож увійти буде нічим. '
    'Спочатку додайте адресу.'
)


class RoleGrantError(Exception):
    """The role cannot be given to this account; the text says why."""


@transaction.atomic
def assign_role(user, role, actor=None, request=None) -> bool:
    """
    Assigns broker/moderator: role + group + is_staff (access to the admin).
    Idempotent. Returns True if anything changed.
    """
    from django.contrib.auth.models import Group

    if not user.email:
        raise RoleGrantError(NO_EMAIL_RIGHTS)
    group, _ = Group.objects.get_or_create(name=ROLE_GROUPS[role])
    other_groups = user.groups.filter(name__in=ROLE_GROUPS.values()).exclude(pk=group.pk)
    changed = (
        user.role != role or not user.is_staff
        or not user.groups.filter(pk=group.pk).exists() or other_groups.exists()
    )
    if not changed:
        return False
    # roles are mutually exclusive: we remove the groups of other roles (broker -> moderator, etc.)
    user.groups.remove(*other_groups)
    user.role = role
    user.is_staff = True
    user.save(update_fields=['role', 'is_staff'])
    user.groups.add(group)
    _audit(actor, user, 'assign', role, request)
    _end_access_without_the_new_rights(user, actor, request)
    return True


def _end_access_without_the_new_rights(user, actor, request):
    """Sessions and sign-ins made while the account had fewer rights do not carry over to the new ones.

    A connect started before the appointment dies with its session. Call inside the caller's transaction.
    """
    from telegram_bot.models import unlink_telegram

    from .social import RemovalReason, disconnect_all

    chat_unlinked = unlink_telegram(user.pk)  # the bot opens moderation to a chat that asks for no password
    user.refresh_from_db(fields=['telegram_id', 'verified_phone', 'phone_verified_at'])
    disconnect_all(user, reason=RemovalReason.NEW_RIGHTS, actor=actor, request=request, chat_unlinked=chat_unlinked)
    revoke_all_sessions(user)


@transaction.atomic
def revoke_role(user, role, actor=None, request=None) -> bool:
    """
    Removes broker/moderator: the role returns to dealer (if verified)
    or buyer, the group is removed, is_staff is removed (except for a superuser
    and the case where there is another role-group). Idempotent.
    """
    from django.contrib.auth.models import Group

    if user.role != role:
        return False
    group = Group.objects.filter(name=ROLE_GROUPS[role]).first()
    if group:
        user.groups.remove(group)
    user.role = CustomUser.Role.DEALER if user.is_verified_dealer else CustomUser.Role.BUYER
    if not user.is_superuser:
        user.is_staff = False
    user.save(update_fields=['role', 'is_staff'])
    if role == CustomUser.Role.BROKER:
        _release_import_conversations(user)
    _audit(actor, user, 'revoke', role, request)
    return True


def _release_import_conversations(user):
    """A former broker is no longer a participant of import dialogs: we pass them to a new broker/admin."""
    from messaging.models import Conversation
    from messaging.services import import_dialog_recipient

    successor = import_dialog_recipient()
    for conv in Conversation.objects.filter(participants=user, imported_listing__isnull=False):
        conv.participants.remove(user)
        if successor and successor.pk != user.pk:
            conv.participants.add(successor)
