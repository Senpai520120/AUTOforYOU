"""Middleware проекта: ModuleFlagMiddleware (заморозка модулей, задача 2.8) и C2CFlagMiddleware (раздел C2C, 6.7)."""
import re

from django.http import JsonResponse

from core.c2c import c2c_enabled, c2c_in_environment, c2c_public_posting_enabled
from core.modules import module_enabled

# (regex пути, модуль). Порядок не важен: срабатывает первое совпадение.
# Это единственный список замороженных префиксов; тест core/tests_module_flags.py сверяет его с urlconf.
FROZEN_ROUTES = (
    (re.compile(r'^/api/v1/listings/'), 'lots'),
    (re.compile(r'^/api/v1/lots/'), 'lots'),
    # Только список и карточка по pk. VIN-эндпоинты (decode, report, registry) модулю лотов не принадлежат.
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
    """NUL-байт в query-параметре -> 400 (задача 10.16, E3).

    PostgreSQL не принимает \\x00 в строках (ValueError/DataError -> 500) в любом фильтре публичного GET.
    Одно общее место вместо проверки в каждом view; SQLite NUL не отвергает, поэтому проверка на уровне кода.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        raw = request.META.get('QUERY_STRING', '')
        if '\x00' in raw or '%00' in raw.lower():
            return JsonResponse({'detail': 'Недопустимий символ у параметрах запиту.'}, status=400)
        return self.get_response(request)


class ModuleFlagMiddleware:
    """Выключенный модуль отвечает 404 на любой метод и любому пользователю (включая staff).

    Стоит до аутентификации; в БД не ходит, кроме редкого чтения пауз (core/switches.py). Админка Django (/admin/) не затрагивается.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        module = frozen_module_for(request.path_info)
        if module is not None and not module_enabled(module):
            return JsonResponse({'detail': 'Not found.'}, status=404)
        return self.get_response(request)


# ─── Раздел «Оголошення по Україні» (задача 6.7) ──────────────────────────────
# Единственные списки C2C-префиксов; тест core/tests_c2c_flag.py сверяет их с urlconf.
C2C_PREFIXES = (
    '/api/v1/local/',
    '/api/v1/deals/',
    '/api/v1/messages/',
    '/api/v1/payments/',
)
# Дополнительно закрыто в режиме «засев» (C2C включён, подача для всех закрыта): их фичи чинятся на ВОЛНЕ-2.
C2C_SEEDING_CLOSED_PREFIXES = (
    '/api/v1/messages/',
    '/api/v1/deals/',
)
C2C_SEEDING_CLOSED_PATTERNS = (
    re.compile(r'^/api/v1/local/listings/[^/]+/promote/?$'),
)
# Внутри C2C-префиксов, но не закрывается ни флагом, ни режимом (Q17): callback LiqPay всегда принимается,
# подпись проверяет view; закрывается только создание оплат.
C2C_OPEN_PATHS = (
    '/api/v1/payments/liqpay/callback/',
)
# Смешанные API: лоты и C2C в одних эндпоинтах, закрываются в сервисе по типу связи, а не префиксом.
MIXED_API_PREFIXES = (
    '/api/v1/favorites/',
    '/api/v1/reports/',
    '/api/v1/saved-searches/',
)

_MULTI_SLASH = re.compile(r'/{2,}')


def _normalize(path: str) -> str:
    """Нижний регистр и схлопнутые слэши: обход вида `/API/v1//local/` не должен проскочить мимо префикса."""
    return _MULTI_SLASH.sub('/', path).lower()


def _under(path: str, prefix: str) -> bool:
    """Путь внутри префикса; сам префикс без завершающего слэша тоже считается."""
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
    """'section' (раздел выключен), 'seeding' (режим «засев») или None, если C2C-флаги путь не закрывают."""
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
    """Раздел C2C: выключенный раздел или режим «засев» отвечают 404 на любой метод любому пользователю (и staff).

    Стоит после CommonMiddleware и до аутентификации; БД - только редкое чтение пауз (core/switches.py). Админка Django (/admin/) не затрагивается.

    Что закрыто чем (C2C_ENABLED=false / C2C_ENABLED=true и C2C_PUBLIC_POSTING_ENABLED=false «засев»):

    | Эндпоинт                                  | Закрыто middleware                 | В сервисе / permission            | Не затрагивается |
    |-------------------------------------------|------------------------------------|-----------------------------------|------------------|
    | /api/v1/local/* (каталог, карточка, ...)  | C2C off                            | -                                 | в засеве открыто |
    | /api/v1/local/listings/<id>/promote/      | C2C off и засев                    | PAYMENTS_ENABLED (404)            | -                |
    | /api/v1/local/* write (подача, фото, VIN) | C2C off                            | CanPostLocalListing (403, засев)  | -                |
    | /api/v1/messages/*, deals/*               | C2C off и засев                    | -                                 | -                |
    | messages/direct|settings|conversations|…  | открыты при SERVICES_ENABLED и DIRECT_MESSAGES_ENABLED (9.71): только личные диалоги |
    | /api/v1/payments/liqpay/checkout/         | C2C off                            | PAYMENTS_ENABLED (404)            | -                |
    | /api/v1/payments/liqpay/callback/         | никогда (C2C_OPEN_PATHS, Q17)      | подпись, 503 без ключа/режим off  | всегда открыт    |
    | /api/v1/favorites/* (listing_type=local)  | -                                  | favorites.views: 404 C2C off/засев | лоты работают    |
    | /api/v1/saved-searches/* (kind=local)     | -                                  | saved_searches.kinds: 404         | kind=lot (LOTS)  |
    | /api/v1/reports/ (жалоба на C2C)          | -                                  | reports.serializers: 404          | лоты работают    |
    | Celery: check_saved_searches, warn_expiring_listings, expire_listings | -      | ранний возврат                    | -                |
    | pricing, listings, shipments, users, leads, site-settings, admin/       | -    | -                                 | да               |
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if c2c_closed_reason(request.path_info) is not None:
            return JsonResponse({'detail': 'Not found.'}, status=404)
        return self.get_response(request)
