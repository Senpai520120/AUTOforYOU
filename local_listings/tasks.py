import logging
from collections import Counter
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.db.models import Case, DecimalField, F, Value, When
from django.utils import timezone

from core.c2c import c2c_enabled
from core.links import site_url
from core.tasks import ResilientTask

logger = logging.getLogger(__name__)

PRICE_USD_BATCH_SIZE = 500
# A term ending before this time of day is over before or just after the morning run: it is reminded about on the
# evening before (see the beat schedule).
EARLY_TERMS_END = timedelta(hours=9, minutes=30)


# Batch task: the global limit of 120/180 s (CELERY_TASK_SOFT_TIME_LIMIT) is too small for a large volume,
# so it has its own limit.
@shared_task
def notify_dealer_plan_ends():
    """9.19: tells a dealer that a package ends soon and that it has ended, once each."""
    if not c2c_enabled():
        return {'skipped': 'c2c_disabled'}
    from .dealer_limits import send_plan_notices

    return send_plan_notices()


@shared_task(base=ResilientTask)
def start_due_dealer_feeds():
    """9.22: queues the feeds whose daily time has come, a few per tick."""
    from .dealer_feed import due_feeds, feeds_work

    if not feeds_work():
        return {'skipped': 'disabled'}
    started = due_feeds()
    for feed_id in started:
        run_dealer_feed.delay(feed_id)
    return {'started': len(started)}


@shared_task(base=ResilientTask, soft_time_limit=600, time_limit=660)
def run_dealer_feed(feed_id, trigger='daily'):
    """One update of one dealer. A second one at the same time finds the feed taken and does nothing."""
    from .dealer_feed import run_feed

    run = run_feed(feed_id, trigger)
    return {'status': run.status if run else 'skipped'}


@shared_task(soft_time_limit=900, time_limit=960)
def warn_expiring_listings(evening=False):
    """Reminders about the term (Q9, G2.4): N days before and on the day of expiry, once each (idempotent).

    N and «напоминать в день окончания» (remind on the expiry day) are site settings (admin), defaults
    from .env.
    Channels: in-app and Telegram via ``notify`` (texts — ``NotificationTemplate``), plus the mail via
    ``send_user_email``
    (4.9, kind ``listing_expiring``, subject to unsubscription). The flag is claimed in one transaction with
    in-app/Telegram, so overlapping runs send once. A run whose ``notify`` raises releases the claim and the next
    one retries; ``notify`` itself only logs a failed in-app write, so such a notice is not retried. The mail
    follows the commit: a mail failure does not cause repeated notifications. A failure on one listing is logged without
    personal data
    and does not stop the others.
    ``evening`` is the run of the day before: only the last-day reminder, for terms of tomorrow's first hours.
    """
    if not c2c_enabled():  # 6.7: section is off — no DB access, no mail
        return {'skipped': 'c2c_disabled'}

    from notifications.email import send_user_email
    from notifications.services import notify, render_template

    from .models import LocalListing
    from .services import expiry_warn_days, remind_on_expiry_day

    now = timezone.now()
    today_start = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    today_end = today_start + timedelta(days=1)
    active = LocalListing.objects.filter(
        status=LocalListing.Status.ACTIVE, expires_at__gt=now,
    ).select_related('owner')
    counts = {'final': 0, 'warned': 0, 'errors': 0}

    def _send(listing, code, flags):
        context = {
            'listing': f'{listing.make} {listing.model} {listing.year}',
            'days': max(0, (listing.expires_at - now).days),
        }
        try:
            # The first flag is the claim: a competing run waits on the row and then finds it taken. A term that
            # was renewed or an ad that was closed since the selection does not match either.
            unclaimed = LocalListing.objects.filter(
                pk=listing.pk, status=LocalListing.Status.ACTIVE, expires_at=listing.expires_at, **{flags[0]: False},
            )
            with transaction.atomic():
                if not unclaimed.update(**dict.fromkeys(flags, True)):
                    return False
                notify(listing.owner_id, code, context, '/me/local-listings')
        except Exception:
            logger.exception('listing expiry reminder failed: listing=%s code=%s', listing.pk, code)
            counts['errors'] += 1
            return False
        # Email goes last and on its own: a mail failure must not undo the flag or resend the in-app message.
        try:
            title, text = render_template(code, context)
            link = site_url('/me/local-listings')
            send_user_email(listing.owner, 'listing_expiring', title, f'{text}\n\n{link}')
        except Exception:
            logger.exception('listing expiry email failed: listing=%s code=%s', listing.pk, code)
        return True

    if evening:
        code = 'listing_expires_tomorrow'
        ending = active.filter(expires_at__gte=today_end, expires_at__lt=today_end + EARLY_TERMS_END)
    else:
        code = 'listing_expires_today'
        ending = active.filter(expires_at__lt=today_end)
    if remind_on_expiry_day():
        for listing in ending.filter(expiry_final_warned=False):
            # the end-of-term day is covered by the regular warning too: we do not send two messages on one day
            if _send(listing, code, ('expiry_final_warned', 'expiry_warned')):
                counts['final'] += 1

    warn_days = 0 if evening else expiry_warn_days()
    if warn_days > 0:
        for listing in active.filter(expires_at__lte=now + timedelta(days=warn_days), expiry_warned=False):
            if _send(listing, 'listing_expiring', ('expiry_warned',)):
                counts['warned'] += 1
    return f"final={counts['final']} warned={counts['warned']} errors={counts['errors']}"


# Batch task: the global limit of 120/180 s (CELERY_TASK_SOFT_TIME_LIMIT) is too small for a large volume,
# so it has its own limit.
@shared_task(soft_time_limit=900, time_limit=960)
def expire_listings():
    """Move overdue active listings to expired (idempotent). Does not touch blocked, hidden, pending."""
    if not c2c_enabled():  # 6.7
        return {'skipped': 'c2c_disabled'}
    from notifications.services import notify

    from .models import LocalListing
    from .status import Trigger, change_status_bulk

    now = timezone.now()
    qs = LocalListing.objects.filter(
        status=LocalListing.Status.ACTIVE,
        expires_at__lte=now,
    )
    count = 0
    for listing in qs:
        # A conditional UPDATE instead of save(): if the owner renewed the listing between the selection and the
        # write,
        # expires_at is already in the future, so the row will not match and the status is not overwritten (race
        # with renewal).
        # update() sends no signals: the channel post is removed explicitly below (5.3b).
        still_due = LocalListing.objects.filter(
            pk=listing.pk,
            status=LocalListing.Status.ACTIVE,
            expires_at__lte=now,
        )
        if not change_status_bulk(still_due, LocalListing.Status.EXPIRED, Trigger.EXPIRE):
            continue
        try:  # 5.3b: update() sends no signals; the channel post of an expired ad is removed
            from telegram_bot.channel import on_local_listing_status_change
            on_local_listing_status_change(listing, LocalListing.Status.ACTIVE, LocalListing.Status.EXPIRED)
        except Exception:
            logger.exception('listing expired channel removal failed: listing=%s', listing.pk)
        try:
            notify(
                listing.owner_id, 'listing_expired',
                {'listing': f'{listing.make} {listing.model} {listing.year}', 'days': 0}, '/me/local-listings',
            )
        except Exception:
            logger.exception('listing expired notification failed: listing=%s', listing.pk)
        count += 1
    return f'expired={count}'


# Batch task: the global limit of 120/180 s (CELERY_TASK_SOFT_TIME_LIMIT) is too small for a large volume,
# so it has its own limit.
@shared_task(soft_time_limit=900, time_limit=960)
def cleanup_contact_views():
    """4.5a (05-S6): the phone view log older than CONTACT_VIEW_RETENTION_DAYS is deleted (once a day)."""
    from django.conf import settings

    from .models import ContactView, DealerContactView

    cutoff = timezone.now() - timedelta(days=settings.CONTACT_VIEW_RETENTION_DAYS)
    deleted = sum(
        model.objects.filter(created_at__lt=cutoff).delete()[0] for model in (ContactView, DealerContactView))
    return {'deleted': deleted}


# 10.30: daily cleanup of photos of rejected/sold listings older than LOCAL_LISTING_PHOTO_PURGE_DAYS
# (idempotent).
@shared_task(base=ResilientTask, soft_time_limit=900, time_limit=960)
def purge_closed_listing_photos():
    from .services import listings_due_for_photo_purge, purge_listing_photos

    listings = photos = 0
    for listing in listings_due_for_photo_purge().iterator():
        deleted = purge_listing_photos(listing)
        photos += deleted
        listings += bool(deleted)
    return f'listings={listings} photos={photos}'


# Daily, after the NBU fetch; it also picks up rates entered by hand in the admin (10.27).
@shared_task(soft_time_limit=900, time_limit=960)
def recount_price_usd():
    """Recounts price_usd of UAH/EUR ads at today's rate, so that price filters and sorting do not drift.

    All statuses: an ad that is restored or renewed must not come back with an old value. It is not a price change,
    so it writes with update(): no signals, no price history, no notifications, updated_at stays.
    """
    from pricing.models import ExchangeRate

    from .models import LocalListing, price_to_usd

    # From the database, not from pricing.cache: a per-process cache may still hold yesterday's rate.
    rates = list(ExchangeRate.objects.all())
    today = timezone.localdate()
    listings = LocalListing.objects.exclude(currency=LocalListing.Currency.USD).order_by('pk')
    stale, last_pk, without_rate = 0, 0, Counter()
    while batch := list(
        listings.filter(pk__gt=last_pk).values_list('pk', 'price', 'currency', 'price_usd')[:PRICE_USD_BATCH_SIZE]
    ):
        last_pk = batch[-1][0]
        changes = {}
        for pk, price, currency, old_value in batch:
            value = price_to_usd(price, currency, rates, today)
            if value is None:
                without_rate[currency] += 1
            elif value != old_value:
                # Price and currency are checked again by the UPDATE itself: the owner may have edited them since.
                changes[pk] = When(pk=pk, price=price, currency=currency, then=Value(value))
        if changes:
            LocalListing.objects.filter(pk__in=changes).update(price_usd=Case(
                *changes.values(), default=F('price_usd'),
                output_field=DecimalField(max_digits=14, decimal_places=2),
            ))
            stale += len(changes)
    for currency, count in without_rate.items():
        logger.warning('price_usd not recounted: no %s rate, listings=%s', currency, count)
    return f'stale={stale} without_rate={sum(without_rate.values())}'
