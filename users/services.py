"""
Сервис заявок дилеров.

Бизнес-правила:
- Нельзя подать новую заявку при наличии pending.
- Одобрение: user.is_verified_dealer=True, role='dealer'.
- Email-уведомление при смене статуса (dev: console backend).
  # позже заменить на Telegram-уведомление (промт 11)
"""
import logging
import re
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from integrations.email import send_email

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
    duplicate = DuplicatePendingError('У вас уже есть заявка на рассмотрении.')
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


@transaction.atomic
def approve_application(application, admin_user):
    """Одобряет заявку: is_verified_dealer=True, role='dealer'."""
    application.status = DealerApplication.Status.APPROVED
    application.reviewed_by = admin_user
    application.reviewed_at = timezone.now()
    application.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])

    user = application.user
    user.is_verified_dealer = True
    user.role = CustomUser.Role.DEALER
    user.save(update_fields=['is_verified_dealer', 'role'])

    _notify(user, approved=True)


@transaction.atomic
def reject_application(application, admin_user, notes=''):
    """Отклоняет заявку, сохраняет заметки рассмотрения."""
    application.status = DealerApplication.Status.REJECTED
    application.reviewed_by = admin_user
    application.reviewed_at = timezone.now()
    application.review_notes = notes
    application.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'review_notes'])

    _notify(application.user, approved=False)


def _notify(user, *, approved):
    subject = 'AUTOforYOU: заявка одобрена' if approved else 'AUTOforYOU: заявка отклонена'
    body = (
        'Ваша заявка на статус дилера одобрена. Добро пожаловать в B2B-клуб!'
        if approved else
        'Ваша заявка на статус дилера отклонена. Свяжитесь с поддержкой для уточнения.'
    )
    # позже заменить на Telegram-уведомление (промт 11)
    to = user.email
    # После фиксации транзакции: откат одобрения не должен оставлять отправленное письмо.
    transaction.on_commit(lambda: send_email(to, subject, body))  # не бросает


# ─── Сессии и бан ────────────────────────────────────────────────────────────

def revoke_all_sessions(user):
    """Отзывает все сессии пользователя (задача 1.7).

    session_version += 1 гасит живые access и любой refresh старой версии (в т.ч. ротируемый
    параллельно: refresh берёт ту же блокировку строки пользователя, см. users/jwt.py).
    Все refresh дополнительно уходят в blacklist. Работает и для неактивного пользователя
    (бан, анонимизация 1.8). Версия на переданном объекте обновляется.
    """
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

    with transaction.atomic():
        locked = get_user_model().objects.select_for_update().get(pk=user.pk)
        locked.session_version += 1
        locked.save(update_fields=['session_version'])
        for outstanding in OutstandingToken.objects.filter(user=locked):
            BlacklistedToken.objects.get_or_create(token=outstanding)
        UserSession.objects.filter(user=locked).delete()
        user.session_version = locked.session_version


BLOCK_REASON_REQUIRED = "Причину блокування вказати обов'язково"
UNBLOCK_REASON_REQUIRED = "Причину розблокування вказати обов'язково"


def _hide_listings_of(user, actor, reason, request=None):
    """Блокирует объявления заблокированного пользователя (4.3a, G1.3): blocked с источником user_ban.

    Единая точка; права актёра уже проверены в block_user. Возвращает число заблокированных объявлений.
    """
    from local_listings.services import block_listings_of_user
    return block_listings_of_user(user, actor, reason, request=request)


def block_user(target, actor, reason, request=None):
    """Блокировка (1.13): UserBlock + is_banned/is_active, отзыв сессий, скрытие объявлений, журнал.

    Возвращает UserBlock или None, если пользователь уже заблокирован. Staff, суперпользователя
    и самого себя блокировать нельзя (сначала снять роль). Причина обязательна.
    Договорённость с 1.8: обезличивание не удаляет UserBlock и строку пользователя, а хеширует
    email для защиты от повторной регистрации (реализация хеша - в 1.8).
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
    with transaction.atomic():
        locked = get_user_model().objects.select_for_update().get(pk=target.pk)
        if locked.is_staff or locked.is_superuser:
            raise ValidationError('Співробітника не можна заблокувати: спершу зніміть роль.')
        if UserBlock.objects.filter(user=locked, unblocked_at__isnull=True).exists():
            return None
        before = {'is_banned': locked.is_banned, 'is_active': locked.is_active}
        block = UserBlock.objects.create(user=locked, reason=reason, blocked_by=actor)
        locked.is_banned = True
        locked.is_active = False
        locked.save(update_fields=['is_banned', 'is_active'])
        revoke_all_sessions(locked)
        hidden = _hide_listings_of(locked, actor, reason, request=request)
        log_action(
            actor, AuditAction.USER_BLOCK, locked, reason=reason, request=request, before=before,
            after={'is_banned': True, 'is_active': False, 'hidden_listings': hidden, 'block_id': block.pk},
        )
    target.is_banned, target.is_active = True, False
    target.session_version = locked.session_version
    return block


def unblock_user(target, actor, reason, request=None):
    """Разблокировка (1.13): закрывает активный UserBlock, снимает флаги, пишет журнал.

    Возвращает True, если пользователь был заблокирован. Объявления, заблокированные банированием
    (source=user_ban), возвращаются со статусом до блокировки; остальные блокировки остаются. is_active возвращается только заблокированным (is_banned).
    """
    from django.core.exceptions import ValidationError

    from audit.models import AuditAction
    from audit.services import log_action

    from .models import UserBlock

    reason = (reason or '').strip()
    if not reason:
        raise ValidationError(UNBLOCK_REASON_REQUIRED)
    with transaction.atomic():
        locked = get_user_model().objects.select_for_update().get(pk=target.pk)
        block = UserBlock.objects.select_for_update().filter(user=locked, unblocked_at__isnull=True).first()
        if block is None and not locked.is_banned:
            return False
        if block is not None:
            block.unblocked_at = timezone.now()
            block.unblocked_by = actor
            block.unblock_reason = reason
            block.save(update_fields=['unblocked_at', 'unblocked_by', 'unblock_reason'])
        before = {'is_banned': locked.is_banned, 'is_active': locked.is_active}
        locked.is_banned = False
        # Обезличенный (1.8) аккаунт остаётся неактивным: разблокировка лишь закрывает блокировку.
        locked.is_active = locked.deleted_at is None
        locked.save(update_fields=['is_banned', 'is_active'])
        # 4.3a: возвращаются только объявления, заблокированные самим баном; ручные блокировки модератора остаются.
        from local_listings.services import unblock_listings_of_user
        restored = unblock_listings_of_user(locked, actor, request=request)
        log_action(
            actor, AuditAction.USER_UNBLOCK, locked, reason=reason, request=request, before=before,
            after={'is_banned': False, 'is_active': locked.is_active, 'block_id': getattr(block, 'pk', None),
                   'restored_listings': restored},
        )
    target.is_banned, target.is_active = False, locked.is_active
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
    from telegram_bot.channel import on_local_listings_bulk_status
    qs = LocalListing.objects.filter(
        owner=user, status__in=[LocalListing.Status.ACTIVE, LocalListing.Status.PENDING],
    )
    on_local_listings_bulk_status(list(qs.only('pk', 'status', 'owner')), LocalListing.Status.HIDDEN)  # 5.3b
    return qs.update(status=LocalListing.Status.HIDDEN)


def schedule_account_deletion(user):
    """Запрос удаления: начало периода отмены, объявления сняты, все сессии отозваны, письмо.

    Повторный запрос не сдвигает дату. Возвращает дату окончательного удаления.
    """
    if user.is_superuser:
        raise AccountDeletionError('Акаунт суперкористувача видаляється вручну.')
    newly = False
    with transaction.atomic():
        locked = get_user_model().objects.select_for_update().get(pk=user.pk)
        if locked.deleted_at is not None:
            raise AccountDeletionError('Акаунт уже видалено.')
        if locked.deletion_scheduled_at is None:
            locked.deletion_scheduled_at = timezone.now()
            locked.save(update_fields=['deletion_scheduled_at'])
            newly = True
        user.deletion_scheduled_at = locked.deletion_scheduled_at
        _hide_active_listings(locked)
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
    from favorites.models import Favorite
    from feedback.models import ContactMessage
    from integrations.models import OutboxMessage
    from leads.services import anonymize_user_leads
    from local_listings.models import LocalListing, LocalListingImage
    from messaging.models import ContactBlock, MessageImage
    from notifications.models import EmailUnsubscribe, Notification
    from pricing.models import Calculation
    from saved_searches.models import LotAlert, SavedSearch
    from services.account import anonymize_services_data
    from telegram_bot.ad_dialog import forget_dialog
    from telegram_bot.models import TelegramLinkToken
    from telegram_bot.prigon_state import drop_request

    from .emails import send_account_deleted_email
    from .models import ConsentRecord, EmailChangeRequest, EmailChangeUndo, OidcIdentity, TrustedShop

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
        ContactMessage.objects.filter(user=locked).delete()  # nobody else needs them, the text is personal
        TrustedShop.objects.filter(owner=locked).delete()
        SavedSearch.objects.filter(user=locked).delete()
        LotAlert.objects.filter(user=locked).delete()  # kept by a deleted search, so removed by user
        Favorite.objects.filter(user=locked).delete()
        ContactBlock.objects.filter(models.Q(blocker=locked) | models.Q(blocked=locked)).delete()
        # 9.14: own photos go like the ad photos below (plates, home, papers); the files follow by signal.
        MessageImage.objects.filter(message__sender=locked).delete()
        Notification.objects.filter(user=locked).delete()
        EmailUnsubscribe.objects.filter(user=locked).delete()
        TelegramLinkToken.objects.filter(user=locked).delete()
        DealerApplication.objects.filter(user=locked).delete()
        OidcIdentity.objects.filter(user=locked).delete()  # the Keycloak id leads back to the person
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
        LocalListing.objects.filter(owner=locked).update(
            status=LocalListing.Status.HIDDEN, contact_phone='', description='', has_contact_in_text=False,
            # VIN and plate lead to the person; the auction link and the exchange wish may repeat them
            vin='', show_vin=False, plate_number='', show_plate=False,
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
    return True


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
    from messaging.services import _first_admin

    successor = _first_admin()
    for conv in Conversation.objects.filter(participants=user, imported_listing__isnull=False):
        conv.participants.remove(user)
        if successor and successor.pk != user.pk:
            conv.participants.add(successor)
