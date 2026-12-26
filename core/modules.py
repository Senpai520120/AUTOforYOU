"""Флаги включения замороженных модулей (задача 2.8). Единственная точка чтения: module_enabled().

Верхняя граница - переменные окружения (`LOTS_ENABLED` и др.): по умолчанию все модули выключены, смена значения
требует перезапуска backend. Из админки включённый модуль можно только приостановить (9.36, core/switches.py).
"""
from core.switches import is_on

# имя модуля -> имя настройки в core/settings.py
MODULE_FLAGS = {
    'lots': 'LOTS_ENABLED',
    'b2b': 'B2B_ENABLED',
    'dealers': 'DEALERS_ENABLED',
    'shipments': 'SHIPMENTS_ENABLED',
    'vin_reports': 'VIN_REPORTS_ENABLED',  # 3.2a: carVertical-отчёт и реестры Opendatabot
    'buy_vs_import': 'BUY_VS_IMPORT_ENABLED',  # 4.12: import estimate on a private ad
    'mvs_registry': 'MVS_REGISTRY_ENABLED',  # 9.62: registrations by the open MVS register
    'dealer_feed': 'DEALER_FEED_ENABLED',  # 9.22: ads of a dealer kept in step with a file on the dealer's site
    'link_import': 'LINK_IMPORT_ENABLED',  # 9.46: the ad form filled from the dealer's own post or page
    'services': 'SERVICES_ENABLED',  # 9.63: directory of masters
    'service_feed': 'SERVICE_FEED_ENABLED',  # 9.70: feed of clients' requests
    'service_feed_photos': 'SERVICE_FEED_PHOTOS_ENABLED',  # 9.74: photos in a request of the feed
    'service_works': 'SERVICE_WORKS_ENABLED',  # 9.74: before/after cards of a master
    'service_booking': 'SERVICE_BOOKING_ENABLED',  # 9.74: booking a master's free time
    'direct_messages': 'DIRECT_MESSAGES_ENABLED',  # 9.71: dialogs without an ad
}
# A module that is a part of another one is off while that one is off.
MODULE_REQUIRES = {'service_feed': 'services', 'service_feed_photos': 'service_feed', 'service_works': 'services',
                   'service_booking': 'services'}


def module_enabled(name: str) -> bool:
    """True, если модуль включён. Неизвестное имя - KeyError (опечатка не должна открывать модуль)."""
    required = MODULE_REQUIRES.get(name)
    if required and not module_enabled(required):
        return False
    return is_on(MODULE_FLAGS[name])
