"""Figures about a seller and their ads.

9.13: the report on one ad is built from the daily counters of 8.8; nothing in it says who looked.
8.6: the reputation shown on the public pages of a seller and of a dealer.
"""
from datetime import timedelta
from statistics import median

from django.db import connection
from django.db.migrations.recorder import MigrationRecorder
from django.db.models import Avg
from django.utils import timezone

from users.display import public_display_name

from .antispam import detect_contacts
from .models import ListingDailyStat, LocalListing
from .services import expiry_warn_days, published_ads
from .stats import EVENT_FIELDS

PERIODS = (7, 30)
METRICS = tuple(EVENT_FIELDS.values())
# The migration that created the counters: the day it was applied is the day this server began to count.
COUNTERS_MIGRATION = '0027_listingdailystat'
SELLER_REVIEWS_LIMIT = 10

FEW_PHOTOS = 5  # fewer than this gets a tip
PRICE_SAMPLE_MIN = 5  # with fewer similar ads a median says nothing about the market
PRICE_YEAR_RANGE = 2
MAX_TIPS = 3
# A closed or blocked ad cannot be improved by its owner.
TIP_STATUSES = frozenset(LocalListing.Status) - {
    LocalListing.Status.SOLD, LocalListing.Status.BLOCKED, LocalListing.Status.DELETED,
}


def counting_since():
    """The first day of the counters on this database, or None when the history of migrations does not tell."""
    applied = (
        MigrationRecorder(connection).migration_qs
        .filter(app=ListingDailyStat._meta.app_label, name=COUNTERS_MIGRATION)
        .values_list('applied', flat=True).first()
    )
    return timezone.localdate(applied) if applied else None


def _totals(days: list) -> dict:
    return {metric: sum(day[metric] or 0 for day in days) for metric in METRICS}


def build_report(listing: LocalListing) -> dict:
    """`listing` carries `photos_count`. A day without events is zero, a day nothing was counted on is None."""
    today = timezone.localdate()
    since = max(filter(None, (counting_since(), timezone.localdate(listing.created_at))))
    span = 2 * max(PERIODS)
    dates = [today - timedelta(days=back) for back in range(span - 1, -1, -1)]
    stored = {
        row['date']: row
        for row in ListingDailyStat.objects.filter(listing=listing, date__gte=dates[0]).values('date', *METRICS)
    }
    days = [
        {'date': date, **{metric: stored.get(date, {}).get(metric, 0) if date >= since else None for metric in METRICS}}
        for date in dates
    ]
    periods = [
        {
            'days': length,
            'current': _totals(days[-length:]),
            # A period counted only in part would show a rise that did not happen.
            'previous': _totals(days[-2 * length:-length]) if since <= dates[-2 * length] else None,
        }
        for length in PERIODS
    ]
    return {
        'id': listing.pk,
        'title': f'{listing.make} {listing.model} {listing.year}',
        'today': today,
        'data_since': since,
        'days': days[-max(PERIODS):],
        'periods': periods,
        'tips': build_tips(listing),
    }


def _money(value) -> str:
    return f'{value:,.0f}'.replace(',', ' ')


def _expiry_tip(listing):
    if listing.status != LocalListing.Status.ACTIVE or listing.expires_at is None:
        return None
    left = listing.expires_at - timezone.now()
    if not timedelta(0) < left <= timedelta(days=expiry_warn_days()):
        return None
    ends = timezone.localtime(listing.expires_at).strftime('%d.%m.%Y')
    return f'Термін дії закінчується {ends}. Після цього оголошення зникне з каталогу.'


def _description_tip(listing):
    if listing.description.strip():
        return None
    return 'В оголошенні немає опису. Напишіть про стан авто, комплектацію та обслуговування.'


def _photos_tip(listing):
    if listing.photos_count >= FEW_PHOTOS:
        return None
    return f'Фото в оголошенні: {listing.photos_count}. Покажіть авто з різних боків і салон.'


def _price_tip(listing):
    if listing.price_usd is None:
        return None
    # The seller's own ads are not the market, as in the hints of a moderator (9.3).
    prices = list(
        published_ads().filter(
            make__iexact=listing.make, model__iexact=listing.model, condition=listing.condition,
            year__range=(listing.year - PRICE_YEAR_RANGE, listing.year + PRICE_YEAR_RANGE), price_usd__isnull=False,
        ).exclude(owner_id=listing.owner_id).values_list('price_usd', flat=True)
    )
    if len(prices) < PRICE_SAMPLE_MIN:
        return None
    middle = median(prices)
    if listing.price_usd <= middle:
        return None
    return (f'Ваша ціна ≈ ${_money(listing.price_usd)}, медіана {len(prices)} схожих активних оголошень '
            f'(та сама модель і стан, рік ±{PRICE_YEAR_RANGE}) — ${_money(middle)}.')


def build_tips(listing: LocalListing) -> list[dict]:
    """Facts about the ad only: no promises and nothing about paid promotion."""
    if listing.status not in TIP_STATUSES:
        return []
    tips = []
    for code, check in (
        ('expiring', _expiry_tip), ('no_description', _description_tip),
        ('few_photos', _photos_tip), ('price_above_median', _price_tip),
    ):
        text = check(listing)
        if text:
            tips.append({'code': code, 'text': text})
        if len(tips) == MAX_TIPS:
            break
    return tips


def _public_review_text(text: str) -> str:
    """
    The review text has been public since 8.6, but it is not moderated: we do not show it with contacts
    (phone, email, link).
"""
    return '' if detect_contacts(text or '') else (text or '')


def seller_reviews(user):
    from deals.models import Review

    return Review.objects.filter(target=user).select_related('author').order_by('-created_at')


def seller_reputation(user, reviews) -> dict:
    """Deals, rating and latest reviews, shown on the seller page and on the dealer page."""
    from deals.models import Deal

    avg = reviews.aggregate(avg=Avg('rating'))['avg']
    return {
        'deal_count': Deal.objects.filter(seller=user, status=Deal.Status.CONFIRMED).count(),
        'avg_rating': round(avg, 2) if avg is not None else None,
        'reviews': [
            {'rating': r.rating, 'text': _public_review_text(r.text), 'created_at': r.created_at,
             'author_name': public_display_name(r.author)}
            for r in reviews[:SELLER_REVIEWS_LIMIT]
        ],
    }
