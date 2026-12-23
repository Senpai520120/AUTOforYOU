"""9.3: hints for the moderator of a private ad. Advice only: nothing here changes a listing.

``collect_hints`` works on a whole admin page with a fixed number of queries. The texts are for staff only and
must never reach the seller, buyers or the API.
"""
import re
from datetime import timedelta
from decimal import Decimal
from statistics import median

from django.db.models import Count, Q
from django.utils import timezone

from reports.models import Report

from .models import LocalListing, LocalListingImage, ModerationHintSettings

_MAX_IDS_SHOWN = 5


def collect_hints(listings) -> dict[int, list[str]]:
    """{listing pk: [Ukrainian hint, ...]}; listings need their owner loaded (select_related)."""
    listings = list(listings)
    hints = {listing.pk: [] for listing in listings}
    if not listings:
        return hints
    config = ModerationHintSettings.load()
    checks = (_report_hints, _stop_word_hints, _vin_hints, _photo_hints, _price_hints, _new_account_hints)
    for check in checks:
        for pk, text in check(listings, config):
            hints[pk].append(text)
    return hints


def _ids(pks) -> str:
    pks = sorted(pks)
    shown = ', '.join(f'#{pk}' for pk in pks[:_MAX_IDS_SHOWN])
    return f'{shown} та ще {len(pks) - _MAX_IDS_SHOWN}' if len(pks) > _MAX_IDS_SHOWN else shown


def _report_hints(listings, config):
    """Why a published ad is back in the queue: complaints nobody has decided on yet."""
    counts = Report.objects.filter(listing__in=listings, status=Report.Status.NEW).values('listing_id')
    for row in counts.annotate(total=Count('pk')).order_by():
        yield row['listing_id'], f'Нерозглянуті скарги: {row["total"]}'
    for listing in listings:
        if listing.autohide_deferred_at:
            yield listing.pk, 'Багато скарг, оголошення не приховано автоматично'


def _stop_word_pattern(word: str):
    stem = word.rstrip('*')
    tail = '' if word.endswith('*') else r'(?!\w)'
    return re.compile(rf'(?<!\w){re.escape(stem)}{tail}', re.IGNORECASE)


def _stop_word_hints(listings, config):
    words = [line.strip() for line in config.stop_words.splitlines() if line.strip().rstrip('*')]
    patterns = [(word, _stop_word_pattern(word)) for word in words]
    for listing in listings:
        text = f'{listing.make} {listing.model}\n{listing.description}\n{listing.exchange_note}'
        found = [word.rstrip('*') for word, pattern in patterns if pattern.search(text)]
        if found:
            yield listing.pk, f'Стоп-слова в тексті: {", ".join(found)}'


def _vin_hints(listings, config):
    vins = {listing.vin for listing in listings if listing.vin}
    if not config.check_vin_duplicates or not vins:
        return
    same = {}
    # Pending ones too: a bulk approval would otherwise publish both ads of one car.
    labels = {
        LocalListing.Status.ACTIVE: 'Той самий VIN в активному оголошенні',
        LocalListing.Status.PENDING: 'Той самий VIN в оголошенні на модерації',
        LocalListing.Status.BLOCKED: 'Той самий VIN у заблокованому оголошенні',
    }
    for pk, vin, status in LocalListing.objects.filter(
        vin__in=vins, status__in=labels,
    ).values_list('pk', 'vin', 'status'):
        same.setdefault((vin, status), set()).add(pk)
    for listing in listings:
        for status, label in labels.items():
            others = same.get((listing.vin, status), set()) - {listing.pk}
            if others:
                yield listing.pk, f'{label}: {_ids(others)}'


def _photo_hints(listings, config):
    if not config.check_photo_duplicates:
        return
    own = list(LocalListingImage.objects.filter(listing__in=listings).exclude(image_hash='')
               .values_list('listing_id', 'image_hash'))
    if not own:
        return
    found = {}
    for image_hash, pk, owner_id in LocalListingImage.objects.filter(
        image_hash__in={image_hash for _, image_hash in own},
    ).values_list('image_hash', 'listing_id', 'listing__owner_id'):
        found.setdefault(image_hash, []).append((pk, owner_id))
    owners = {listing.pk: listing.owner_id for listing in listings}
    matches = {}
    for pk, image_hash in own:
        for other_pk, other_owner in found.get(image_hash, []):
            if other_owner != owners[pk]:
                matches.setdefault(pk, set()).add(other_pk)
    for pk, others in matches.items():
        yield pk, f'Те саме фото в оголошенні іншого користувача: {_ids(others)}'


def _car_key(make, model, condition):
    return make.casefold(), model.casefold(), condition


def _price_hints(listings, config):
    percent, min_sample = config.price_below_percent, config.price_min_sample
    priced = [listing for listing in listings if listing.price_usd is not None]
    if not percent or not min_sample or not priced:
        return
    models = Q()
    for make, model in {(listing.make, listing.model) for listing in priced}:
        models |= Q(make__iexact=make, model__iexact=model)
    market = {}
    for make, model, condition, year, owner_id, price in LocalListing.objects.filter(
        models, status=LocalListing.Status.ACTIVE, price_usd__isnull=False,
    ).values_list('make', 'model', 'condition', 'year', 'owner_id', 'price_usd'):
        market.setdefault(_car_key(make, model, condition), []).append((year, owner_id, price))
    for listing in priced:
        # The seller's own ads are not the market: they would let the seller move the median.
        prices = [
            price for year, owner_id, price in market.get(_car_key(listing.make, listing.model, listing.condition), [])
            if owner_id != listing.owner_id and abs(year - listing.year) <= config.price_year_range
        ]
        if len(prices) < min_sample:
            continue
        middle = median(prices)
        if listing.price_usd < middle * (100 - percent) / 100:
            below = ((middle - listing.price_usd) * 100 / middle).quantize(Decimal('1'))
            yield listing.pk, (f'Ціна на {below}% нижча за медіану ${middle.quantize(Decimal("1"))} '
                               f'(схожих оголошень: {len(prices)})')


def _new_account_hints(listings, config):
    if not config.new_account_days:
        return
    border = timezone.now() - timedelta(days=config.new_account_days)
    for listing in listings:
        if listing.owner.created_at > border:
            age = (timezone.now() - listing.owner.created_at).days
            yield listing.pk, f'Новий акаунт: {age} дн.'
