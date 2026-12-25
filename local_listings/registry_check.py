"""9.28: asking Opendatabot about the car of an ad, on a moderator's click only.

The answer is a hint: nothing here changes a listing. Only the kind of answer is kept, the plate and VIN are
never logged.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.utils import timezone
from django.utils.crypto import salted_hmac

from audit.models import AuditAction
from audit.services import log_action
from integrations.base import MODE_DEMO, is_placeholder, resolve_mode
from integrations.models import RegistryOutcome
from integrations.providers import get_opendatabot_provider

from .models import ListingRegistryCheck

SOURCE = 'opendatabot'
REUSE_FOR = timedelta(hours=24)
# The API is paid. One budget for the whole site; a check is up to two requests, one per register.
MAX_CHECKS_PER_DAY = 50
# One check of a car at a time, and no hammering of a register that is down.
PAUSE = timedelta(minutes=5)

WANTED_TEXTS = {
    RegistryOutcome.FOUND: '⚠ Реєстр повідомляє: транспортний засіб у розшуку',
    RegistryOutcome.CLEAR: 'Реєстр не повідомляє про розшук',
    RegistryOutcome.CLEAR_VIN_UNKNOWN: 'Реєстр не повідомляє про розшук, але VIN не звірено: '
                                       'держномер міг належати іншому авто',
    RegistryOutcome.NOT_FOUND: 'Не знайдено: реєстр не має запису за цим держномером',
    RegistryOutcome.OTHER_VIN: '⚠ За цим держномером реєстр повертає інший VIN, ніж в оголошенні: '
                               'про розшук цього авто відповіді немає',
    RegistryOutcome.UNAVAILABLE: 'Сервіс реєстру недоступний, відповіді немає',
}
ENCUMBRANCE_TEXTS = {
    RegistryOutcome.FOUND: '⚠ У реєстрі обтяжень є записи за цим держномером '
                           '(вид і чинність перевірте в самому реєстрі)',
    RegistryOutcome.NOT_FOUND: 'Не знайдено: записів про обтяження за цим держномером немає',
    RegistryOutcome.UNAVAILABLE: 'Сервіс реєстру недоступний, відповіді немає',
}


def _spend_check() -> bool:
    """Counts a check in the budget of the day; atomic, so parallel clicks cannot overspend."""
    key = f'registry_check:{timezone.localdate()}'
    cache.add(key, 0, timeout=2 * 24 * 3600)
    return cache.incr(key) <= MAX_CHECKS_PER_DAY


def unavailable_reason(listing) -> str:
    """Why the register cannot be asked about this ad; empty - it can."""
    resolution = resolve_mode('opendatabot', not is_placeholder(settings.OPENDATABOT_API_KEY),
                              env_vars=('OPENDATABOT_API_KEY',))
    if resolution.mode == MODE_DEMO:
        return 'демо-режим, реєстр не опитується'
    if not resolution.configured:
        return resolution.reason
    if not listing.plate_number:
        return 'в оголошенні немає держномера, а Opendatabot шукає лише за ним'
    return ''


def _car_key(listing) -> str:
    return salted_hmac('local_listings.registry_check', f'{listing.plate_number}|{listing.vin}',
                       algorithm='sha256').hexdigest()


def current_check(listing) -> ListingRegistryCheck | None:
    """The stored answer about the car the ad describes now; None - not checked."""
    return ListingRegistryCheck.objects.filter(listing=listing, car_key=_car_key(listing)).first()


def run_check(listing, moderator) -> tuple[int, str]:
    """Asks the register unless a fresh answer is stored; returns (message level, text for the moderator)."""
    reason = unavailable_reason(listing)
    if reason:
        return messages.WARNING, f'Перевірку не виконано: {reason}.'
    car_key = _car_key(listing)
    # Before the stored answer is read: the second of two clicks must not pay for the same car.
    first = cache.add(f'registry_check:{listing.pk}:{car_key}', 1, timeout=int(PAUSE.total_seconds()))
    stored = current_check(listing)
    fresh = stored if stored and timezone.now() - stored.checked_at < REUSE_FOR else None
    # What a register has answered already is not paid for again when only the other one was down.
    wanted = fresh.wanted if fresh else RegistryOutcome.UNAVAILABLE
    encumbrance = fresh.encumbrance if fresh else RegistryOutcome.UNAVAILABLE
    if RegistryOutcome.UNAVAILABLE not in (wanted, encumbrance):
        return messages.INFO, 'Показано збережений результат, новий запит до реєстру не надсилався.'
    if not first:
        return messages.WARNING, 'Це авто щойно перевіряли. Спробуйте ще раз за кілька хвилин.'
    if not _spend_check():
        return messages.WARNING, 'Перевірку не виконано: вичерпано добовий ліміт перевірок у реєстрі.'
    log_action(moderator, AuditAction.LISTING_REGISTRY_CHECK, listing)
    provider = get_opendatabot_provider()
    if wanted == RegistryOutcome.UNAVAILABLE:
        wanted = provider.wanted_by_plate(listing.plate_number, listing.vin)
    if encumbrance == RegistryOutcome.UNAVAILABLE:
        encumbrance = provider.encumbrance_by_plate(listing.plate_number)
    check, _ = ListingRegistryCheck.objects.update_or_create(listing=listing, defaults={
        'wanted': wanted,
        'encumbrance': encumbrance,
        'source': SOURCE,
        'car_key': car_key,
        'checked_at': timezone.now(),
    })
    if RegistryOutcome.UNAVAILABLE in (check.wanted, check.encumbrance):
        return messages.WARNING, 'Сервіс реєстру недоступний, перевірка неповна.'
    return messages.SUCCESS, 'Перевірку за реєстром виконано.'


def panel(listing) -> dict:
    """What the card shows; reads the database only."""
    check = current_check(listing)
    return {
        'reason': unavailable_reason(listing),
        'check': check,
        'wanted': check and WANTED_TEXTS[check.wanted],
        'encumbrance': check and ENCUMBRANCE_TEXTS[check.encumbrance],
    }
