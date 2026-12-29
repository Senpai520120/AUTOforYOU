"""Flags for enabling frozen modules (task 2.8). The only read point: module_enabled().

The upper bound is environment variables (`LOTS_ENABLED` etc.): by default all modules are off; changing a
value
requires a backend restart. From the admin an enabled module can only be paused (9.36, core/switches.py).
"""
from core.switches import is_on

# module name -> name of the setting in core/settings.py
MODULE_FLAGS = {
    'lots': 'LOTS_ENABLED',
    'b2b': 'B2B_ENABLED',
    'dealers': 'DEALERS_ENABLED',
    'shipments': 'SHIPMENTS_ENABLED',
    'vin_reports': 'VIN_REPORTS_ENABLED',  # 3.2a: carVertical report and Opendatabot registries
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
    """True if the module is enabled. An unknown name raises KeyError (a typo must not open a module)."""
    required = MODULE_REQUIRES.get(name)
    if required and not module_enabled(required):
        return False
    return is_on(MODULE_FLAGS[name])
