import logging
from datetime import datetime, timedelta

from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings

from core.c2c import c2c_public_posting_enabled
from core.tasks import ResilientTask
from integrations.tasks import RETRY_AFTER_MAX_COUNTDOWN, TELEGRAM_RETRY_BACKOFF, TELEGRAM_RETRY_BACKOFF_MAX
from notifications.preferences import SAVED_SEARCHES

from .models import SavedSearchFrequency as Frequency

logger = logging.getLogger(__name__)


# ResilientTask (8.9): повторы при сетевых ошибках, окончательная неудача - в FailedTask и мониторинг.
# Пакетная задача: глобальный лимит 120/180 с (CELERY_TASK_SOFT_TIME_LIMIT) мал для большого объёма, поэтому свой лимит.
@shared_task(name='saved_searches.tasks.check_saved_searches', base=ResilientTask, soft_time_limit=900, time_limit=960)
def check_saved_searches():
    """
    Daily task: for each SavedSearch with notify=True, find LocalListings created
    after last_notified_at, create in-app Notification + send_notification.
    Idempotent: last_notified_at is updated after processing.
    """
    return _check_local(Frequency.DAILY)


@shared_task(name='saved_searches.tasks.check_instant_saved_searches', base=ResilientTask,
             soft_time_limit=540, time_limit=600)
def check_instant_saved_searches():
    """The same for the searches that write at once, every LOT_ALERTS_INTERVAL_MINUTES."""
    return _check_local(Frequency.INSTANT)


def _check_local(frequency):
    # 6.7: сохранённые поиски закрыты и при выключенном разделе, и в «засеве» (middleware закрывает saved-searches/).
    if not c2c_public_posting_enabled():
        return {'skipped': 'c2c_disabled'}
    from django.utils import timezone

    from .models import SavedSearch

    now = timezone.now()
    processed = 0

    ads = SavedSearch.objects.to_alert(SavedSearch.Kind.LOCAL).of_frequency(frequency)
    for ss_id in list(ads.values_list('pk', flat=True)):
        # Сбой одного поиска (в т.ч. битые filters) не обрывает остальные; его транзакция откатана.
        try:
            if _process_search(ss_id, now):
                processed += 1
        except SoftTimeLimitExceeded:
            # Мягкий лимит Celery не глотаем: задача должна завершиться (и уйти в ResilientTask/FailedTask).
            raise
        except Exception:
            logger.exception('check_saved_searches: сбой обработки поиска id=%s', ss_id)

    logger.info('check_saved_searches: оброблено %d saved searches', processed)
    return {'processed': processed}


@shared_task(name='saved_searches.tasks.match_lot_alerts', base=ResilientTask, soft_time_limit=540, time_limit=600)
def match_lot_alerts():
    """Every LOT_ALERTS_INTERVAL_MINUTES: report new lots to the subscribers (11.10)."""
    from .lot_alerts import match_new_lots

    return match_new_lots(Frequency.INSTANT)


@shared_task(name='saved_searches.tasks.match_daily_lot_alerts', base=ResilientTask,
             soft_time_limit=540, time_limit=600)
def match_daily_lot_alerts():
    from .lot_alerts import match_new_lots

    return match_new_lots(Frequency.DAILY)


@shared_task(
    name='saved_searches.tasks.send_lot_alert',
    base=ResilientTask,
    bind=True,
    retry_backoff=TELEGRAM_RETRY_BACKOFF,
    retry_backoff_max=TELEGRAM_RETRY_BACKOFF_MAX,
    rate_limit=settings.LOT_ALERTS_RATE_LIMIT,
)
def send_lot_alert(self, batch: str):
    from .lot_alerts import send_batch

    try:
        send_batch(batch)
    except ConnectionError as exc:
        retry_after = getattr(exc, 'retry_after', None)
        if retry_after is None:
            raise  # a network error: ResilientTask retries it with the backoff
        raise self.retry(exc=exc, countdown=min(int(retry_after) + 1, RETRY_AFTER_MAX_COUNTDOWN))


@shared_task(name='saved_searches.tasks.purge_old_lot_alerts', soft_time_limit=900, time_limit=960)
def purge_old_lot_alerts():
    """Deletes the journal of reported lots older than LOT_ALERT_RETENTION_DAYS; 0 keeps it all."""
    from django.utils import timezone

    from .models import LotAlert

    days = settings.LOT_ALERT_RETENTION_DAYS
    if not days:
        return 0
    deleted, _ = LotAlert.objects.filter(created_at__lt=timezone.now() - timedelta(days=days)).delete()
    logger.info('Lot alerts purged: %s', deleted)
    return deleted


def _matching_listings(ss):
    """Нові активні оголошення за збереженим пошуком, з датою публікації (модерації).

    Дата публікації - moderated_at, без нього created_at. Повторне схвалення її оновлює, тому вже надіслані цьому
    пошуку оголошення (``sent_listings``) виключаються.
    Битий filters у старому записі - ValidationError (викликач пропускає запис).
    """
    from django.db.models.functions import Coalesce

    from local_listings.filters import apply_local_listing_filters
    from local_listings.services import published_ads
    from saved_searches.serializers import normalize_saved_filters

    from .lot_alerts import LOOKBACK

    # Stored filters may predate validation: normalize them with the same rules as on save
    # (unknown keys dropped, invalid value -> ValidationError, the caller skips this search).
    params = normalize_saved_filters(ss.filters or {})
    # notify_since: resumed or edited searches report nothing published while they were paused.
    cursor = ss.last_notified_at or ss.created_at
    # An ad approved before the cursor but committed after that run is not lost; sent_listings stops repeats.
    # The look back stops where the search began.
    since = max(filter(None, (cursor - LOOKBACK, min(cursor, ss.created_at), ss.notify_since)))
    # What the catalogue shows, published after the cursor; the owner's own ads are no news to them.
    qs = published_ads().exclude(owner_id=ss.user_id).annotate(
        published_at=Coalesce('moderated_at', 'created_at'),
    ).filter(published_at__gt=since).exclude(pk__in=ss.sent_listings.values('pk'))
    return apply_local_listing_filters(qs, params), params


def _limit_reached(user_id, now) -> bool:
    """Instant searches of ads write at most LOT_ALERTS_MAX_PER_DAY times a day, like the lot ones."""
    from .models import SavedSearch

    stamps = SavedSearch.objects.filter(user_id=user_id, kind=SavedSearch.Kind.LOCAL).values_list(
        'alerted_at', flat=True)
    return sum(len(_recent(row, now)) for row in stamps) >= settings.LOT_ALERTS_MAX_PER_DAY


def _recent(stamps, now) -> list[str]:
    border = now - timedelta(days=1)
    return [stamp for stamp in stamps or [] if datetime.fromisoformat(stamp) > border]


def _process_search(ss_id, now) -> bool:
    """Один поиск в одной транзакции: уведомления и last_notified_at фиксируются вместе.

    При повторе задачи (acks_late) после успешного коммита last_notified_at уже сдвинут - дублей нет;
    после отката - не создано ни уведомлений, ни сдвига, повтор безопасен.
    Без потерь: окремо сповіщаємо перші SAVED_SEARCH_MAX_ITEMS (за зростанням дати публікації), решту - одним
    сповіщенням «і ще N» з посиланням на каталог; курсор = дата публікації найновішого врахованого оголошення.
    """
    from urllib.parse import urlencode

    from django.db import transaction
    from django.db.models import Max
    from rest_framework.exceptions import ValidationError

    from notifications.models import Notification as NotifModel
    from notifications.services import create_notification

    from .emails import email_new_ads
    from .models import SavedSearch
    from .telegram_ads import ads_message

    with transaction.atomic():
        # Блокировка строки: параллельный запуск ждёт и увидит уже сдвинутый last_notified_at.
        ss = SavedSearch.objects.to_alert(SavedSearch.Kind.LOCAL).select_for_update(of=('self',)).filter(pk=ss_id).first()
        if ss is None:
            return False
        try:
            qs, params = _matching_listings(ss)
        except ValidationError:
            logger.warning('check_saved_searches: пропущено поиск id=%s - некорректные filters', ss_id)
            return False

        latest = qs.aggregate(m=Max('published_at'))['m']
        if latest is None:
            return False
        instant = ss.effective_frequency == Frequency.INSTANT
        if instant and _limit_reached(ss.user_id, now):
            return False  # the cursor stays: these ads go into a later message
        # Фиксируем верхнюю границу: объявления, опубликованные во время обработки, уйдут в следующий запуск.
        qs = qs.filter(published_at__lte=latest).order_by('published_at', 'pk')
        ids = list(qs.values_list('pk', flat=True))
        total = len(ids)
        listings = list(qs.select_related('city')[:settings.SAVED_SEARCH_MAX_ITEMS])

        for listing in listings:
            title = f'Нове авто за пошуком «{ss.name}»'
            text = f'{listing.make} {listing.model} {listing.year}, {listing.price} {listing.currency}'
            link = f'/local/{listing.pk}'
            create_notification(ss.user_id, NotifModel.Type.SAVED_SEARCH_MATCH, title, text, link)

        rest = total - len(listings)
        if rest > 0:
            link = '/ua' + (f'?{urlencode(params)}' if params else '')
            create_notification(
                ss.user_id, NotifModel.Type.SAVED_SEARCH_MATCH,
                f'Нові авто за пошуком «{ss.name}»', f'і ще {rest} нових оголошень', link,
            )

        ss.last_notified_at = max(latest, ss.last_notified_at or latest)  # a late ad does not move it back
        if instant:
            ss.alerted_at = [*_recent(ss.alerted_at, now), now.isoformat()]
        ss.save(update_fields=['last_notified_at', 'alerted_at'])
        ss.sent_listings.add(*ids)  # the ones counted in «і ще N» too

        # Внешняя отправка (Telegram) - только после коммита, чтобы откат не оставил «призрачное» сообщение.
        text, buttons = ads_message(ss.name, listings, total, params)
        only_ad = ids[0] if total == 1 else None
        if ss.email:
            # Not partial: Django reads __qualname__ of a failed robust callback, and a partial has none.
            transaction.on_commit(lambda: email_new_ads(ss, listings, total, params), robust=True)
        transaction.on_commit(lambda: _send_summary(ss.user_id, text, buttons, only_ad))
    return True


def _send_summary(user_id, message, buttons, listing_id):
    try:
        from integrations.tasks import send_notification
        send_notification.delay(
            user_id, message, buttons=buttons, group=SAVED_SEARCHES, listing_id=listing_id)
    except Exception:
        logger.exception('check_saved_searches: не удалось поставить Telegram-сводку user=%s', user_id)
