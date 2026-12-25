"""
Сервис заявок дилеров.

Бизнес-правила:
- Нельзя подать новую заявку при наличии pending.
- Одобрение: user.is_verified_dealer=True, role='dealer'.
- Решение по заявке: письмо (dev: console backend), уведомление на сайте и в Telegram.
"""
import logging
import re
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, models, transaction
from django.utils import timezone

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


def apply_for_dealer(user, company_name, full_name, contact_phone, documents=''):
    """
    Создаёт pending-заявку. Raises DuplicatePendingError при наличии pending.

    Метка времени согласия ставится здесь: заявку без согласия принимать
    нельзя, а сериализатор не пропустит её без agreed_to_processing=True.
    """
    duplicate = DuplicatePendingError('У вас уже є заявка на розгляді.')
    if DealerApplication.objects.filter(user=user, status=DealerApplication.Status.PENDING).exists():
        raise duplicate
    try:
        # IntegrityError ловим снаружи atomic: внутри него транзакция на Postgres уже сломана.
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
    except IntegrityError as exc:  # гонка двух POST: частичный UniqueConstraint (D8)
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
    """Make the applicant a verified dealer. False when the application is already decided."""
    from local_listings.dealer_limits import drop_old_terms

    from .new_account import lock_users

    if not _decide(application, DealerApplication.Status.APPROVED, admin_user):
        return False

    user = application.user
    lock_users(user.pk)
    user.refresh_from_db(fields=['is_verified_dealer', 'is_partner_dealer'])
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
    # После фиксации транзакции: откат одобрения не должен оставлять отправленное письмо.
    transaction.on_commit(lambda: send_email(to, subject, body))  # не бросает


# ─── Сессии и бан ────────────────────────────────────────────────────────────

def _lock_account(pk):
    """The account row for a change of its non-key fields.

    FOR NO KEY UPDATE: whoever holds an ad and writes its journal row needs FOR KEY SHARE on the actor at
    COMMIT; FOR UPDATE here, while waiting for that ad, would be a deadlock.
    """
    return get_user_model().objects.select_for_update(no_key=True).get(pk=pk)


def revoke_all_sessions(user):
    """Отзывает все сессии пользователя (задача 1.7).

    session_version += 1 гасит живые access и любой refresh старой версии (в т.ч. ротируемый
    параллельно: refresh берёт ту же блокировку строки пользователя, см. users/jwt.py).
    Все refresh дополнительно уходят в blacklist. Работает и для неактивного пользователя
    (бан, анонимизация 1.8). Версия на переданном объекте обновляется.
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
    """Блокирует объявления заблокированного пользователя (4.3a, G1.3): blocked с источником user_ban.

    Единая точка; права актёра уже проверены в block_user. Возвращает число заблокированных объявлений.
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
    from .emails import _site_url, _support_contacts

    if user.deleted_at is not None:
        return
    lines = [f'Ваш акаунт заблоковано {block_until_text(block.expires_at)}.']
    if user.is_email_verified:
        lines.append(f'Причина: {block.reason}')
    contacts = ', '.join(_support_contacts()) or f'{_site_url()}/contacts'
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
    """Блокировка (1.13): UserBlock + is_banned/is_active, отзыв сессий, скрытие объявлений, журнал.

    Возвращает UserBlock или None, если пользователь уже заблокирован. Staff, суперпользователя
    и самого себя блокировать нельзя (сначала снять роль). Причина обязательна.
    ``expires_at`` (9.5): when the block ends by itself; None - permanent.
    Договорённость с 1.8: обезличивание не удаляет UserBlock и строку пользователя, а хеширует
    email для защиты от повторной регистрации (реализация хеша - в 1.8).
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
    """Разблокировка (1.13): закрывает активный UserBlock, снимает флаги, пишет журнал.

    Возвращает True, если пользователь был заблокирован. Объявления, заблокированные банированием
    (source=user_ban), возвращаются со статусом до блокировки; остальные блокировки остаются. is_active возвращается только заблокированным (is_banned).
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
    # Обезличенный (1.8) аккаунт остаётся неактивным, как и отключённый ещё до блокировки.
    locked.is_active = locked.deleted_at is None and (block is None or block.was_active is not False)
    locked.save(update_fields=['is_banned', 'is_active'])
    # 4.3a: возвращаются только объявления, заблокированные самим баном; ручные блокировки модератора остаются.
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


# ─── Удаление аккаунта и обезличивание (задача 1.8, Q3) ───────────────────────

logger = logging.getLogger(__name__)


class AccountDeletionError(Exception):
    """Аккаунт нельзя поставить на удаление или обезличить (суперпользователь, уже удалён)."""


def deletion_grace_days() -> int:
    from site_settings.models import SiteSettings
    return SiteSettings.load().account_deletion_grace_days


def deletion_due_at(user, grace_days=None):
    """Когда истекает период отмены (None - удаление не запрошено)."""
    if user.deletion_scheduled_at is None:
        return None
    days = deletion_grace_days() if grace_days is None else grace_days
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
    """Запрос удаления: начало периода отмены, объявления сняты, все сессии отозваны, письмо.

    Повторный запрос не сдвигает дату. Возвращает дату окончательного удаления.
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
            locked.save(update_fields=['deletion_scheduled_at'])
            newly = True
        user.deletion_scheduled_at = locked.deletion_scheduled_at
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
    """Отмена в период отмены. Снятые объявления остаются снятыми. False - отменять нечего."""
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
        except Exception as exc:  # файл уже удалён/хранилище недоступно - строку БД это не возвращает
            logger.warning('anonymize: файл фото не удалён: %s', type(exc).__name__)


def forget_email_in_admin_history(user, email):
    """Django's admin log keeps `str(object)`: for the account and its related rows that is the email."""
    from django.contrib.admin.models import LogEntry
    from django.contrib.contenttypes.models import ContentType

    placeholder = f'customuser#{user.pk}'
    LogEntry.objects.filter(
        content_type=ContentType.objects.get_for_model(user), object_id=str(user.pk)).update(object_repr=placeholder)
    # The whole address only: deleting n@example.com must not touch the history of ivan@example.com.
    address = re.compile(rf"(?<![\w.!#$%&'*+/=?^`{{|}}~-]){re.escape(email)}(?![\w-]|\.\w)", re.IGNORECASE)
    mentions = models.Q(object_repr__icontains=email) | models.Q(change_message__icontains=email)
    for entry in LogEntry.objects.filter(mentions):
        # The column holds 200 characters, and the placeholder can be longer than a short address.
        entry.object_repr = address.sub(placeholder, entry.object_repr)[:200]
        entry.change_message = address.sub(placeholder, entry.change_message)
        entry.save(update_fields=['object_repr', 'change_message'])


def anonymize_user(user, *, due_before=None) -> bool:
    """Обезличивание аккаунта: один сервис для Celery-задачи и админки (06-S11).

    Строки, на которые ссылаются другие люди (сделки, отзывы, переписка, жалобы, платежи),
    не удаляются - вторая сторона видит «Користувач видалений» (deleted_at, users/display.py).
    ConsentRecord не удаляется: user обнуляется явным UPDATE в обход неизменяемого менеджера.
    due_before (Celery-задача): обезличить, только если удаление всё ещё запрошено не позже этой
    даты - иначе пользователь успел отменить его, пока задача шла по списку.
    Возвращает False, если аккаунт уже обезличен или удаление отменено.
    """
    from favorites.models import Favorite, PriceDropNotice
    from feedback.models import ContactMessage
    from integrations.models import OutboxMessage
    from leads.services import anonymize_user_leads
    from local_listings.dealer_limits import close_periods
    from local_listings.models import (
        DealerFeed,
        DealerPage,
        ListingRegistryCheck,
        ListingStatusChange,
        LocalListing,
        LocalListingImage,
    )
    from local_listings.status import Trigger, change_status_bulk
    from messaging.models import ContactBlock, MessageImage, MessagingPreference
    from notifications.models import (
        DeferredMessage,
        DeliveryLog,
        EmailUnsubscribe,
        Notification,
        NotificationPreference,
    )
    from pricing.models import Calculation
    from saved_searches.models import LotAlert, SavedSearch
    from services.account import anonymize_services_data
    from telegram_bot.ad_dialog import forget_dialog
    from telegram_bot.models import TelegramLinkToken
    from telegram_bot.prigon_state import drop_request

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
        locked = CustomUser.objects.select_for_update().get(pk=user.pk)
        if locked.is_superuser:
            raise AccountDeletionError('Акаунт суперкористувача видаляється вручну.')
        if locked.deleted_at is not None:
            return False
        if due_before is not None and (
            locked.deletion_scheduled_at is None or locked.deletion_scheduled_at > due_before
        ):
            return False
        email = locked.email

        anonymize_user_leads(locked)
        anonymize_services_data(locked)
        DealerFeed.objects.filter(user=locked).delete()  # the address of the file may hold a key; its rows go with it
        DealerPage.objects.filter(user=locked).delete()  # name, texts and logo are the dealer's own
        ContactMessage.objects.filter(user=locked).delete()  # nobody else needs them, the text is personal
        TrustedShop.objects.filter(owner=locked).delete()
        SavedSearch.objects.filter(user=locked).delete()
        LotAlert.objects.filter(user=locked).delete()  # kept by a deleted search, so removed by user
        Favorite.objects.filter(user=locked).delete()
        PriceDropNotice.objects.filter(user=locked).delete()
        ContactBlock.objects.filter(models.Q(blocker=locked) | models.Q(blocked=locked)).delete()
        MessagingPreference.objects.filter(user=locked).delete()
        # 9.14: own photos go like the ad photos below (plates, home, papers); the files follow by signal.
        MessageImage.objects.filter(message__sender=locked).delete()
        Notification.objects.filter(user=locked).delete()
        EmailUnsubscribe.objects.filter(user=locked).delete()
        for model in (NotificationPreference, DeferredMessage, DeliveryLog):
            model.objects.filter(user=locked).delete()
        TelegramLinkToken.objects.filter(user=locked).delete()
        DealerApplication.objects.filter(user=locked).delete()
        OidcIdentity.objects.filter(user=locked).delete()  # the Keycloak id leads back to the person
        ExternalIdentity.objects.filter(user=locked).delete()  # so do the Google and Telegram ids
        forget_email_in_admin_history(locked, email)
        EmailChangeRequest.objects.filter(user=locked).delete()
        # Демо-Outbox хранит адрес и тела писем (ссылки сброса): удаляем записи этого адреса.
        # Previous addresses too (9.15): they are still reserved for this account, so the letters are its own.
        undos = EmailChangeUndo.objects.filter(user=locked)
        for address in (email, *undos.values_list('old_email', flat=True)):
            OutboxMessage.objects.filter(recipient__iexact=address).delete()
        undos.delete()

        # Объявления - в архив (hidden до задачи 4.3, она переведёт их в deleted по owner.deleted_at).
        # Фото удаляются целиком: на них бывают номера и дом.
        images = LocalListingImage.objects.filter(listing__owner=locked)
        files = [img.image.name for img in images if img.image]
        images.delete()
        from telegram_bot.channel import on_local_listings_bulk_status
        on_local_listings_bulk_status(  # 5.3b: a sold ad keeps its post until here; update() sends no signals
            list(LocalListing.objects.filter(owner=locked).only('pk', 'status', 'owner')), LocalListing.Status.HIDDEN)
        ListingRegistryCheck.objects.filter(listing__owner=locked).delete()  # says «wanted», keyed by the plate
        ListingStatusChange.objects.filter(listing__owner=locked).update(reason='')  # free text about the person
        change_status_bulk(
            LocalListing.objects.filter(owner=locked), LocalListing.Status.HIDDEN, Trigger.ANONYMIZE,
            contact_phone='', description='', has_contact_in_text=False,
            blocked_reason='', rejection_reason='',  # a moderator's free text, the same as in the journal
            # VIN and plate lead to the person; the auction link and the exchange wish may repeat them
            vin='', show_vin=False, plate_number='', show_plate=False,
            external_id='',  # the seller's own numbering may carry a name or a phone
            import_origin='', imported_from_usa=False,
            auction_history_url='', exchange_note='',
            referrer='', entry_page_url='',  # источник визита (2.14): UTM без ПДн остаётся
        )

        # A shared link could no longer be revoked by anyone, so it stops with the account and cannot be made again.
        # Lock order «user, then calculation», the same as in pricing.views._locked_calculation.
        Calculation.objects.filter(user=locked).update(user=None, share_token=None, is_shareable=False)
        locked.watched_shipments.clear()
        # Журнал согласий неизменяем для ConsentRecord.objects; запись остаётся доказательством.
        models.QuerySet(model=ConsentRecord).filter(user=locked).update(user=None)

        was_broker = locked.role == CustomUser.Role.BROKER
        locked.groups.clear()
        locked.user_permissions.clear()
        # Случайный адрес: предсказуемый deleted-<pk>@… можно было занять регистрацией и сорвать
        # обезличивание (unique email).
        locked.email = f'deleted-{uuid.uuid4().hex}@deleted.invalid'
        locked.first_name = locked.last_name = locked.phone = ''
        locked.account_types = default_account_types()
        locked.import_regions = []
        locked.verified_phone = None  # 4.10: номер освобождается, подтверждение снимается
        locked.phone_verified_at = None
        if locked.telegram_id:
            OutboxMessage.objects.filter(provider='telegram', recipient=str(locked.telegram_id)).delete()
            transaction.on_commit(lambda telegram_id=locked.telegram_id: forget_dialog(telegram_id))
            transaction.on_commit(lambda telegram_id=locked.telegram_id: drop_request(telegram_id))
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
        locked.save()  # set_unusable_password выше: CustomUser.save сам отзывает сессии (D1)
        if was_broker:  # как при снятии роли: импортные диалоги передаются другому брокеру/админу
            _release_import_conversations(locked)

        transaction.on_commit(lambda: _delete_files(files))
        transaction.on_commit(lambda: send_account_deleted_email(email))
    user.refresh_from_db()
    logger.info('account anonymized: user=%s', user.pk)
    return True


# ─── Назначение ролей (только админка) ───────────────────────────────────────

ROLE_GROUPS = {
    CustomUser.Role.BROKER: 'Брокери',
    CustomUser.Role.MODERATOR: 'Модератори',
    CustomUser.Role.ADMIN: 'Адміністратори',
}


def _audit(actor, user, action, role, request=None):
    # Журнал аудита (1.13): та же транзакция, что и смена роли (assign_role/revoke_role - atomic).
    from audit.models import AuditAction
    from audit.services import log_action

    code = AuditAction.USER_ROLE_ASSIGN if action == 'assign' else AuditAction.USER_ROLE_REVOKE
    log_action(actor, code, user, request=request, after={'role': role, 'current_role': user.role})


@transaction.atomic
def assign_role(user, role, actor=None, request=None) -> bool:
    """
    Назначает broker/moderator: role + группа + is_staff (доступ в админку).
    Идемпотентно. Возвращает True, если что-то изменилось.
    """
    from django.contrib.auth.models import Group

    group, _ = Group.objects.get_or_create(name=ROLE_GROUPS[role])
    other_groups = user.groups.filter(name__in=ROLE_GROUPS.values()).exclude(pk=group.pk)
    changed = (
        user.role != role or not user.is_staff
        or not user.groups.filter(pk=group.pk).exists() or other_groups.exists()
    )
    if not changed:
        return False
    # роли взаимоисключающие: снимаем группы прочих ролей (брокер -> модератор и т.п.)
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
    Снимает broker/moderator: роль возвращается к dealer (если верифицирован)
    или buyer, группа убирается, is_staff снимается (кроме суперпользователя
    и случая, когда есть другая роль-группа). Идемпотентно.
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
    """Бывший брокер больше не участник импортных диалогов: передаём новому брокеру/админу."""
    from messaging.models import Conversation
    from messaging.services import import_dialog_recipient

    successor = import_dialog_recipient()
    for conv in Conversation.objects.filter(participants=user, imported_listing__isnull=False):
        conv.participants.remove(user)
        if successor and successor.pk != user.pk:
            conv.participants.add(successor)
