"""
Сервісний шар для модерації місцевих оголошень.

Суттєві поля (редагування → ремодерація):
  make, model, year, price, currency, description
Несуттєві (правка без ремодерації):
  price_type, contact_phone, mileage_km, engine_cc,
  fuel_type, transmission, body_type, condition, region, city
"""
import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from audit.models import AuditAction
from audit.services import log_action
from integrations.email import send_email

from .models import BlockedSource, LocalListing, SoldWhereOption

logger = logging.getLogger(__name__)

# Поля, редагування яких повертає active-оголошення на pending (ремодерація)
# currency - тоже: 15000 UAH -> 15000 USD меняет цену в ~40 раз (ревью 4.2).
SUBSTANTIVE_FIELDS = frozenset({'make', 'model', 'year', 'price', 'currency', 'description'})


def _normalized(field, value):
    if value is None:
        return None
    if field == 'price':
        return Decimal(str(value))
    if isinstance(value, str):
        return value.strip()
    return value


def is_substantive_change(instance: LocalListing, validated_data: dict) -> bool:
    """Существенная правка - значение поля из SUBSTANTIVE_FIELDS реально изменилось (10-Q3).

    Сравниваются значения, а не наличие ключей: форма может прислать поле с тем же значением
    (цена `15000` и `15000.00`, текст с пробелами по краям).
    """
    return any(
        _normalized(field, validated_data[field]) != _normalized(field, getattr(instance, field))
        for field in SUBSTANTIVE_FIELDS if field in validated_data
    )


def _lock_unchanged(listing: LocalListing):
    """Строка под блокировкой; None, если статус изменился с момента выборки (гонка с block_user, ревью 1.13)."""
    fresh = LocalListing.objects.select_for_update().select_related('owner').get(pk=listing.pk)
    return None if fresh.status != listing.status else fresh


class ListingNotReadyError(ValueError):
    """8.4: объявление нельзя одобрить (например, фото меньше LOCAL_LISTING_MIN_PHOTOS)."""


def min_photos() -> int:
    from django.conf import settings
    return max(0, int(settings.LOCAL_LISTING_MIN_PHOTOS))


def not_enough_photos_text(n: int) -> str:
    return f'Недостатньо фото: потрібно щонайменше {n}.'


def check_ready_for_approval(listing: LocalListing) -> None:
    need = min_photos()
    if need and listing.images.count() < need:
        raise ListingNotReadyError(not_enough_photos_text(need))


def approve_listing(listing: LocalListing, admin_user, request=None) -> LocalListing:
    """Перевести оголошення в active + зафіксувати модератора + журнал аудиту + повідомити власника.

    Ничего не делает, если статус изменился параллельно или владелец заблокирован.
    8.4: фото меньше LOCAL_LISTING_MIN_PHOTOS - ListingNotReadyError, статус не меняется.
    """
    check_ready_for_approval(listing)
    with transaction.atomic():
        fresh = _lock_unchanged(listing)
        if fresh is None or fresh.owner.is_banned:
            return listing
        before = {'status': fresh.status}
        now = timezone.now()
        listing.status = LocalListing.Status.ACTIVE
        listing.moderated_by = admin_user
        listing.moderated_at = now
        listing.rejection_reason = ''
        # 20-G2 / Q9: the term runs from approval, not from submission; both reminders start over.
        listing.expires_at = now + timedelta(days=expiry_days())
        listing.expiry_warned = False
        listing.expiry_final_warned = False
        listing.save(update_fields=[
            'status', 'moderated_by', 'moderated_at', 'rejection_reason',
            'expires_at', 'expiry_warned', 'expiry_final_warned',
        ])
        log_action(
            admin_user, AuditAction.LISTING_APPROVE, listing, request=request,
            before=before, after={'status': listing.status},
        )
    _notify_owner(listing, approved=True)
    # 5.3/5.3b: the Telegram channel post is handled by the status-change signal (telegram_bot.signals).
    return listing


def reject_listing(listing: LocalListing, admin_user, reason: str = '', request=None) -> LocalListing:
    """Відхилити оголошення, зберегти причину, журнал аудиту, повідомити власника.

    Ничего не делает, если статус изменился параллельно.
    """
    with transaction.atomic():
        if _lock_unchanged(listing) is None:
            return listing
        before = {'status': listing.status}
        listing.status = LocalListing.Status.REJECTED
        listing.moderated_by = admin_user
        listing.moderated_at = timezone.now()
        listing.rejection_reason = reason or 'Не відповідає правилам розміщення.'
        listing.save(update_fields=['status', 'moderated_by', 'moderated_at', 'rejection_reason'])
        log_action(
            admin_user, AuditAction.LISTING_REJECT, listing, request=request, reason=listing.rejection_reason,
            before=before, after={'status': listing.status},
        )
    _notify_owner(listing, approved=False, reason=listing.rejection_reason)
    return listing


# ─── Настройки жизненного цикла (4.3a) ───────────────────────────────────────

def expiry_days() -> int:
    """Срок жизни от одобрения и срок одного продления, дней (LOCAL_LISTING_EXPIRY_DAYS)."""
    return max(1, int(settings.LOCAL_LISTING_EXPIRY_DAYS))


def free_renewals_limit() -> int:
    """Сколько раз можно продлить бесплатно; 0 - без лимита (LISTING_FREE_RENEWALS)."""
    return max(0, int(settings.LISTING_FREE_RENEWALS))


def _site_value(field: str, default):
    from site_settings.models import SiteSettings
    value = getattr(SiteSettings.load(), field)
    return default if value is None else value


def expiry_warn_days() -> int:
    """За сколько дней до конца напоминать и с какого момента разрешено ручное продление active (админка)."""
    return max(0, int(_site_value('listing_expiry_warn_days', settings.LOCAL_LISTING_EXPIRY_WARN_DAYS)))


def remind_on_expiry_day() -> bool:
    return bool(_site_value('listing_expiry_remind_on_day', settings.LISTING_EXPIRY_REMIND_ON_DAY))


def sold_noindex_days() -> int:
    """Через сколько дней после sold_at страница «Продано» получает noindex (F6)."""
    return max(0, int(_site_value('listing_sold_noindex_days', settings.LOCAL_LISTING_SOLD_NOINDEX_DAYS)))


def is_sold_noindex(listing: LocalListing, now=None) -> bool:
    if listing.status != LocalListing.Status.SOLD or listing.sold_at is None:
        return False
    return listing.sold_at + timedelta(days=sold_noindex_days()) <= (now or timezone.now())


# ─── Продление, удаление, возврат из hidden, ремодерация (4.3a) ───────────────

class ListingActionError(Exception):
    """Действие над объявлением недопустимо: ``detail`` - текст для пользователя, ``status_code`` - 400/403.

    ``field`` - the request field the text belongs to (used by the edit serializer).
    """

    def __init__(self, detail: str, status_code: int = 400, field: str = 'status'):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code
        self.field = field


BLOCKED_BY_MODERATOR_TEXT = 'Оголошення заблоковано модератором'
RENEWALS_EXHAUSTED_TEXT = 'Безкоштовні продовження вичерпано'
RENEW_NOT_AVAILABLE_TEXT = 'Продовження поки недоступне: до кінця строку ще залишається багато часу.'
RENEW_WRONG_STATUS_TEXT = 'Продовжити можна лише активне оголошення, що скоро закінчується, або завершене.'
EXPIRED_TEXT = 'Термін дії закінчився, продовжте оголошення'

# Правка этих статусов возвращает объявление на модерацию (B1): hidden тоже, иначе «hidden → active» обходит её.
REMODERATED_STATUSES = (LocalListing.Status.ACTIVE, LocalListing.Status.EXPIRED, LocalListing.Status.HIDDEN)


def _expires_soon(listing: LocalListing, now) -> bool:
    return listing.expires_at is not None and listing.expires_at - now <= timedelta(days=expiry_warn_days())


def renew_listing_free(listing: LocalListing) -> LocalListing:
    """Бесплатное продление владельцем (Q9, 05-Q6).

    Разрешено для expired (архив, «Відновити») и для active/hidden, у которых до конца срока не больше
    ``expiry_warn_days``. blocked - 403, остальные статусы - 400. Лимит ``LISTING_FREE_RENEWALS`` (0 = без лимита).
    expired -> active: к этому статусу объявление не доходит после существенной правки (она переводит в pending),
    а pending/rejected продлевать нельзя вовсе, поэтому модерацию продление не обходит.
    """
    with transaction.atomic():
        fresh = LocalListing.objects.select_for_update().get(pk=listing.pk)
        if fresh.status == LocalListing.Status.BLOCKED:
            raise ListingActionError(BLOCKED_BY_MODERATOR_TEXT, 403)
        now = timezone.now()
        if fresh.status == LocalListing.Status.EXPIRED:
            pass
        elif fresh.status in (LocalListing.Status.ACTIVE, LocalListing.Status.HIDDEN):
            if not _expires_soon(fresh, now):
                raise ListingActionError(RENEW_NOT_AVAILABLE_TEXT)
        else:
            raise ListingActionError(RENEW_WRONG_STATUS_TEXT)
        limit = free_renewals_limit()
        if limit and fresh.free_renewals_used >= limit:
            raise ListingActionError(RENEWALS_EXHAUSTED_TEXT)
        fresh.expires_at = max(fresh.expires_at or now, now) + timedelta(days=expiry_days())
        fresh.expiry_warned = False
        fresh.expiry_final_warned = False
        fresh.free_renewals_used += 1
        update = ['expires_at', 'expiry_warned', 'expiry_final_warned', 'free_renewals_used']
        if fresh.status == LocalListing.Status.EXPIRED:
            fresh.status = LocalListing.Status.ACTIVE
            update.append('status')
        fresh.save(update_fields=update)
    listing.__dict__.update({f: getattr(fresh, f) for f in (*update, 'updated_at')})
    return listing


def soft_delete_listing(listing: LocalListing) -> LocalListing:
    """Мягкое удаление владельцем (05-S5): сделки, отзывы, жалобы, диалоги и платежи остаются."""
    with transaction.atomic():
        fresh = LocalListing.objects.select_for_update().get(pk=listing.pk)
        if fresh.status != LocalListing.Status.DELETED:
            fresh.status = LocalListing.Status.DELETED
            fresh.save(update_fields=['status'])
    listing.status = fresh.status
    return listing


def send_back_to_moderation(listing: LocalListing) -> bool:
    """Существенная правка контента не-финального объявления: статус pending, отметка модерации снимается.

    ``moderated_at`` пуст ⇔ текущий контент не одобрен; от этого зависит возврат hidden -> active (05-Q7, B11).
    Возвращает True, если статус изменён. Фото в rejected не трогаются: оно и так уйдёт на модерацию правкой.
    """
    if listing.status not in REMODERATED_STATUSES:
        return False
    listing.status = LocalListing.Status.PENDING
    listing.moderated_at = None
    listing.rejection_reason = ''
    listing.save(update_fields=['status', 'moderated_at', 'rejection_reason', 'updated_at'])
    notify_pending(listing)
    return True


def notify_pending(listing: LocalListing) -> None:
    from .moderation_notify import PENDING, notify_moderators
    notify_moderators(PENDING, listing)


def mark_sold(listing: LocalListing, channel: str = '', where: SoldWhereOption | None = None) -> LocalListing:
    """sold + sold_at (F6); канал и ответ опроса «Де продали?» (G4.3). Сохранение - на вызывающем."""
    listing.status = LocalListing.Status.SOLD
    if listing.sold_at is None:
        listing.sold_at = timezone.now()
    if channel:
        listing.sold_channel = channel
    if where is not None:
        listing.sold_where = where
    return listing


# ─── Блокировка (G1.3) ───────────────────────────────────────────────────────

BLOCKABLE_STATUSES = (
    LocalListing.Status.ACTIVE, LocalListing.Status.PENDING, LocalListing.Status.HIDDEN, LocalListing.Status.EXPIRED,
)
MODERATE_PERM = 'local_listings.moderate_locallisting'


def _can_moderate(user) -> bool:
    return bool(user is not None and user.is_active and (user.is_superuser or user.has_perm(MODERATE_PERM)))


def block_listing(listing: LocalListing, by, reason: str, source: str, request=None) -> LocalListing:
    """Заблокировать объявление (отдельно от hidden владельца), с записью в журнал аудита в той же транзакции.

    Право проверяется здесь (``moderate_locallisting`` или superuser), чтобы админка, жалоба (4.5b) и
    бан пользователя шли одним путём. Исключение - ``source='user_ban'``: его вызывает только
    ``users.services.block_user``, где права актёра уже проверены. Причина обязательна (до 500 символов).
    """
    from audit.models import AuditAction
    from audit.services import log_action

    if source not in BlockedSource.values:
        raise ValidationError('Невідоме джерело блокування.')
    if source != BlockedSource.USER_BAN and not _can_moderate(by):
        raise PermissionDenied('Немає права блокувати оголошення.')
    reason = (reason or '').strip()
    if not reason:
        raise ValidationError('Причину блокування вказати обов\'язково.')
    reason = reason[:500]
    with transaction.atomic():
        fresh = LocalListing.objects.select_for_update().get(pk=listing.pk)
        if fresh.status == LocalListing.Status.BLOCKED:
            return listing
        if fresh.status not in BLOCKABLE_STATUSES:
            raise ValidationError('Оголошення в цьому статусі не можна заблокувати.')
        before = {'status': fresh.status}
        fresh.status_before_block = fresh.status
        fresh.status = LocalListing.Status.BLOCKED
        fresh.blocked_reason = reason
        fresh.blocked_at = timezone.now()
        fresh.blocked_source = source
        fresh.save(update_fields=['status', 'status_before_block', 'blocked_reason', 'blocked_at', 'blocked_source'])
        log_action(
            by, AuditAction.LISTING_BLOCK, fresh, request=request, reason=reason,
            before=before, after={'status': fresh.status, 'source': source},
        )
    listing.__dict__.update({
        f: getattr(fresh, f)
        for f in ('status', 'status_before_block', 'blocked_reason', 'blocked_at', 'blocked_source', 'updated_at')
    })
    return listing


def _unblock(listing: LocalListing, by, request=None) -> LocalListing:
    from audit.models import AuditAction
    from audit.services import log_action

    with transaction.atomic():
        fresh = LocalListing.objects.select_for_update().get(pk=listing.pk)
        if fresh.status != LocalListing.Status.BLOCKED:
            return listing
        restored = fresh.status_before_block or LocalListing.Status.HIDDEN
        if restored == LocalListing.Status.ACTIVE and fresh.moderated_at is None:
            restored = LocalListing.Status.PENDING  # defense in depth: unapproved content never returns to the catalog
        if restored == LocalListing.Status.ACTIVE and fresh.expires_at is not None and fresh.expires_at <= timezone.now():
            restored = LocalListing.Status.EXPIRED  # срок вышел, пока было заблокировано: в архив, не в каталог
        before = {'status': fresh.status, 'source': fresh.blocked_source}
        fresh.status = restored
        fresh.status_before_block = ''
        fresh.blocked_reason = ''
        fresh.blocked_at = None
        fresh.blocked_source = ''
        fresh.save(update_fields=['status', 'status_before_block', 'blocked_reason', 'blocked_at', 'blocked_source'])
        log_action(
            by, AuditAction.LISTING_UNBLOCK, fresh, request=request,
            before=before, after={'status': fresh.status},
        )
    listing.__dict__.update({
        f: getattr(fresh, f)
        for f in ('status', 'status_before_block', 'blocked_reason', 'blocked_at', 'blocked_source', 'updated_at')
    })
    return listing


def unblock_listing(listing: LocalListing, by, request=None) -> LocalListing:
    """Снять блокировку: только модератор/superuser (проверка в сервисе); статус возвращается из ``status_before_block``."""
    if not _can_moderate(by):
        raise PermissionDenied('Немає права розблоковувати оголошення.')
    return _unblock(listing, by, request=request)


def block_listings_of_user(user, by, reason: str, request=None) -> int:
    """Бан пользователя: его active и pending объявления -> blocked (source=user_ban). Возвращает число."""
    count = 0
    for listing in LocalListing.objects.filter(
        owner=user, status__in=[LocalListing.Status.ACTIVE, LocalListing.Status.PENDING],
    ):
        block_listing(listing, by, reason, BlockedSource.USER_BAN, request=request)
        count += 1
    return count


def unblock_listings_of_user(user, by, request=None) -> int:
    """Разбан: возвращаются только блокировки ``user_ban`` (модераторские и по жалобе остаются)."""
    count = 0
    for listing in LocalListing.objects.filter(
        owner=user, status=LocalListing.Status.BLOCKED, blocked_source=BlockedSource.USER_BAN,
    ):
        _unblock(listing, by, request=request)
        count += 1
    return count


def _notify_owner(listing: LocalListing, *, approved: bool, reason: str = '') -> None:
    """Email + Telegram-сповіщення власника (Telegram-механізм з промту 11)."""
    user = listing.owner
    title = f'{listing.make} {listing.model} {listing.year}'

    if approved:
        subject = f'AUTOforYOU: оголошення «{title}» опубліковано'
        body = (
            f'Ваше оголошення «{title}» пройшло модерацію і опубліковано в Каталозі Україна.\n'
            f'Переглянути: {_listing_url(listing)}'
        )
        tg_text = f'✅ Оголошення «{title}» опубліковано в Каталозі Україна!'
    else:
        subject = f'AUTOforYOU: оголошення «{title}» відхилено'
        body = (
            f'Ваше оголошення «{title}» відхилено.\n'
            f'Причина: {reason}\n\n'
            f'Ви можете відредагувати та надіслати повторно.'
        )
        tg_text = f'❌ Оголошення «{title}» відхилено.\nПричина: {reason}'

    send_email(user.email, subject, body)  # не бросает: модерация не зависит от почты

    # In-app сповіщення
    try:
        from notifications.models import Notification as NotifModel
        from notifications.services import create_notification
        ntype = NotifModel.Type.LISTING_APPROVED if approved else NotifModel.Type.LISTING_REJECTED
        create_notification(user.pk, ntype, subject, body[:500], f'/local/{listing.pk}')
    except Exception:
        logger.exception('in-app owner notification failed: listing=%s', listing.pk)

    # Telegram-сповіщення (реального токена може не бути — send_notification no-op)
    try:
        from integrations.tasks import send_notification
        send_notification.delay(user.pk, tg_text)
    except Exception:
        logger.exception('telegram owner notification failed: listing=%s', listing.pk)


def _listing_url(listing: LocalListing) -> str:
    from django.conf import settings
    site = getattr(settings, 'SITE_URL', 'http://localhost:3000')
    return f'{site}/local/{listing.pk}'


# ─── Журнал показов телефона (4.5a, 05-S6) ───────────────────────────────────

def _mask_email(email: str) -> str:
    """ivan.petrenko@gmail.com -> iv…@gmail.com: модератору хватает для узнавания, полный адрес - в админке."""
    local, _, domain = (email or '').partition('@')
    if not domain:
        return '…'
    return f'{local[:2]}…@{domain}'


def moderator_ids() -> list[int]:
    """Получатели сигналов модерации: активные с правом moderate_locallisting (группа или лично) и superuser."""
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Permission
    from django.db.models import Q

    perm = Permission.objects.filter(codename='moderate_locallisting', content_type__app_label='local_listings').first()
    q = Q(is_superuser=True)
    if perm is not None:
        q |= Q(groups__permissions=perm) | Q(user_permissions=perm)
    return list(
        get_user_model().objects.filter(q, is_active=True, deleted_at__isnull=True)
        .values_list('pk', flat=True).distinct()
    )


def record_contact_view(listing: LocalListing, *, user=None, ip_hash: str = '') -> None:
    """Записать показ и проверить порог аномалии. Пользователь: повтор того же объявления за час - без записи.

    Гость: запись на каждый показ (is_guest=True, только хэш IP). Номер, user-agent и IP не пишутся.
    """
    from datetime import timedelta

    from django.conf import settings

    from .models import ContactView

    now = timezone.now()
    if user is not None:
        if ContactView.objects.filter(user=user, listing=listing, created_at__gte=now - timedelta(hours=1)).exists():
            return
        ContactView.objects.create(user=user, listing=listing, created_at=now)
        scope = {'user': user}
    else:
        ContactView.objects.create(is_guest=True, ip_hash=ip_hash, listing=listing, created_at=now)
        scope = {'ip_hash': ip_hash, 'is_guest': True}

    threshold = settings.CONTACT_VIEW_ALERT_THRESHOLD
    distinct = (
        ContactView.objects.filter(created_at__gte=now - timedelta(days=1), **scope)
        .values('listing_id').distinct().count()
    )
    if threshold > 0 and distinct >= threshold:
        _alert_anomaly(user=user, ip_hash=ip_hash, count=distinct)


def _alert_anomaly(*, user, ip_hash: str, count: int) -> None:
    """Одно in-app уведомление модераторам в сутки на пользователя/хэш (cache.add - атомарная отметка)."""
    from django.core.cache import cache

    from notifications.services import notify

    if user is not None:
        mark = f'contact_anomaly:user:{user.pk}'
        who = f'Користувач #{user.pk} ({_mask_email(user.email)})'
        link = f'/admin/local_listings/contactview/?user__id__exact={user.pk}'
    else:
        mark = f'contact_anomaly:ip:{ip_hash}'
        who = f'Гість (хеш {ip_hash[:8]}…)'
        link = f'/admin/local_listings/contactview/?q={ip_hash[:8]}'
    if not cache.add(mark, 1, timeout=86400):
        return
    for moderator_id in moderator_ids():
        notify(moderator_id, 'contact_anomaly', {'who': who, 'count': count}, link, telegram=False)


# ─── История цены (8.6, D5.1) ────────────────────────────────────────────────

def record_price_change(listing: LocalListing) -> bool:
    """Записать цену, если она отличается от последней записи (сравнение Decimal и валюты). True - записано."""
    from .models import ListingPriceHistory

    last = ListingPriceHistory.objects.filter(listing=listing).order_by('-changed_at', '-pk').first()
    price = Decimal(str(listing.price))
    if last is not None and last.price == price and last.currency == listing.currency:
        return False
    ListingPriceHistory.objects.create(listing=listing, price=price, currency=listing.currency)
    return True


# 10.30: фото закрытых объявлений. Ссылка на /media/local_listings/... работает по UUID без авторизации,
# поэтому у rejected и sold файлы не должны лежать вечно. Hidden/expired не трогаем: владелец может вернуть их.
PURGE_PHOTO_STATUSES = (LocalListing.Status.REJECTED, LocalListing.Status.SOLD)


def photo_purge_days() -> int:
    from django.conf import settings
    return max(1, int(settings.LOCAL_LISTING_PHOTO_PURGE_DAYS))


def listings_due_for_photo_purge(now=None):
    """Объявления rejected/sold, закрытые (updated_at) не позже N дней назад и ещё с фото."""
    from datetime import timedelta
    border = (now or timezone.now()) - timedelta(days=photo_purge_days())
    return LocalListing.objects.filter(
        status__in=PURGE_PHOTO_STATUSES, updated_at__lte=border, images__isnull=False,
    ).distinct()


def purge_listing_photos(listing: LocalListing) -> int:
    """Удалить фото объявления (записи; файлы и миниатюры уйдут сигналом post_delete после коммита).

    Только для rejected/sold: иначе 0. Идемпотентно. Возвращает число удалённых фото.
    """
    if listing.status not in PURGE_PHOTO_STATUSES:
        return 0
    count = 0
    with transaction.atomic():
        for image in listing.images.all():
            image.delete()
            count += 1
    return count
