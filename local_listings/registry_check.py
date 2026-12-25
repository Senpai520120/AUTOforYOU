"""9.28: asking Opendatabot about the car of an ad, on a moderator's click only.

The answer is a hint: nothing here changes a listing. Only the kind of answer is kept, the plate and VIN are
never logged.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.throttling import SimpleRateThrottle

from integrations.base import MODE_DEMO, is_placeholder, resolve_mode
from integrations.models import RegistryOutcome
from integrations.providers import get_opendatabot_provider

from .models import ListingRegistryCheck

SOURCE = 'opendatabot'
REUSE_FOR = timedelta(hours=24)

WANTED_TEXTS = {
    RegistryOutcome.FOUND: '⚠ Реєстр повідомляє: транспортний засіб у розшуку',
    RegistryOutcome.CLEAR: 'Реєстр не повідомляє про розшук',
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


class DailyCheckLimit(SimpleRateThrottle):
    """The API is paid: one budget for the whole site, spent only when the register is really asked."""
    rate = '50/day'

    def get_cache_key(self, request, view):
        return 'throttle_registry_check'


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


def _reusable(check) -> bool:
    answered = RegistryOutcome.UNAVAILABLE not in (check.wanted, check.encumbrance)
    return answered and timezone.now() - check.checked_at < REUSE_FOR


def run_check(listing) -> tuple[int, str]:
    """Asks the register unless a fresh answer is stored; returns (message level, text for the moderator)."""
    reason = unavailable_reason(listing)
    if reason:
        return messages.WARNING, f'Перевірку не виконано: {reason}.'
    stored = current_check(listing)
    if stored and _reusable(stored):
        return messages.INFO, 'Показано збережений результат, новий запит до реєстру не надсилався.'
    if not DailyCheckLimit().allow_request(None, None):
        return messages.WARNING, 'Перевірку не виконано: вичерпано добовий ліміт запитів до реєстру.'
    provider = get_opendatabot_provider()
    check, _ = ListingRegistryCheck.objects.update_or_create(listing=listing, defaults={
        'wanted': provider.wanted_by_plate(listing.plate_number, listing.vin),
        'encumbrance': provider.encumbrance_by_plate(listing.plate_number),
        'source': SOURCE,
        'car_key': _car_key(listing),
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
