import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core.c2c import c2c_enabled
from core.tasks import ResilientTask

logger = logging.getLogger(__name__)

CABINET_LINK = '/me/local-listings'


def _listing_name(listing) -> str:
    return f'{listing.make} {listing.model} {listing.year}'


def _deliver(listing, code: str, *, days: int = 0, before_email=None) -> None:
    from django.contrib.auth import get_user_model

    from integrations.tasks import send_notification
    from notifications.models import Notification
    from notifications.services import create_notification, render_template

    from .notify import send_listing_email

    title, text = render_template(code, {'listing': _listing_name(listing), 'days': days})
    with transaction.atomic():
        create_notification(
            user_id=listing.owner_id, ntype=Notification.Type(code), title=title[:255], text=text, link=CABINET_LINK,
        )
        if before_email is not None:
            before_email()  # флаг ставится сразу после in-app; откатится вместе с ним, если письмо упадёт
        owner = get_user_model().objects.filter(pk=listing.owner_id).first()
        if owner is not None:
            send_listing_email(
                owner, code, title, f'{text}\n\n{settings.SITE_URL.rstrip("/")}{CABINET_LINK}',
            )
    try:
        send_notification.delay(listing.owner_id, f'{title}\n{text}')
    except Exception:
        logger.exception('listing reminder telegram failed: kind=%s listing=%s', code, listing.pk)


def _local_day_end(now):
    """Начало следующих суток по TIME_ZONE проекта."""
    local = timezone.localtime(now)
    return local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)


def _days_left(listing, now) -> int:
    delta = timezone.localtime(listing.expires_at).date() - timezone.localtime(now).date()
    return max(1, delta.days)


# Пакетная задача: глобальный лимит 120/180 с (CELERY_TASK_SOFT_TIME_LIMIT) мал для большого объёма, поэтому свой лимит.
@shared_task(soft_time_limit=900, time_limit=960)
def warn_expiring_listings():
    """Напоминания владельцу active-объявления: «за N днів» и «сьогодні закінчується» (по одному разу)."""
    if not c2c_enabled():  # 6.7: раздел выключен - ни БД, ни писем
        return {'skipped': 'c2c_disabled'}
    from .models import LocalListing

    now = timezone.now()
    day_end = _local_day_end(now)
    warn_days = int(settings.LOCAL_LISTING_EXPIRY_WARN_DAYS)
    remind_today = bool(settings.LISTING_EXPIRY_REMIND_ON_DAY)
    active = LocalListing.objects.filter(status=LocalListing.Status.ACTIVE, expires_at__gt=now)

    # «Сьогодні» берёт свои объявления; чтобы не слать два письма подряд, «за N днів» их пропускает.
    early = active.filter(expires_at__lte=now + timedelta(days=warn_days), expiry_warned=False)
    if remind_today:
        early = early.filter(expires_at__gte=day_end)
    today = active.filter(expires_at__lt=day_end, expiry_final_warned=False) if remind_today else active.none()

    counts = {'warned': 0, 'today': 0}
    for key, qs, code, flag in (
        ('warned', early, 'listing_expiring', 'expiry_warned'),
        ('today', today, 'listing_expires_today', 'expiry_final_warned'),
    ):
        for listing in qs:
            try:
                def set_flag(listing=listing, flag=flag):
                    LocalListing.objects.filter(pk=listing.pk).update(**{flag: True})
                _deliver(listing, code, days=_days_left(listing, now), before_email=set_flag)
            except Exception:
                # Только id: ни текста, ни адресов (ПДн). Флаг не поставлен (откат), следующий запуск повторит.
                logger.exception('listing reminder failed: kind=%s listing=%s', code, listing.pk)
                continue
            counts[key] += 1
    return f'warned={counts["warned"] + counts["today"]}'


# Пакетная задача: глобальный лимит 120/180 с (CELERY_TASK_SOFT_TIME_LIMIT) мал для большого объёма, поэтому свой лимит.
@shared_task(soft_time_limit=900, time_limit=960)
def expire_listings():
    """Переводить прострочені active-оголошення в expired (idempotent). hidden/blocked/інші статуси не чіпає."""
    if not c2c_enabled():  # 6.7
        return {'skipped': 'c2c_disabled'}
    from .models import LocalListing

    now = timezone.now()
    qs = LocalListing.objects.filter(
        status=LocalListing.Status.ACTIVE,
        expires_at__lte=now,
    )
    count = 0
    for listing in qs:
        # Условный UPDATE вместо save(): если владелец продлил объявление между выборкой и записью,
        # expires_at уже в будущем, строка не совпадёт и статус не затрётся (гонка с продлением).
        # post_save-ресиверов на LocalListing нет (только post_delete у изображений) - ничего не теряем.
        updated = LocalListing.objects.filter(
            pk=listing.pk,
            status=LocalListing.Status.ACTIVE,
            expires_at__lte=now,
        ).update(status=LocalListing.Status.EXPIRED)
        if updated != 1:
            continue
        count += 1
        try:
            _deliver(listing, 'listing_expired')
        except Exception:
            logger.exception('listing reminder failed: kind=listing_expired listing=%s', listing.pk)
    return f'expired={count}'


# Пакетная задача: глобальный лимит 120/180 с (CELERY_TASK_SOFT_TIME_LIMIT) мал для большого объёма, поэтому свой лимит.
@shared_task(soft_time_limit=900, time_limit=960)
def cleanup_contact_views():
    """4.5a (05-S6): журнал показов телефона старше CONTACT_VIEW_RETENTION_DAYS удаляется (раз в сутки)."""
    from django.conf import settings

    from .models import ContactView

    cutoff = timezone.now() - timedelta(days=settings.CONTACT_VIEW_RETENTION_DAYS)
    deleted, _ = ContactView.objects.filter(created_at__lt=cutoff).delete()
    return {'deleted': deleted}


# 10.30: ежедневная чистка фото rejected/sold старше LOCAL_LISTING_PHOTO_PURGE_DAYS (idempotent).
@shared_task(base=ResilientTask, soft_time_limit=900, time_limit=960)
def purge_closed_listing_photos():
    from .services import listings_due_for_photo_purge, purge_listing_photos

    listings = photos = 0
    for listing in listings_due_for_photo_purge().iterator():
        photos += purge_listing_photos(listing)
        listings += 1
    return f'listings={listings} photos={photos}'
