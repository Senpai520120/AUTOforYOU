"""Project middleware: ModuleFlagMiddleware (freezing modules, task 2.8) and C2CFlagMiddleware (C2C section,
6.7)."""
import re

from django.http import JsonResponse

from core.c2c import c2c_enabled, c2c_in_environment, c2c_public_posting_enabled
from core.modules import module_enabled

# (path regex, module). Order does not matter: the first match wins.
# This is the only list of frozen prefixes; core/tests_module_flags.py checks it against the urlconf.
FROZEN_ROUTES = (
    (re.compile(r'^/api/v1/listings/'), 'lots'),
    (re.compile(r'^/api/v1/lots/'), 'lots'),
    # Only the list and the card by pk. VIN endpoints (decode, report, registry) do not belong to the lots module.
    (re.compile(r'^/api/v1/vehicles/(\d+/)?$'), 'lots'),
    (re.compile(r'^/api/v1/b2b/'), 'b2b'),
    (re.compile(r'^/api/v1/dealers/'), 'dealers'),
    # The first match wins: the parts of the directory stand before the whole of it.
    (re.compile(r'^/api/v1/services/open-requests/(\d+/)?photos/'), 'service_feed_photos'),
    (re.compile(r'^/api/v1/services/(open-requests|feed|offers)/|^/api/v1/services/requests/\d+/outcome/'),
     'service_feed'),
    (re.compile(r'^/api/v1/services/me/profile/works/'), 'service_works'),
    (re.compile(r'^/api/v1/services/booking/'), 'service_booking'),
    (re.compile(r'^/api/v1/services/'), 'services'),
    (re.compile(r'^/api/v1/messages/(direct|settings)/'), 'direct_messages'),
    (re.compile(r'^/api/v1/shipments/'), 'shipments'),
    (re.compile(r'^/api/v1/auth/me/shipments/'), 'shipments'),
)


def frozen_module_for(path: str):
    for pattern, module in FROZEN_ROUTES:
        if pattern.match(path):
            return module
    return None


class NulByteQueryMiddleware:
    """NUL byte in a query parameter -> 400 (task 10.16, E3).

    PostgreSQL does not accept \\x00 in strings (ValueError/DataError -> 500) in any filter of a public GET.
    One common place instead of a check in every view; SQLite does not reject NUL, so the check is in code.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        raw = request.META.get('QUERY_STRING', '')
        if '\x00' in raw or '%00' in raw.lower():
            return JsonResponse({'detail': 'Недопустимий символ у параметрах запиту.'}, status=400)
        return self.get_response(request)


class ModuleFlagMiddleware:
    """A disabled module answers 404 to any method and to any user (including staff).

    It sits before authentication and does not touch the DB, except for rare reads of pauses
    (core/switches.py).
    The Django admin (/admin/) is not affected.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        module = frozen_module_for(request.path_info)
        if module is not None and not module_enabled(module):
            return JsonResponse({'detail': 'Not found.'}, status=404)
        return self.get_response(request)


# ─── Section «Оголошення по Україні» (task 6.7) ───
# The only lists of C2C prefixes; core/tests_c2c_flag.py checks them against the urlconf.
C2C_PREFIXES = (
    '/api/v1/local/',
    '/api/v1/deals/',
    '/api/v1/messages/',
    '/api/v1/payments/',
)
# Additionally closed in "seeding" mode (C2C on, posting closed to everyone): their features are fixed in
# WAVE-2.
C2C_SEEDING_CLOSED_PREFIXES = (
    '/api/v1/messages/',
    '/api/v1/deals/',
)
C2C_SEEDING_CLOSED_PATTERNS = (
    re.compile(r'^/api/v1/local/listings/[^/]+/promote/?$'),
)
# Inside the C2C prefixes but not closed by any flag or mode (Q17): the LiqPay callback is always accepted;
# the signature is checked by the view; only the creation of payments is closed.
C2C_OPEN_PATHS = (
    '/api/v1/payments/liqpay/callback/',
)
# Mixed APIs: lots and C2C on the same endpoints; closed in the service by link type, not by prefix.
MIXED_API_PREFIXES = (
    '/api/v1/favorites/',
    '/api/v1/reports/',
    '/api/v1/saved-searches/',
)

_MULTI_SLASH = re.compile(r'/{2,}')


def _normalize(path: str) -> str:
    """Lower case and collapsed slashes: a bypass such as `/API/v1//local/` must not slip past the prefix."""
    return _MULTI_SLASH.sub('/', path).lower()


def _under(path: str, prefix: str) -> bool:
    """A path inside the prefix; the prefix itself without a trailing slash also counts."""
    return path.startswith(prefix) or path + '/' == prefix


# 9.71: with masters and direct messages on, direct dialogs work also while the C2C section or posting is closed.
# start/ (dialogs about ads) stays closed; the views then list, count and open only direct dialogs.
DIRECT_MESSAGE_PREFIXES = tuple(
    f'/api/v1/messages/{name}/' for name in ('direct', 'settings', 'conversations', 'photos', 'unread-count'))


def _direct_dialogs_path(path: str) -> bool:
    return (
        any(_under(path, prefix) for prefix in DIRECT_MESSAGE_PREFIXES)
        and module_enabled('services') and module_enabled('direct_messages')
    )


# Own payments: history, status and receipt. The rest of the API has a name of its own under the same prefix.
_OWN_PAYMENTS = re.compile(r'^/api/v1/payments/(?!liqpay/|config/)[^/]+/(receipt/)?$')


def _own_payments_path(path: str) -> bool:
    """9.36: a pause of the section does not hide from people what they have paid; the environment does."""
    return bool(_OWN_PAYMENTS.match(path)) and c2c_in_environment()


def c2c_closed_reason(path: str):
    """'section' (section disabled), 'seeding' (seeding mode) or None if the C2C flags do not close the path."""
    path = _normalize(path)
    if not any(_under(path, p) for p in C2C_PREFIXES):  # first: other paths do not look the flags up
        return None
    if path in C2C_OPEN_PATHS or _direct_dialogs_path(path) or _own_payments_path(path):
        return None
    if not c2c_enabled():
        return 'section'
    if not c2c_public_posting_enabled():
        if any(_under(path, p) for p in C2C_SEEDING_CLOSED_PREFIXES) or any(
            pat.match(path) for pat in C2C_SEEDING_CLOSED_PATTERNS
        ):
            return 'seeding'
    return None


class C2CFlagMiddleware:
    """C2C section: a disabled section or "seeding" mode answers 404 to any method for any user (and staff).

    Sits after CommonMiddleware and before authentication; the DB is touched only for rare reads of pauses
    (core/switches.py). The Django admin (/admin/) is not affected.

    What is closed by what (C2C_ENABLED=false / C2C_ENABLED=true and C2C_PUBLIC_POSTING_ENABLED=false
    "seeding"):

    | Endpoint | Closed by middleware | In service / permission | Not affected |
    |---|---|---|---|
    | /api/v1/local/* (catalogue, card, ...) | C2C off | - | open in seeding |
    | /api/v1/local/listings/<id>/promote/ | C2C off and seeding | PAYMENTS_ENABLED (404) | - |
    | /api/v1/local/* write (posting, photos, VIN) | C2C off | CanPostLocalListing (403, seeding) | - |
    | /api/v1/messages/*, deals/* | C2C off and seeding | - | - |
    | messages/direct, settings, conversations, ... | - | DIRECT_MESSAGES_ENABLED (9.71) | personal only |
    | /api/v1/payments/liqpay/checkout/ | C2C off | PAYMENTS_ENABLED (404) | - |
    | /api/v1/payments/liqpay/callback/ | never (C2C_OPEN_PATHS, Q17) | 503 without key | always open |
    | /api/v1/favorites/* (listing_type=local) | - | favorites.views: 404 when C2C off / seeding | lots work |
    | /api/v1/saved-searches/* (kind=local) | - | saved_searches.kinds: 404 | kind=lot (LOTS) |
    | /api/v1/reports/ (complaint about C2C) | - | reports.serializers: 404 | lots work |
    | Celery: check_saved_searches, warn_expiring_listings, expire_listings | - | early return | - |
    | pricing, listings, shipments, users, leads, site-settings, admin/ | - | - | yes |
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if c2c_closed_reason(request.path_info) is not None:
            return JsonResponse({'detail': 'Not found.'}, status=404)
        return self.get_response(request)
