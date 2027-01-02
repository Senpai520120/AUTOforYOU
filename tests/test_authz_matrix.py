"""Common matrix of 401/403/404 rights for all API endpoints (task 1.11, brief §3).

One `Case` row = one (url_name, method). Separate test methods are generated for each row (DB rollback between
them,
fixtures are built once in setUpTestData):

- anon: anonymous -> 401, data unchanged;
- other: another user -> the code from the row (403/404; for "own" endpoints - 200
  over THEIR OWN data), the owner's data unchanged, no foreign ids or markers in the response;
- owner: the owner -> the code from the row (and their id is in the list);
- role_<role>: staff/broker/moderator/admin/dealer/unverified - the code from the row's `roles`;
- csrf: the same owner with a cookie session and WITHOUT X-CSRFToken -> 403, data unchanged.

The completeness test walks `get_resolver()`: a private view without a row in the matrix (and not in the
whitelist
of public ones) fails the test with the URL name. Rows marked "waiting for task N" are flagged in `note`.
Factories - tests/factories.py. Rules and the table "brief §3 -> test" - docs/BACKEND_TESTS.md.
"""
import shutil
import tempfile
import unittest
import unittest.mock
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import NoReverseMatch, URLPattern, URLResolver, get_resolver, path, reverse
from django.utils import timezone
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import APIView

from deals.models import Deal, Review
from deals.services import confirm_deal, propose_deal
from favorites.models import Favorite
from leads.models import DealActual, Lead, LeadNote, LeadReminder
from leads.services import create_lead
from local_listings.models import DealerFeed, DealerPage, LocalListing, LocalListingImage
from messaging.models import ContactBlock, Conversation, Message, MessageImage, MessagingPreference
from messaging.services import get_or_create_conversation
from metrics.views import IsInternalSsr
from notifications.models import Notification, NotificationPreference
from payments.models import Payment
from pricing.models import Calculation
from reports.models import Report
from saved_searches.models import SavedSearch
from services.models import (
    Booking,
    BookingSlot,
    OpenRequest,
    OpenRequestPhoto,
    ProContactView,
    ProPhoto,
    ProProfile,
    ProReview,
    RequestOffer,
    SavedMaster,
    ServiceCategory,
    ServiceRequest,
    WorkCard,
)
from shipments.models import Shipment
from site_settings.models import SiteSettings
from tests.base import CleanCacheTestCase
from tests.factories import (
    REQUIRED_SPECS,
    TEST_PASSWORD,
    auth_client,
    catalog_ids,
    make_admin_role,
    make_broker,
    make_dealer,
    make_local_listing,
    make_moderator,
    make_offer,
    make_open_request,
    make_photo,
    make_pro,
    make_staff,
    make_user,
)
from tests.test_uploads import image_bytes
from users.jwt import VersionedRefreshToken
from users.models import CustomUser, DealerApplication, EmailChangeRequest, ExternalIdentity, TrustedShop, UserSession

API = 'api/v1/'

# --------------------------------------------------------------------------------------
# Whitelist of public endpoints (23-D34). A new entry only with a justification.
# --------------------------------------------------------------------------------------
PUBLIC = {
    # login/registration/password reset: a guest by definition (protection - captcha, limits, lockout)
    'auth-register': 'регистрация',
    'auth-verify-email': 'ссылка из письма, токен в теле',
    'auth-config': 'публичная конфигурация без секретов',
    'auth-email-change-confirm': 'ссылка из письма на новый адрес, одноразовый токен в теле (9.15)',
    'auth-email-change-cancel': 'ссылка из письма на старый адрес, одноразовый токен в теле (9.15)',
    'auth-email-change-undo': 'ссылка из письма на прежний адрес после смены, одноразовый токен в теле (9.15)',
    'auth-csrf': 'выдача CSRF-cookie',
    'token-obtain': 'вход',
    'token-refresh': 'refresh из cookie/тела (CSRF для cookie)',
    'token-logout': 'выход идемпотентен, чужой refresh не отзывается (01-S13)',
    'auth-password-reset': 'запрос сброса, всегда одинаковый ответ',
    'auth-password-reset-confirm': 'токен из письма',
    # SSO-1 (Keycloak): browser redirects of a guest; protection - state/nonce/PKCE in a signed cookie, login
    # limit
    'auth-oidc-start': 'начало входа через Keycloak, ничего не выдаёт',
    'auth-oidc-callback': 'возврат из Keycloak; без cookie start и верного id_token - отказ (users/tests_oidc.py)',
    'auth-oidc-logout': 'выход идемпотентен, только свои cookie',
    # Google and Telegram (9.68): navigations of a guest, protected like the Keycloak ones (users/tests_social.py)
    'auth-external-start': 'start of a sign-in, gives nothing away',
    'auth-external-callback': 'refused without the signed flow cookie, state and a valid id_token',
    'auth-google-signup': 'only for the holder of the signed cookie set by the Google callback; CSRF, captcha, limit',
    'auth-telegram-signup': 'only for the holder of the signed cookie set by the Telegram callback; CSRF, captcha, limit',
    # public catalog and calculation
    'vehicle-list': 'каталог',
    'vehicle-detail': 'каталог',
    'vin-decode': 'публичная расшифровка VIN',
    'vehicle-safety-rating': 'публичные оценки краш-тестов NHTSA по марке/модели/году, без ПДн (9.86)',
    'vehicle-recalls': 'публичные отзывные кампании NHTSA по марке/модели/году, без ПДн (9.61)',
    'pricing-calculate': 'калькулятор',
    'pricing-rates': 'ставки: ждёт задачу 2.6 - по Q8 суммы должны видеть только staff/broker (см. PricingRatesAwaiting26)',
    'listing-list': 'каталог',
    'listing-detail': 'каталог',
    'local-tariffs': 'тарифы',
    'local-sold-where-options': 'справочник вариантов опроса «Де продали?» (4.3a)',
    'local-vin-prefill': 'подсказка по VIN',
    'local-regions': 'справочник',
    'local-makes': 'catalogue of makes (8.1), no personal data',
    'local-models': 'catalogue of models (8.1), no personal data',
    'local-hub': 'counts and price range of public ads of a make, model or city page (9.9), no personal data',
    'local-hubs': 'addresses of those pages for the sitemap (9.9)',
    'local-listing-import-estimate': 'import estimate of an active ad (4.12), no seller data',
    'local-listing-registry': 'summary of an active ad (9.62): no VIN, no dates of operations',
    'local-listing-view': 'anonymous view counter (8.8), always 204, no personal data',
    'local-cities': 'справочник',
    'instagram-photo': 'photo of a published ad for Meta (5.6): signed short-lived token, 404 otherwise (instagram/tests.py)',
    'local-seller': 'публичная страница продавца (8.6): имя через public_display_name, без email/телефона; 404 для удалённых',
    'local-dealer': 'public page of a verified dealer (9.21): no email or phone, 404 unless published and live',
    'local-dealers': 'addresses of the dealer pages for the sitemap (9.21): slug and date only',
    'local-city-search': 'справочник: поиск населённого пункта (8.2), лимит city_search',
    'local-config': 'лимиты формы объявления из настроек (4.2), без ПДн',
    'seller-rating': 'публичный рейтинг, 404 без активных объявлений (06-S12)',
    'site-settings': 'публичные настройки сайта',
    'content-how-it-works': 'публичные тексты «Як працює пригон» (2.13): только активные записи, без служебных полей',
    'content-prices': 'public price list (13.28): active rows only, no PII',
    'content-cases': 'public plan-versus-fact cases (13.23): consented and active only, no PII or consent fields',
    'content-faq': 'публичный FAQ (2.13): только активные записи, без служебных полей',
    'content-blog': 'public blog list (9.31): published articles only, no author or service fields',
    'content-blog-post': 'public blog article (9.31): published only, 404 otherwise',
    'landing-ad-detail': 'public ad page (9.30): published only, 404 otherwise, no PII, no DB writes',
    'landing-list': 'публичный список страниц моделей (2.16): slug, марка, модель, итог; без ПДн и записи в БД',
    'landing-detail': 'публичная страница модели с расчётом (2.16): только опубликованные, 404 иначе, без записи в БД',
    'landing-selection-list': 'public selections of model pages (13.24): published only, no PII, no DB writes',
    'landing-selection-detail': 'public selection with model totals (13.24): 404 unless published and full enough',
    'content-article': 'публичная пояснительная страница (13.21): только опубликованная, 404 иначе, без служебных полей',
    'pricing-shared-calculation': 'saved snapshot by a random 43-character token, allowlisted fields, own throttle (9.24)',
    'pricing-price-table': 'публичная таблица «двигатель × год» (12.2): расчётные суммы без записи в БД и ПДн',
    # directory of masters (9.63)
    'service-categories': 'reference list with counters of published masters',
    'service-catalog-cities': 'cities that have published masters',
    'service-regions': 'reference list',
    'service-region-cities': 'reference list',
    'service-places': 'reference list',
    'service-pros': 'catalogue: published masters only, no phone',
    'service-pro': 'published master, no phone; 404 otherwise',
    'service-pro-reviews': 'published reviews, the author through public_display_name',
    'lead-create': 'заявка от гостя: капча, honeypot, лимит (2.1a)',
    'message-create': 'звернення з форми на /contacts: капча, honeypot, лимит (9.37)',
    'email-options': 'что показывать в формах: настроена ли почта и текст согласия на рассылку из админки; без ПДн (10.14)',
    'send-calculation': 'письмо с расчётом по фиксированному шаблону: капча, лимиты на IP и адрес, чужой расчёт 404 (10.14)',
    'monitoring-client-errors': 'отчёт об ошибке фронтенда: без сессии, только запись в мониторинг, лимит на IP (7.6)',
    'metrics-event': 'дневной счётчик без ПДн: whitelist двух ключей, без сессии, лимит (8.7)',
    # not session/JWT, but signature/secret
    'liqpay-callback': 'подпись LiqPay (SHA1), csrf_exempt',
    'unsubscribe': 'отписка одной ссылкой (4.9): без сессии и CSRF, доступ по подписанному токену, одинаковый 400 на любой сбой, лимит unsubscribe; GET состояния не меняет',
    'payments-config': 'публичная конфигурация оплаты (4.1a): enabled/configured/sandbox, без секретов',
    'telegram-webhook': 'секрет X-Telegram-Bot-Api-Secret-Token (plain View)',
    # legacy 'calculator' and 'car-list' are connected only when LEGACY_CARS_API_ENABLED (2.8, disabled by
    # default)
}
# Called by our own Next.js server with X-Internal-SSR-Key, never by a user (12.6, metrics/tests_agent_traffic.py).
INTERNAL = {'metrics-agent'}
# Public methods of mixed views (the other methods must be in the matrix).
PUBLIC_METHODS = {
    'local-listing-list': {'get'},
    'local-listing-detail': {'get'},
    # 4.5a: a guest gets the phone of an ACTIVE listing after a captcha and within the daily limit by IP hash
    'local-listing-contact': {'post'},
}
HANDLER_METHODS = ('get', 'post', 'put', 'patch', 'delete')


@dataclass
class Case:
    name: str                                   # url_name
    method: str                                 # get/post/put/patch/delete
    kwargs: Callable[[Any], dict] = lambda c: {}    # noqa: E731 - kwargs for reverse
    payload: Callable[[Any], Any] | dict | None = None
    fmt: str = 'json'
    query: str = ''
    owner: str = 'a'                            # who is the "owner" (key ctx.u)
    owner_code: int = 200
    other: int = 404                            # code for an outsider (ctx.u['b'])
    roles: dict = field(default_factory=dict)   # role -> code
    state: Callable[[Any], Any] | None = None   # snapshot of owner data (must not change)
    ids: Callable[[Any], set] | None = None     # ids of the owner's objects in the list
    forbid: Callable[[Any], list] | None = None  # owner markers that are not in the response to an outsider
    variant: str = ''
    csrf: bool = True
    note: str = ''

    @property
    def cid(self):
        base = f'{self.name}__{self.method}' + (f'__{self.variant}' if self.variant else '')
        return base.replace('-', '_')


# ----------------------------- state snapshots --------------------------------------
def _vals(qs, *fields):
    return list(qs.order_by('pk').values_list('pk', *fields))


def st_user(c):
    return list(CustomUser.objects.filter(pk=c.u['a'].pk).values_list(
        'password', 'session_version', 'first_name', 'last_name', 'phone', 'telegram_id', 'role',
        'deletion_scheduled_at', 'deleted_at', 'email'))


def st_avatar(c):
    return list(CustomUser.objects.filter(pk=c.u['a'].pk).values_list('avatar', 'avatar_thumbnail'))


def st_account(c):
    return [_vals(UserSession.objects.filter(user=c.u['a']), 'sid'),
            _vals(EmailChangeRequest.objects.filter(user=c.u['a']), 'new_email')]


def st_identities(c):
    return _vals(ExternalIdentity.objects.filter(user=c.u['a']), 'provider', 'subject')


def st_shops(c):
    return _vals(TrustedShop.objects.filter(owner=c.u['a']), 'name', 'type', 'contacts', 'rating', 'notes')


def st_apps(c):
    return _vals(DealerApplication.objects.filter(user=c.u['a']), 'status', 'company_name')


def st_deals(c):
    return (
        _vals(Deal.objects.all(), 'status'),
        _vals(Review.objects.all(), 'rating'),
        _vals(LocalListing.objects.filter(owner=c.u['a']), 'status'),
    )


def st_msgs(c):
    return _vals(Message.objects.filter(conversation_id=c.conv), 'text', 'read_at')


def st_direct_choice(c):
    return _vals(MessagingPreference.objects.filter(user=c.u['a']), 'direct_messages')


def st_notifs(c):
    return _vals(Notification.objects.filter(user=c.u['a']), 'is_read')


def st_notif_settings(c):
    return _vals(NotificationPreference.objects.filter(user=c.u['a']), 'muted')


def st_calc_link(c):
    return _vals(Calculation.objects.filter(pk=c.calc), 'share_token')


def st_favs(c):
    return _vals(Favorite.objects.filter(user=c.u['a']))


def st_blocks(c):
    return _vals(ContactBlock.objects.all(), 'blocker_id', 'blocked_id')


def st_searches(c):
    return _vals(SavedSearch.objects.filter(user=c.u['a']), 'name', 'filters', 'notify')


def st_listings(c):
    return _vals(LocalListing.objects.filter(owner=c.u['a']), 'status', 'price', 'description')


def st_all_listings(c):
    return _vals(LocalListing.objects.all(), 'status', 'owner_id')


def _csv_payload(c):
    header = ('make,model,year,mileage_km,fuel_type,transmission,body_type,drive_type,color,customs_cleared,'
              'accident,price,currency,region,city,agreed')
    return {
        'file': SimpleUploadedFile('cars.csv', f'{header}\nНемає,Такої{"," * 14}\n'.encode(), content_type='text/csv'),
        'agreed_to_rules': 'true', 'legal_confirmed': 'true',
    }


def st_feeds(c):
    return _vals(DealerFeed.objects.all(), 'user_id', 'url', 'next_run_at')


def st_images(c):
    return _vals(LocalListingImage.objects.filter(listing__owner=c.u['a']), 'listing_id', 'is_primary', 'position', 'image')


def st_leads(c):
    return _vals(Lead.objects.all(), 'status', 'assigned_to_id', 'partner_status')


def st_lead_tools(c):
    return _vals(LeadNote.objects.all(), 'text'), _vals(LeadReminder.objects.all(), 'status', 'remind_at')


def st_deal_actual(c):
    return _vals(DealActual.objects.all(), 'other_usd')


def st_payments(c):
    return _vals(Payment.objects.filter(user=c.u['a']), 'status', 'amount')


def st_pro(c):
    return (
        _vals(ProProfile.objects.filter(user=c.u['a']), 'status', 'display_name', 'phone', 'content_revision'),
        _vals(ProPhoto.objects.filter(profile__user=c.u['a']), 'caption'),
        _vals(WorkCard.objects.filter(profile__user=c.u['a']), 'text', 'price_uah', 'position'),
    )


def st_service_requests(c):
    return (
        _vals(ServiceRequest.objects.filter(pk__in=c.service_requests), 'status'),
        _vals(ProReview.objects.all(), 'text', 'reply'),
    )


def st_request_photos(c):
    return _vals(OpenRequestPhoto.objects.all(), 'request_id')


def st_booking(c):
    return _vals(BookingSlot.objects.all(), 'starts_at'), _vals(Booking.objects.all(), 'status')


def st_feed(c):
    return (
        _vals(OpenRequest.objects.filter(pk__in=c.open_requests), 'status', 'expires_at'),
        _vals(RequestOffer.objects.filter(request__in=c.open_requests), 'status', 'price_uah'),
        _vals(ServiceRequest.objects.filter(pk__in=c.service_requests), 'client_outcome'),
        _vals(ProProfile.objects.all(), 'notify_open_requests'),
    )


def st_dealer_pages(c):
    return _vals(DealerPage.objects.all(), 'status', 'name', 'logo', 'content_revision')


def st_saved_masters(c):
    return _vals(SavedMaster.objects.filter(user=c.u['a']), 'profile_id')


def _lead_ids(c):
    return {c.lead}


def _ids(*attrs):
    return lambda c: {getattr(c, a) for a in attrs}


LISTING_PAYLOAD = lambda c: {  # noqa: E731
    **REQUIRED_SPECS, **catalog_ids('Toyota', 'Camry'), 'year': 2020, 'mileage_km': 50000, 'engine_cc': 2500,
    'fuel_type': 'petrol', 'transmission': 'auto', 'body_type': 'sedan', 'condition': 'used',
    'price': '500000', 'currency': 'UAH', 'price_type': 'fixed', 'region': c.region,
    'city': c.city, 'description': 'Тест', 'contact_phone': '+380501234567', 'agreed_to_rules': True, 'legal_confirmed': True,
}

BROKER_ROLES = {'moderator': 403, 'staff': 403, 'dealer': 403, 'admin': 200}
LEAD_URL = lambda c: {'pk': c.lead}  # noqa: E731

MATRIX: list[Case] = [
    # ---- account (1.3, 1.6, 1.7, 1.8) ------------------------------------------------
    Case('auth-verify-email-resend', 'post', other=200, state=st_user,
         note='повторное письмо - только себе'),
    Case('token-logout-all', 'post', other=200, state=st_user,
         note='«выйти везде» отзывает только сессии вызвавшего (session_version чужого не меняется)'),
    Case('auth-password-change', 'post', other=200, state=st_user,
         payload={'old_password': TEST_PASSWORD, 'new_password': 'N3w-Str0ng-Pass-77',
                  'new_password2': 'N3w-Str0ng-Pass-77'},
         note='пароль меняется только у вызвавшего'),
    Case('auth-profile', 'get', other=200, forbid=lambda c: [c.u['a'].email]),
    Case('auth-profile', 'patch', other=200, state=st_user, payload={'first_name': 'Змінено'}),
    Case('auth-profile', 'put', other=200, state=st_user,
         payload={'first_name': 'Змінено', 'last_name': 'Тест', 'phone': '+380501112233'}),
    Case('auth-profile', 'delete', owner_code=202, other=202, state=st_user, payload={'password': TEST_PASSWORD},
         note='удаление ставится только своему аккаунту (пароль - свой)'),
    Case('auth-profile-cancel-deletion', 'post', other=200, state=st_user,
         note='отмена - только своего удаления'),
    Case('auth-profile-avatar', 'post', other=200, state=st_avatar, fmt='multipart',
         payload=lambda c: {'image': make_photo(side=256)}, note='фото завантажується лише своє'),
    Case('auth-profile-avatar', 'delete', other=200, state=st_avatar, note='прибирається лише своє фото'),
    Case('me-export', 'get', other=200, forbid=lambda c: [c.u['a'].email, 'СТО Секрет', 'Іван'],
         note='выгрузка только своих данных'),

    # ---- OpenAPI and documentation (7.2, 01-S15): admin role only; API_DOCS_PUBLIC=true opens it to everyone
    Case('schema', 'get', owner='admin', other=403, roles={'staff': 403, 'broker': 403, 'admin': 200}),
    Case('swagger-ui', 'get', owner='admin', other=403, roles={'staff': 403, 'admin': 200}),
    Case('redoc', 'get', owner='admin', other=403, roles={'staff': 403, 'admin': 200}),

    # ---- change of email and list of logins (9.15): someone else's request and session are not visible or
    # changed
    Case('me-email', 'get', other=200, forbid=lambda c: ['next.a@test.com']),
    Case('me-email', 'post', owner_code=400, other=400, state=st_account,
         payload={'password': 'wrong', 'new_email': 'taken.over@test.com'}, note='без пароля смены нет'),
    Case('me-email', 'delete', owner_code=204, other=204, state=st_account, note='отмена - только своей заявки'),
    Case('me-sessions', 'get', other=200, ids=_ids('session')),
    Case('me-sessions-end-others', 'post', owner_code=403, other=403, state=st_account,
         note='одного access мало: нужен refresh той же сессии'),
    Case('me-session-detail', 'delete', kwargs=lambda c: {'pk': c.session}, owner_code=204, state=st_account),

    # ---- ways to sign in (9.68): everyone sees and removes only their own
    Case('me-identities', 'get', other=200, forbid=lambda c: ['authz-google-sub']),
    Case('me-identity-connect', 'post', kwargs=lambda c: {'provider': 'google'}, other=200, state=st_identities,
         payload={'password': TEST_PASSWORD}),
    Case('me-identity-disconnect', 'post', kwargs=lambda c: {'provider': 'google'}, owner_code=204,
         state=st_identities, payload={'password': TEST_PASSWORD}),

    Case('me-delete-telegram', 'post', owner_code=400, other=400, state=st_account,
         note='only for an account without a password, confirmed in Telegram (users/tests_telegram_signup.py)'),

    # ---- personal account (23-D6...D9) -------------------------------------------------
    Case('me-calculations', 'get', other=200, ids=_ids('calc')),
    Case('me-shipments', 'get', other=200, ids=_ids('shipment')),
    Case('me-trusted-shops', 'get', other=200, ids=_ids('shop')),
    Case('me-trusted-shops', 'post', owner_code=201, other=201, state=st_shops, payload={'name': 'Нове СТО'}),
    Case('me-trusted-shop-detail', 'get', kwargs=lambda c: {'pk': c.shop}, state=st_shops),
    Case('me-trusted-shop-detail', 'patch', kwargs=lambda c: {'pk': c.shop}, state=st_shops,
         payload={'name': 'Чужое'}),
    Case('me-trusted-shop-detail', 'put', kwargs=lambda c: {'pk': c.shop}, state=st_shops,
         payload={'name': 'Чужое', 'type': 'service', 'rating': 1}),
    Case('me-trusted-shop-detail', 'delete', kwargs=lambda c: {'pk': c.shop}, owner_code=204, state=st_shops),
    Case('pricing-calculation-share', 'post', kwargs=lambda c: {'pk': c.calc}, state=st_calc_link,
         roles={'moderator': 404, 'broker': 404, 'admin': 404}),
    Case('pricing-calculation-share', 'delete', kwargs=lambda c: {'pk': c.calc}, owner_code=204, state=st_calc_link,
         roles={'moderator': 404, 'broker': 404, 'admin': 404}),
    Case('dealer-apply', 'post', owner='e', owner_code=201, other=201, state=st_apps,
         roles={'unverified': 403},
         payload={'company_name': 'ТОВ Тест', 'full_name': 'Іван Петренко', 'contact_phone': '+380501112233',
                  'agreed_to_processing': True, 'confirmed_age_18': True}),
    Case('dealer-application', 'get', other=404, forbid=lambda c: ['Секретна Компанія']),

    # ---- dealer pages (9.21): 'dealer' has a draft, 'salon' a published page; no ids of other people's rows
    Case('local-dealer-contact', 'get', kwargs=lambda c: {'slug': c.dealer_slug}, other=200,
         note='any signed-in user may ask for the phone of a public page, as with sellers and masters'),
    Case('local-my-dealer-page', 'get', owner='dealer', other=403),
    Case('local-my-dealer-page', 'patch', owner='dealer', other=403, state=st_dealer_pages,
         payload={'name': 'Інша назва'}),
    Case('local-my-dealer-logo', 'post', owner='dealer', owner_code=201, other=403, state=st_dealer_pages,
         fmt='multipart', payload=lambda c: {
             'image': SimpleUploadedFile('logo.jpg', image_bytes(), content_type='image/jpeg')}),
    Case('local-my-dealer-logo', 'delete', owner='dealer', other=403, state=st_dealer_pages),
    Case('local-my-dealer-submit', 'post', owner='dealer', other=403, state=st_dealer_pages),
    Case('local-my-dealer-withdraw', 'post', owner='salon', other=403, state=st_dealer_pages),

    # ---- deals (23-D10, 13-S1) ------------------------------------------------------
    Case('deal-list-create', 'get', other=200, ids=_ids('deal_proposed', 'deal_confirmed')),
    Case('deal-list-create', 'post', owner_code=201, other=404, state=st_deals,
         payload=lambda c: {'listing_id': c.listing_deal, 'buyer_id': c.u['c'].pk},
         note='foreign listing is 404 like a missing one (no existence leak), data unchanged'),
    Case('deal-confirm', 'post', kwargs=lambda c: {'pk': c.deal_proposed}, owner='c', other=404,
         state=st_deals, roles={'a': 400}, owner_code=400,
         note='the seller `a` has a deletion scheduled, so even the buyer cannot confirm (success: deals tests)'),
    Case('deal-cancel', 'post', kwargs=lambda c: {'pk': c.deal_proposed}, owner='c', other=404, state=st_deals),
    Case('deal-review', 'post', kwargs=lambda c: {'pk': c.deal_confirmed}, owner='c', owner_code=201, other=404,
         state=st_deals, roles={'a': 400}, payload={'rating': 5, 'text': 'Відмінно'}),
    Case('listing-buyers', 'get', kwargs=lambda c: {'listing_id': c.listing}, other=404,
         roles={'broker': 404, 'moderator': 404, 'staff': 404, 'admin': 200},
         forbid=lambda c: [c.u['c'].email]),

    # ---- messages (23-D11) ----------------------------------------------------------
    Case('msg-start', 'post', owner='c', owner_code=201, other=201, roles={'unverified': 403},
         payload=lambda c: {'listing_type': 'local', 'listing_id': c.listing_free, 'text': 'Доброго дня'},
         state=st_msgs),
    Case('msg-conversations', 'get', other=200, ids=_ids('conv')),
    Case('msg-detail', 'get', kwargs=lambda c: {'pk': c.conv}, other=404, state=st_msgs,
         roles={'broker': 404, 'moderator': 404, 'staff': 404, 'admin': 404},
         note='чужой диалог неотличим от несуществующего (как у сделок)'),
    Case('msg-detail', 'post', kwargs=lambda c: {'pk': c.conv}, owner_code=201, other=404, state=st_msgs,
         roles={'broker': 404, 'moderator': 404, 'staff': 404, 'admin': 404, 'unverified': 403},
         payload={'text': 'Відповідь'}),
    Case('msg-unread-count', 'get', other=200),
    Case('msg-photo', 'get', kwargs=lambda c: {'pk': c.message_photo}, other=404,
         roles={'broker': 404, 'moderator': 404, 'staff': 404, 'admin': 404},
         note='9.14: файл чужого діалогу невідрізнимий від неіснуючого; приватне сховище'),
    Case('msg-block', 'post', kwargs=lambda c: {'pk': c.conv}, other=404, state=st_blocks,
         roles={'broker': 404, 'moderator': 404, 'staff': 404, 'admin': 404}),
    Case('msg-block', 'delete', kwargs=lambda c: {'pk': c.conv}, other=404, state=st_blocks,
         roles={'broker': 404, 'moderator': 404, 'staff': 404, 'admin': 404}),

    Case('msg-direct', 'get', query=lambda c: f'?master={c.pro_public}', other=200),
    Case('msg-direct', 'post', owner_code=201, other=201, roles={'unverified': 403}, state=st_msgs,
         payload=lambda c: {'master': c.pro_public, 'text': 'Доброго дня'},
         note='9.71: писати можна лише власнику публічної сторінки; свій діалог пари, чужі не зачіпаються'),
    Case('msg-settings', 'get', other=200),
    Case('msg-settings', 'put', other=200, state=st_direct_choice, payload={'direct_messages': 'everyone'}),

    # ---- notifications, favorites, saved searches (23-D12, D13) --------------------
    Case('notifications-list', 'get', other=200, ids=_ids('notif')),
    Case('notifications-mark-read', 'post', other=200, state=st_notifs, payload=lambda c: {'id': c.notif},
         note='чужой id: ответ 200, но чужое is_read не меняется'),
    Case('notifications-unread-count', 'get', other=200),
    Case('notifications-settings', 'get', other=200, note='только свои настройки'),
    Case('notifications-settings', 'patch', owner='a', other=200, state=st_notif_settings,
         payload={'groups': {'messages': {'site': False}}}),
    Case('favorites-list', 'get', other=200, ids=_ids('fav')),
    Case('favorites-list', 'post', owner_code=201, other=201, state=st_favs,
         payload=lambda c: {'listing_type': 'local', 'listing_id': c.listing_deal}),
    Case('favorites-list', 'delete', other=200, state=st_favs,
         payload=lambda c: {'listing_type': 'local', 'listing_id': c.listing_fav},
         note='чужой избранный лот: {deleted: false}, запись владельца цела'),
    Case('favorites-status', 'get', other=200,
         query=lambda c: f'?listing_type=local&listing_id={c.listing_fav}'),
    # 4.4 (B3, B4, B15): hidden listings are not added (404, no row), garbage is 400, nothing changes
    Case('favorites-list', 'post', variant='invisible', owner_code=404, other=404, state=st_favs,
         payload=lambda c: {'listing_type': 'local', 'listing_id': c.listing_pending},
         note='pending-объявление нельзя добавить в избранное даже владельцу: 404 и записи нет'),
    Case('favorites-list', 'post', variant='garbage_id', owner_code=400, other=400, state=st_favs,
         payload={'listing_type': 'local', 'listing_id': 'abc'}),
    Case('favorites-list', 'post', variant='unknown_id', owner_code=404, other=404, state=st_favs,
         payload={'listing_type': 'local', 'listing_id': 999999}),
    Case('favorites-list', 'delete', variant='no_type', owner_code=400, other=400, state=st_favs,
         payload=lambda c: {'listing_id': c.listing_fav}),
    Case('favorites-status', 'get', variant='garbage', owner_code=400, other=400,
         query='?listing_type=local&listing_id=abc'),
    Case('saved-searches-list', 'post', variant='bad_filters', owner_code=400, other=400, state=st_searches,
         payload={'name': 'Битий', 'filters': {'year_min': 'abc'}}),
    Case('saved-searches-list', 'get', other=200, ids=_ids('search')),
    Case('saved-searches-config', 'get', other=200, note='общие тексты и лимит, личных данных нет'),
    Case('saved-searches-list', 'post', owner_code=201, other=201, state=st_searches,
         payload={'name': 'Новий', 'filters': {'make': 'Audi'}}),
    Case('saved-searches-detail', 'patch', kwargs=lambda c: {'pk': c.search}, state=st_searches,
         payload={'name': 'Чужое', 'filters': {'make': 'BMW'}}),
    Case('saved-searches-detail', 'delete', kwargs=lambda c: {'pk': c.search}, owner_code=204,
         state=st_searches),
    # GET saved-searches/<pk>/ is not implemented in the view (405) - no row; when a method appears, the
    # completeness test will require it.

    # ---- Telegram (23-D91) -----------------------------------------------------------
    Case('telegram-link-token', 'post', other=200),
    Case('telegram-unlink', 'delete', other=400, state=st_user, payload={'password': TEST_PASSWORD},
         note='у постороннего Telegram не привязан: 400; привязка владельца цела'),

    # ---- containers (13-S2) ----------------------------------------------------------
    Case('shipment-list', 'get', other=200, ids=_ids('shipment'), roles={'admin': 200}),
    Case('shipment-detail', 'get', kwargs=lambda c: {'pk': c.shipment}, other=404,
         roles={'broker': 404, 'moderator': 404, 'staff': 404, 'admin': 200}),
    Case('tracking-event-photo', 'get', kwargs=lambda c: {'pk': c.shipment, 'event_id': c.event}, other=404,
         roles={'broker': 404, 'moderator': 404, 'staff': 404, 'admin': 200}, note='приватное фото (1.10)'),

    # ---- listings Ukraine (23-D14) -------------------------------------------------
    Case('local-listing-list', 'post', owner_code=201, other=201, payload=LISTING_PAYLOAD,
         roles={'unverified': 403}, state=st_listings),
    Case('local-listing-detail', 'patch', kwargs=lambda c: {'pk': c.listing}, other=403, state=st_listings,
         payload={'description': 'Чужое'},
         roles={'broker': 403, 'staff': 403, 'moderator': 200},
         note='решение владельца: модератор через API может править и удалять; в админке delete нет'),
    Case('local-listing-detail', 'patch', kwargs=lambda c: {'pk': c.listing_pending}, other=404, state=st_listings,
         payload={'description': 'Чужое'}, variant='pending',
         note='не-ACTIVE чужое объявление не раскрывается: 404'),
    Case('local-listing-detail', 'delete', kwargs=lambda c: {'pk': c.listing}, owner_code=204, other=403,
         state=st_listings, roles={'broker': 403, 'staff': 403, 'moderator': 204},
         note='решение владельца: модератор через API может править и удалять; в админке delete нет'),
    Case('local-listing-contact', 'get', kwargs=lambda c: {'pk': c.listing}, other=200,
         note='телефон ACTIVE-объявления виден любому вошедшему по дизайну; гостю - POST с капчей (4.5a)'),
    Case('local-listing-contact', 'get', kwargs=lambda c: {'pk': c.listing_pending}, owner_code=404, other=404,
         variant='pending', note='телефон не отдаётся до модерации'),
    Case('local-listing-images', 'post', kwargs=lambda c: {'pk': c.listing}, owner_code=201, other=404,
         state=st_images, fmt='multipart',
         payload=lambda c: {'images': SimpleUploadedFile('p.jpg', image_bytes(), content_type='image/jpeg')},
         roles={'broker': 404, 'staff': 404}),
    Case('local-listing-image-detail', 'patch', kwargs=lambda c: {'pk': c.listing, 'img_id': c.img2}, other=404,
         state=st_images, roles={'broker': 404, 'staff': 404}),
    Case('local-listing-image-detail', 'delete', kwargs=lambda c: {'pk': c.listing, 'img_id': c.img2},
         owner_code=204, other=404, state=st_images, roles={'broker': 404, 'staff': 404}),
    Case('local-listing-image-order', 'put', kwargs=lambda c: {'pk': c.listing}, other=404, state=st_images,
         payload=lambda c: {'ids': [c.img2, c.img1]}, roles={'broker': 404, 'staff': 404}),
    Case('local-listing-image-rotate', 'post', kwargs=lambda c: {'pk': c.listing, 'img_id': c.img2},
         owner_code=400, other=404, state=st_images, roles={'broker': 404, 'staff': 404},
         note='no file behind the row: rights passed (400); 200 - local_listings.tests_photo_order'),
    Case('local-listing-promote', 'post', kwargs=lambda c: {'pk': c.listing}, owner_code=400, other=404,
         state=st_payments, roles={'broker': 404, 'staff': 404, 'moderator': 404},
         note='пустой tariff: права пройдены (400), платёж не создаётся; 201 - local_listings.tests'),
    Case('local-listing-renew', 'post', kwargs=lambda c: {'pk': c.listing}, owner_code=400, other=404,
         state=st_listings, roles={'broker': 404, 'staff': 404, 'moderator': 404},
         note='активное объявление далеко от конца срока: права пройдены (400), срок не меняется (4.3a)'),
    Case('local-listing-registry-operations', 'get', kwargs=lambda c: {'pk': c.listing}, other=404,
         roles={'broker': 404, 'staff': 404}, note='9.62: dates of operations - the owner and moderators only'),
    # ---- CSV import and drafts (9.22): 'b' is not a verified dealer
    Case('local-import-template', 'get', owner='dealer', other=403),
    Case('local-import-check', 'post', owner='dealer', other=403, fmt='multipart', payload=_csv_payload),
    Case('local-import', 'post', owner='dealer', other=403, state=st_all_listings, fmt='multipart',
         payload=_csv_payload),
    Case('local-listing-submit', 'post', kwargs=lambda c: {'pk': c.listing}, owner_code=400, other=404,
         state=st_listings, roles={'broker': 404, 'staff': 404, 'moderator': 404},
         note='не чернетка: права пройдены (400); отправка черновика - local_listings.tests_csv_import'),
    # ---- the dealer's file at an address (9.22): the address is a secret of its owner, no ids in the routes
    Case('local-my-feed', 'get', owner='dealer', other=403, forbid=lambda c: ['feed-key']),
    Case('local-my-feed', 'put', owner='dealer', other=403, state=st_feeds, payload={
        'url': 'https://files.dealer.test/new.csv', 'owns_file': True, 'agreed_to_rules': True,
        'legal_confirmed': True}),
    Case('local-my-feed-run', 'post', owner='dealer', owner_code=202, other=403, state=st_feeds),
    Case('local-my-feed', 'delete', owner='dealer', owner_code=204, other=403, state=st_feeds),
    # ---- the form filled from the dealer's own ad (9.46): reads a text or an address, saves nothing
    Case('local-import-link', 'post', owner='dealer', other=403, payload={'text': 'Skoda 2015, 7500$', 'is_own': True}),
    Case('local-import-link-photo', 'post', owner='dealer', owner_code=400, other=403, payload={'token': 'x'}),
    # ---- dealer limits (9.19)
    Case('local-my-dealer-limit', 'get', owner='dealer', other=403),
    Case('local-drafts-submit', 'post', owner='dealer', other=403, state=st_listings),
    Case('local-my-listings', 'get', other=200, ids=_ids('listing', 'listing_pending')),
    Case('local-my-listing-detail', 'get', kwargs=lambda c: {'pk': c.listing_pending}, other=404,
         roles={'broker': 404, 'staff': 404, 'moderator': 200},
         note='своё объявление с телефоном для редактирования (4.2); модератор - по праву moderate'),
    Case('local-my-listing-stats', 'get', kwargs=lambda c: {'pk': c.listing}, other=404,
         roles={'broker': 404, 'staff': 404, 'moderator': 200},
         note='9.13: daily counters of the own ad; a moderator by the moderate permission'),

    # ---- other ----------------------------------------------------------------------
    Case('vin-report', 'get', kwargs=lambda c: {'vin': 'SHORT'}, owner_code=400, other=400, csrf=False,
         note='любой вошедший (дорогой внешний API; лимит expensive); короткий VIN - до вызова провайдера'),
    Case('vin-registry', 'get', kwargs=lambda c: {'vin': 'SHORT'}, owner_code=400, other=400, csrf=False,
         note='то же'),
    Case('lot-import', 'post', owner='admin', owner_code=400, other=403, payload={},
         roles={'broker': 403, 'moderator': 403, 'staff': 403, 'dealer': 403},
         note='только role=admin; пустое тело - права пройдены (400)'),
    Case('listing-create', 'post', owner='broker', owner_code=400, other=403, payload={},
         roles={'moderator': 403, 'staff': 403, 'dealer': 403, 'admin': 400},
         note='broker и admin (2.8); пустое тело - права пройдены (400)'),
    Case('liqpay-checkout', 'post', owner_code=404, other=404, state=st_payments,
         payload=lambda c: {'order_id': 'authz-checkout-1', 'amount': '10.00', 'currency': 'USD'},
         note='старый checkout закрыт PAYMENTS_LEGACY_CHECKOUT_ENABLED=false (1.15, F2): всем 404, Payment не создаётся'),
    Case('payments-status', 'get', kwargs=lambda c: {'order_id': c.payment_order}, owner_code=200, other=404,
         forbid=lambda c: [c.payment_order], state=st_payments,
         note='4.1a: статус платежа видит только автор (чужой 404); PAYMENTS_ENABLED=true в тестах'),
    Case('payments-receipt', 'get', kwargs=lambda c: {'order_id': c.payment_order}, owner_code=404, other=404,
         forbid=lambda c: [c.payment_order], state=st_payments,
         note='9.14: незавершений платіж - 404 і автору; 200 та чужий 404 - payments.tests_receipt'),
    Case('payments-mine', 'get', other=200, forbid=lambda c: [c.payment_order], state=st_payments,
         note='4.9: список платежей только автора; чужой order_id в ответе постороннему отсутствует; PAYMENTS_ENABLED=true в тестах'),
    Case('report-mine', 'get', other=200, ids=_ids('report'),
         note='9.40: only the complaints of the caller'),
    Case('report-create', 'post', owner_code=400, other=201,
         payload=lambda c: {'listing': c.listing, 'reason': 'spam', 'comment': ''},
         note='4.13: жалоба только на ACTIVE-объявление; на своё - 400'),
    Case('report-create', 'post', owner_code=404, other=404, variant='pending',
         payload=lambda c: {'listing': c.listing_pending, 'reason': 'spam', 'comment': ''},
         note='4.13 (B9): скрытое объявление неотличимо от несуществующего'),
    Case('report-user-create', 'post', owner_code=201, other=404, roles={'unverified': 403},
         payload=lambda c: {'conversation': c.conv, 'reason': 'spam'},
         note='9.26: жалоба из диалога только его участником; чужой диалог неотличим от несуществующего'),
    Case('b2b-board', 'get', owner='dealer', other=403,
         roles={'broker': 403, 'moderator': 403, 'staff': 403, 'admin': 200}),

    # ---- requests to brokers (2.1a, 2.4) --------------------------------------------------
    # ---- directory of masters (9.63); `a` is both a master and a client of the master `c`
    Case('service-pro-contact', 'get', kwargs=lambda c: {'pk': c.pro_public}, other=200,
         note='any signed-in user, limited and logged'),
    Case('service-pro-save', 'post', kwargs=lambda c: {'pk': c.pro_public}, other=201, state=st_saved_masters),
    Case('service-pro-save', 'delete', kwargs=lambda c: {'pk': c.pro_public}, other=200, state=st_saved_masters),
    Case('service-saved', 'get', other=200, ids=_ids('saved_master')),
    Case('service-saved-item', 'delete', kwargs=lambda c: {'pk': c.saved_master}, owner_code=204,
         state=st_saved_masters),
    Case('service-saved-status', 'get', query=lambda c: f'?ids={c.pro_public}', other=200),
    Case('service-my-profile', 'get', other=404),
    Case('service-my-profile', 'patch', other=200, state=st_pro, payload={'description': 'Новий опис'},
         note='a stranger creates his own draft'),
    Case('service-my-profile-submit', 'post', owner_code=400, other=404, state=st_pro, roles={'unverified': 403},
         note='400: already published'),
    Case('service-my-photos', 'post', owner_code=400, other=404, state=st_pro, payload={}, fmt='multipart',
         note='400: no file'),
    Case('service-my-photo', 'patch', kwargs=lambda c: {'pk': c.pro_photo}, state=st_pro, payload={'caption': 'Нове'}),
    Case('service-my-photo', 'delete', kwargs=lambda c: {'pk': c.pro_photo}, owner_code=204, state=st_pro),
    Case('service-my-works', 'post', owner_code=400, other=404, state=st_pro, payload={}, fmt='multipart'),
    Case('service-my-work', 'patch', kwargs=lambda c: {'pk': c.work_card}, state=st_pro, payload={'text': 'Нове'}),
    Case('service-my-work', 'delete', kwargs=lambda c: {'pk': c.work_card}, owner_code=204, state=st_pro),
    # ---- booking calendar (9.74); `a` is a master with a proposal of `c` and a client of `c`; only `c` is public
    Case('service-booking-slots', 'get', other=404),
    Case('service-booking-slots', 'post', owner='c', owner_code=400, other=404, state=st_booking, payload={},
         roles={'unverified': 403}),
    Case('service-booking-slot', 'delete', kwargs=lambda c: {'pk': c.free_slot}, owner_code=204, state=st_booking),
    Case('service-booking-master-slots', 'get', kwargs=lambda c: {'pk': c.pro_public}, other=403),
    Case('service-booking-book', 'post', kwargs=lambda c: {'pk': c.slot_of_c}, owner_code=400, other=404,
         state=st_booking, roles={'unverified': 403}),
    Case('service-booking-mine', 'get', other=200, ids=_ids('booking_out')),
    Case('service-booking-confirm', 'post', kwargs=lambda c: {'pk': c.booking_of_c}, owner='c', state=st_booking),
    Case('service-booking-decline', 'post', kwargs=lambda c: {'pk': c.booking_in}, state=st_booking),
    Case('service-booking-cancel', 'post', kwargs=lambda c: {'pk': c.booking_out}, state=st_booking),
    Case('service-requests', 'get', other=200, ids=_ids('service_out', 'service_done')),
    Case('service-requests', 'post', owner_code=400, other=400, state=st_service_requests, payload={},
         roles={'unverified': 403}),
    Case('service-requests-incoming', 'get', other=200, ids=_ids('service_in')),
    Case('service-request-status', 'post', kwargs=lambda c: {'pk': c.service_in}, state=st_service_requests,
         payload={'status': 'accepted'}),
    Case('service-request-status', 'post', kwargs=lambda c: {'pk': c.service_out}, owner_code=403,
         state=st_service_requests, payload={'status': 'accepted'}, variant='client',
         note='the client cannot accept his own request'),
    Case('service-request-cancel', 'post', kwargs=lambda c: {'pk': c.service_out}, state=st_service_requests),
    Case('service-request-cancel', 'post', kwargs=lambda c: {'pk': c.service_in}, owner_code=403,
         state=st_service_requests, variant='master'),
    Case('service-request-review', 'post', kwargs=lambda c: {'pk': c.service_done}, owner_code=201,
         state=st_service_requests, payload={'quality': 5, 'politeness': 5, 'punctuality': 5}),
    Case('service-review-reply', 'post', kwargs=lambda c: {'pk': c.review_about_a}, state=st_service_requests,
         payload={'reply': 'Дякую'}),
    Case('service-review-report', 'post', kwargs=lambda c: {'pk': c.review_by_a}, owner_code=400, other=201,
         state=st_service_requests, payload={'reason': 'spam'}, roles={'unverified': 403},
         note='400: own review'),
    # ---- feed of requests (9.70); `a` has a request with an offer of `c` and offers a price to `c` as a master
    Case('service-request-outcome', 'post', kwargs=lambda c: {'pk': c.service_done}, state=st_feed,
         payload={'outcome': 'completed'}),
    Case('service-request-outcome', 'post', kwargs=lambda c: {'pk': c.service_in}, owner_code=404, state=st_feed,
         payload={'outcome': 'completed'}, variant='master', note='only the client confirms the job'),
    Case('service-open-requests', 'get', other=200, ids=_ids('open_out')),
    Case('service-open-requests', 'post', owner_code=400, other=400, state=st_feed, payload={},
         roles={'unverified': 403}),
    Case('service-open-request', 'get', kwargs=lambda c: {'pk': c.open_out}),
    Case('service-open-request-extend', 'post', kwargs=lambda c: {'pk': c.open_out}, state=st_feed,
         payload={'days': 1}, roles={'unverified': 403}),
    Case('service-open-request-close', 'post', kwargs=lambda c: {'pk': c.open_out}, state=st_feed),
    Case('service-open-request-offers', 'get', kwargs=lambda c: {'pk': c.open_out}),
    Case('service-open-request-offers', 'get', kwargs=lambda c: {'pk': c.open_in}, owner_code=404, variant='master',
         note='a master never sees the offers of the others'),
    Case('service-offer-choose', 'post', kwargs=lambda c: {'pk': c.open_out, 'offer_pk': c.offer_in}, state=st_feed,
         payload={'contact_phone': '+380671112233', 'agreed_to_share': True}, roles={'unverified': 403}),
    Case('service-feed', 'get', owner='c', ids=_ids('open_free'),
         note='404: not a published master; the profile of `a` is hidden, his deletion is scheduled'),
    Case('service-feed-unseen', 'get', owner='c'),
    Case('service-feed-settings', 'get', owner='c'),
    Case('service-feed-settings', 'patch', owner='c', state=st_feed, payload={'notify_open_requests': False}),
    Case('service-offer-create', 'post', kwargs=lambda c: {'pk': c.open_free}, owner='c', owner_code=201, state=st_feed,
         payload={'price_uah': '900', 'price_type': 'from', 'text': 'Зможу завтра'}, roles={'unverified': 403}),
    Case('service-feed-report', 'post', kwargs=lambda c: {'pk': c.open_free}, owner='c', owner_code=201, state=st_feed,
         payload={'reason': 'spam'}, roles={'unverified': 403}),
    Case('service-open-request-photos', 'post', kwargs=lambda c: {'pk': c.open_out}, owner_code=400, state=st_feed,
         payload={}, fmt='multipart', roles={'unverified': 403}),
    Case('service-open-request-photo', 'get', kwargs=lambda c: {'pk': c.request_photo}),
    Case('service-open-request-photo', 'delete', kwargs=lambda c: {'pk': c.request_photo}, owner_code=204,
         state=st_request_photos),
    Case('service-my-offers', 'get', other=200, ids=_ids('offer_out')),
    Case('service-offer-withdraw', 'post', kwargs=lambda c: {'pk': c.offer_out}, state=st_feed),
    Case('service-offer-withdraw', 'post', kwargs=lambda c: {'pk': c.offer_in}, owner_code=404, state=st_feed,
         variant='client'),

    Case('lead-mine', 'get', other=200, ids=_lead_ids, note='только свои заявки; в ответе нет чужих id'),
    Case('lead-list', 'get', owner='broker', other=403, roles=BROKER_ROLES),
    Case('lead-export', 'get', owner='broker', other=403, roles=BROKER_ROLES, csrf=False),
    Case('lead-detail', 'get', kwargs=LEAD_URL, owner='broker', other=403, roles=BROKER_ROLES),
    Case('lead-detail', 'delete', kwargs=LEAD_URL, owner='broker', owner_code=405, other=403, state=st_leads,
         roles={'moderator': 403, 'staff': 403, 'dealer': 403, 'admin': 405},
         note='удаления заявок нет ни у кого (405); в админке - только superuser (leads.tests)'),
    Case('lead-status', 'post', kwargs=LEAD_URL, owner='broker', other=403, state=st_leads,
         payload={'status': 'in_progress'}, roles=BROKER_ROLES),
    Case('lead-take', 'post', kwargs=LEAD_URL, owner='broker', other=403, state=st_leads, roles=BROKER_ROLES),
    Case('lead-qualification', 'post', kwargs=LEAD_URL, owner='broker', other=403, state=st_leads,
         payload={'q_budget_ok': True}, roles=BROKER_ROLES),
    Case('lead-partner-status', 'post', kwargs=LEAD_URL, owner='broker', other=403, state=st_leads,
         payload={'partner_status': 'thinking'}, roles=BROKER_ROLES),
    # 9.23: the broker's working tools. `state` proves that nobody else writes anything.
    Case('staff-list', 'get', owner='broker', other=403, roles=BROKER_ROLES),
    Case('lead-notes', 'post', kwargs=LEAD_URL, owner='broker', owner_code=201, other=403, state=st_lead_tools,
         payload={'text': 'Нотатка'}, roles={**BROKER_ROLES, 'admin': 201}),
    Case('lead-reminder', 'put', kwargs=LEAD_URL, owner='broker', other=403, state=st_lead_tools,
         payload={'remind_at': (timezone.now() + timedelta(days=1)).isoformat()}, roles=BROKER_ROLES),
    Case('lead-reminder', 'delete', kwargs=LEAD_URL, owner='broker', owner_code=404, other=403, state=st_lead_tools,
         roles={**BROKER_ROLES, 'admin': 404}, note='no open reminder: 404 once past the permission'),
    Case('lead-reminder-done', 'post', kwargs=LEAD_URL, owner='broker', owner_code=404, other=403,
         state=st_lead_tools, roles={**BROKER_ROLES, 'admin': 404}),
    Case('lead-assignee', 'post', kwargs=LEAD_URL, owner='broker', other=403, state=st_leads,
         payload={'assignee': None}, roles=BROKER_ROLES),
    # 9.52: the request of the matrix has no responsible broker and is not delivered.
    Case('lead-actual', 'put', kwargs=LEAD_URL, owner='broker', owner_code=409, other=403, state=st_deal_actual,
         payload={'other_usd': '1'}, roles={**BROKER_ROLES, 'admin': 400}),
]
MATRIX_NAMES = {c.name for c in MATRIX}


# --------------------------------------------------------------------------------------
# Walk over the URL config (completeness test)
# --------------------------------------------------------------------------------------
def iter_named_callbacks(patterns, prefix=''):
    """(name, callback, route) for all API routes (/api/...); name=None for an unnamed route
    (the authz_gaps check catches it as a completeness error). The Django admin is not included here:
    it has its own permission model (AdminRolesTests below)."""
    for p in patterns:
        route = prefix + str(p.pattern)
        if isinstance(p, URLResolver):
            yield from iter_named_callbacks(p.url_patterns, route)
        elif isinstance(p, URLPattern) and route.startswith('api/'):
            yield p.name, p.callback, route


def _view_class(callback):
    return getattr(callback, 'cls', None)


def _effective_permissions(callback):
    cls = _view_class(callback)
    initkwargs = getattr(callback, 'initkwargs', {}) or {}
    return initkwargs.get('permission_classes', cls.permission_classes)


def _handlers(cls):
    allowed = {m.lower() for m in cls.http_method_names}
    return {m for m in HANDLER_METHODS if hasattr(cls, m) and m in allowed}


def authz_gaps(patterns, matrix=None):
    """List of completeness problems: the URL name + what is wrong. An empty list = the matrix is complete."""
    matrix = MATRIX if matrix is None else matrix
    by_name = {}
    for case in matrix:
        by_name.setdefault(case.name, set()).add(case.method)
    problems = []
    seen = set()
    for name, callback, route in iter_named_callbacks(patterns):
        if not name:
            problems.append(f'{route}: маршрут API без name - матрица прав не может его проверить')
            continue
        cls = _view_class(callback)
        seen.add(name)
        if name in INTERNAL:
            if set(_effective_permissions(callback)) != {IsInternalSsr}:
                problems.append(f'{name}: internal endpoint without the IsInternalSsr permission')
            continue
        if name in PUBLIC:
            if cls is not None and issubclass(cls, APIView):
                perms = _effective_permissions(callback)
                if cls.get_permissions is not APIView.get_permissions:
                    problems.append(f'{name}: в белом списке публичных, но get_permissions переопределён - нужна строка матрицы')
                elif perms and not any(issubclass(p, AllowAny) for p in perms):
                    problems.append(f'{name}: в белом списке публичных, но permission_classes не AllowAny')
            continue
        if cls is None or not issubclass(cls, APIView):
            problems.append(f'{name}: не APIView и не в белом списке публичных')
            continue
        if name not in by_name:
            problems.append(f'{name}: приватный эндпоинт без строки в матрице прав')
            continue
        missing = _handlers(cls) - by_name[name] - PUBLIC_METHODS.get(name, set())
        if missing:
            problems.append(f'{name}: нет строк матрицы для методов {sorted(missing)}')
    return problems, seen


class _FakePrivateView(APIView):
    def get(self, request):
        return Response({'ok': True})


urlpatterns = [path('api/fake-private/', _FakePrivateView.as_view(), name='fake-private-endpoint')]


def reverse_any_namespace(name, kwargs):
    """reverse() by name without namespace (b2b:, dealers: etc.)."""
    for ns in ('', *get_resolver().namespace_dict):
        try:
            return reverse(f'{ns}:{name}' if ns else name, kwargs=kwargs)
        except NoReverseMatch:
            continue
    raise NoReverseMatch(name)


# --------------------------------------------------------------------------------------
@override_settings(LIQPAY_PUBLIC_KEY='test_pub', LIQPAY_PRIVATE_KEY='test_priv',
                   GOOGLE_LOGIN_ENABLED=True, GOOGLE_CLIENT_ID='test-client', GOOGLE_CLIENT_SECRET='test-secret',
                   MVS_REGISTRY_ENABLED=True)
class AuthzMatrixTests(CleanCacheTestCase):
    """Tests are generated from MATRIX below."""

    @classmethod
    def setUpClass(cls):
        dirs = [tempfile.mkdtemp(), tempfile.mkdtemp()]
        cls._dirs = dirs
        cls._media_override = override_settings(MEDIA_ROOT=dirs[0], PRIVATE_MEDIA_ROOT=dirs[1])
        cls._media_override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._media_override.disable()
        for d in cls._dirs:
            shutil.rmtree(d, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        s = SiteSettings.load()
        s.partner_name = 'Партнер Тест'
        s.save()
        u = {
            'a': make_user('owner.a@test.com', telegram_id=700000001),
            'b': make_user('other.b@test.com'),
            'c': make_user('party.c@test.com'),
            'e': make_user('fresh.e@test.com'),
            'unverified': make_user('unverified@test.com', verified=False),
            'staff': make_staff('staff.only@test.com'),
            'broker': make_broker('broker@test.com'),
            'moderator': make_moderator('moderator@test.com'),
            'admin': make_admin_role('admin.role@test.com'),
            'dealer': make_dealer('dealer@test.com'),
            'salon': make_dealer('salon@test.com'),
        }
        a, c_user = u['a'], u['c']
        # The owner has a deletion scheduled: someone else's cancel-deletion must not reset it (1.8).
        from django.utils import timezone
        ns = SimpleNamespace(u=u)
        ns.calc = Calculation.objects.create(
            user=a, inputs_snapshot={'make': 'Toyota'}, rates_snapshot={'usd_uah': '41.5'},
            breakdown={'customs': '1000'}, total_usd='9000.50', total_uah='373520.75', share_token='authz-share-token').pk
        shipment = Shipment.objects.create(container_no='MSCU7654321', vessel='Ever Given')
        shipment.watchers.add(a)
        photo = SimpleUploadedFile('port.jpg', image_bytes(), content_type='image/jpeg')
        ns.event = shipment.advance_status(Shipment.Status.LOADING, photo=photo).pk
        ns.shipment = shipment.pk
        ns.session = UserSession.objects.create(user=a, sid='authz-session-a', device='Chrome, Windows').pk
        EmailChangeRequest.objects.create(
            user=a, new_email='next.a@test.com', confirm_hash='authz-c', cancel_hash='authz-x', binding='authz')
        ExternalIdentity.objects.create(user=a, provider='google', subject='authz-google-sub')
        ns.shop = TrustedShop.objects.create(owner=a, name='СТО Секрет', contacts='тел. 050').pk
        DealerApplication.objects.create(
            user=a, company_name='Секретна Компанія', full_name='Власник А',
            contact_phone='+380501110000')
        ns.notif = Notification.objects.create(
            user=a, type='new_message', title='Приватне сповіщення A').pk
        ns.payment_order = Payment.objects.create(
            user=a, order_id='authz-status-1', amount=Decimal('10.00'), currency='UAH').order_id
        ns.report = Report.objects.create(reporter=a, reported_user=c_user, reason='spam', status='reviewed').pk
        ns.search = SavedSearch.objects.create(user=a, name='Пошук A', filters={'make': 'Honda'}).pk

        from tests.factories import make_region_city
        region, city = make_region_city()
        ns.region, ns.city = region.pk, city.pk
        DealerPage.objects.create(user=u['dealer'], name='Чернетка салону', city=city)
        DealerFeed.objects.create(
            user=u['dealer'], url='https://files.dealer.test/cars.csv?token=feed-key', confirmed_at=timezone.now(),
            next_run_at=timezone.now())
        ns.dealer_slug = DealerPage.objects.create(
            user=u['salon'], name='Салон', city=city, slug='salon', status='published').slug
        listing = make_local_listing(a)
        ns.listing = listing.pk
        ns.listing_pending = make_local_listing(a, status=LocalListing.Status.PENDING).pk
        ns.listing_fav = make_local_listing(a).pk
        ns.listing_free = make_local_listing(a).pk
        listing_confirmed = make_local_listing(a)
        listing_deal = make_local_listing(a)
        ns.listing_deal = listing_deal.pk
        ns.img1 = LocalListingImage.objects.create(listing=listing, image='a1.jpg', is_primary=True).pk
        ns.img2 = LocalListingImage.objects.create(listing=listing, image='a2.jpg').pk
        ns.fav = Favorite.objects.create(user=a, local_listing_id=ns.listing_fav).pk

        for lst in (listing, listing_confirmed, listing_deal):
            get_or_create_conversation(c_user, 'local', lst.pk, 'Секретне повідомлення A-C')
        ns.conv = Conversation.objects.get(local_listing=listing).pk
        ns.message_photo = MessageImage.objects.create(
            message=Message.objects.get(conversation_id=ns.conv),
            image=SimpleUploadedFile('m.jpg', image_bytes(), content_type='image/jpeg'),
            thumbnail=SimpleUploadedFile('t.jpg', image_bytes(), content_type='image/jpeg')).pk
        ns.deal_proposed = propose_deal(listing, a, c_user.pk).pk
        deal2 = propose_deal(listing_confirmed, a, c_user.pk)
        confirm_deal(deal2, c_user)
        ns.deal_confirmed = deal2.pk
        # After the confirmation: a seller who asked for deletion cannot have a deal confirmed.
        CustomUser.objects.filter(pk=a.pk).update(deletion_scheduled_at=timezone.now())
        ns.lead = create_lead(user=a, data={
            'name': 'Іван', 'phone': '0671234567', 'contact_method': 'telegram', 'source': 'landing'}).pk

        master_a, master_c = make_pro(a), make_pro(c_user)
        ns.pro_public = master_c.pk
        ns.saved_master = SavedMaster.objects.create(user=a, profile=master_c).pk
        ns.pro_photo = ProPhoto.objects.create(
            profile=master_a, image='services/a.jpg', thumbnail='services/a-t.jpg', caption='Було').pk
        ns.work_card = WorkCard.objects.create(
            profile=master_a, before='services/b.jpg', before_thumbnail='services/bt.jpg', after='services/c.jpg',
            after_thumbnail='services/ct.jpg', text='Було').pk

        def service_request(author, master, status='new'):
            return ServiceRequest.objects.create(
                author=author, master=master, category=ServiceCategory.objects.get(slug='avtoelektryk'),
                contact_phone='+380671112233', consent_at=timezone.now(), status=status)

        def review(row):
            return ProReview.objects.create(request=row, quality=5, politeness=5, punctuality=5, text='Добре').pk

        ns.service_in, ns.service_out = service_request(c_user, master_a).pk, service_request(a, master_c).pk
        ns.service_done = service_request(a, master_c, 'done').pk
        ns.service_requests = [ns.service_in, ns.service_out, ns.service_done]
        ns.review_about_a = review(service_request(c_user, master_a, 'done'))
        ns.review_by_a = review(service_request(a, master_c, 'done'))
        open_out, open_in, open_free = (make_open_request(who) for who in (a, c_user, u['e']))
        ns.open_out, ns.open_in, ns.open_free = open_out.pk, open_in.pk, open_free.pk
        ns.open_requests = [ns.open_out, ns.open_in, ns.open_free]
        ns.offer_in, ns.offer_out = make_offer(open_out, master_c).pk, make_offer(open_in, master_a).pk
        ns.request_photo = OpenRequestPhoto.objects.create(
            request=open_out, image=SimpleUploadedFile('r.jpg', image_bytes(), content_type='image/jpeg'),
            thumbnail=SimpleUploadedFile('rt.jpg', image_bytes(), content_type='image/jpeg')).pk
        def slot(master, days):
            start = timezone.now() + timedelta(days=days)
            return BookingSlot.objects.create(master=master, starts_at=start, ends_at=start + timedelta(hours=1))

        ns.free_slot, ns.slot_of_c = slot(master_a, 1).pk, slot(master_c, 1).pk
        ns.booking_in = Booking.objects.create(slot=slot(master_a, 2), client=c_user).pk
        ProContactView.objects.create(user=a, profile=master_c)
        ns.booking_out = Booking.objects.create(
            slot=slot(master_c, 2), client=a, status='confirmed').pk
        ns.booking_of_c = Booking.objects.create(slot=slot(master_c, 3), client=u['e']).pk
        cls.ctx = ns

    # ---- helpers ---------------------------------------------------------
    def _url(self, case):
        url = reverse_any_namespace(case.name, case.kwargs(self.ctx))
        if case.query:
            url += case.query(self.ctx) if callable(case.query) else case.query
        return url

    def _payload(self, case):
        p = case.payload
        return p(self.ctx) if callable(p) else p

    def _call(self, case, client):
        return getattr(client, case.method)(self._url(case), self._payload(case), format=case.fmt)

    def _client(self, who):
        return APIClient() if who is None else auth_client(self.ctx.u[who])

    @staticmethod
    def _body(resp):
        if resp.streaming:
            return b''.join(resp.streaming_content)
        return resp.content

    def _ids_in(self, resp):
        data = resp.json()
        rows = data.get('results', data) if isinstance(data, dict) else data
        return {r['id'] for r in rows}

    def _run(self, case, who, expected, check_state=True):
        """A call on behalf of `who` with a check of the code and that the owner's data is unchanged."""
        before = case.state(self.ctx) if case.state else None
        resp = self._call(case, self._client(who))
        self.assertEqual(resp.status_code, expected, f'{case.cid} as {who}: {self._body(resp)[:300]!r}')
        if case.state and check_state:
            self.assertEqual(case.state(self.ctx), before, f'{case.cid} as {who}: the data of the owner changed')
        return resp

    # ---- checks ----------------------------------------------------------------
    def check_anon(self, case):
        self._run(case, None, 401)

    def check_other(self, case):
        resp = self._run(case, 'b', case.other)
        if resp.status_code < 400:
            if case.forbid:
                body = self._body(resp).decode()
                for marker in case.forbid(self.ctx):
                    self.assertNotIn(marker, body, f'{case.cid}: a stranger gets the data of others')
            if case.ids:
                self.assertEqual(self._ids_in(resp), set(),
                                 f'{case.cid}: a stranger must see nothing in the list')

    def check_owner(self, case):
        resp = self._run_owner(case)
        if case.ids and resp.status_code < 400:
            self.assertTrue(case.ids(self.ctx) <= self._ids_in(resp), f'{case.cid}: the owner does not see their own objects')

    def _run_owner(self, case):
        resp = self._call(case, self._client(case.owner))
        self.assertEqual(resp.status_code, case.owner_code, f'{case.cid} owner: {self._body(resp)[:300]!r}')
        return resp

    def check_role(self, case, role):
        code = case.roles[role]
        # a role with the permission (2xx) may change data; a refusal (>=400) may not
        self._run(case, role, code, check_state=code >= 400)

    def check_csrf(self, case):
        """A cookie session without X-CSRFToken on an unsafe method -> 403, data untouched."""
        before = case.state(self.ctx) if case.state else None
        client = APIClient(enforce_csrf_checks=True)
        token = VersionedRefreshToken.for_user(self.ctx.u[case.owner]).access_token
        client.cookies[settings.AUTH_COOKIE_ACCESS_NAME] = str(token)
        resp = self._call(case, client)
        self.assertEqual(resp.status_code, 403, f'{case.cid}: without the CSRF header {self._body(resp)[:200]!r}')
        self.assertIn('CSRF', str(resp.json().get('detail', '')), f'{case.cid}: 403 is not from the CSRF check')
        if case.state:
            self.assertEqual(case.state(self.ctx), before)
        # positive control: the same client with a valid token passes CSRF (the owner's code)
        client.cookies['csrftoken'] = 'a' * 64
        client.credentials(HTTP_X_CSRFTOKEN='a' * 64)
        ok = self._call(case, client)
        self.assertEqual(ok.status_code, case.owner_code, f'{case.cid}: with X-CSRFToken {self._body(ok)[:200]!r}')


def _install(cls, case):
    cid = case.cid
    setattr(cls, f'test_{cid}__anon', lambda self, c=case: self.check_anon(c))
    setattr(cls, f'test_{cid}__other', lambda self, c=case: self.check_other(c))
    setattr(cls, f'test_{cid}__owner', lambda self, c=case: self.check_owner(c))
    for role in case.roles:
        setattr(cls, f'test_{cid}__role_{role}', lambda self, c=case, r=role: self.check_role(c, r))
    if case.method != 'get' and case.csrf:
        setattr(cls, f'test_{cid}__no_csrf', lambda self, c=case: self.check_csrf(c))


for _case in MATRIX:
    _install(AuthzMatrixTests, _case)


class AuthzMatrixCompletenessTests(CleanCacheTestCase):
    """A new private endpoint without a row in the matrix fails the test with the URL name."""

    def test_every_private_endpoint_is_in_matrix(self):
        problems, _ = authz_gaps(get_resolver().url_patterns)
        self.assertEqual(problems, [], 'The matrix of rights is incomplete (tests/test_authz_matrix.py): add a Case')

    def test_matrix_has_no_stale_rows(self):
        _, seen = authz_gaps(get_resolver().url_patterns)
        self.assertEqual(sorted(MATRIX_NAMES - seen), [], 'Matrix rows without an endpoint (renamed or removed?)')
        self.assertEqual(sorted(set(PUBLIC) - seen), [], 'The list of public URLs has ones that do not exist')

    def test_matrix_and_public_do_not_overlap(self):
        self.assertEqual(sorted(MATRIX_NAMES & set(PUBLIC)), [])

    def test_detects_endpoint_missing_from_matrix(self):
        """Mutation check of the completeness test itself: a view from this module's urlpatterns without a row."""
        problems, _ = authz_gaps(get_resolver('tests.test_authz_matrix').url_patterns)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn('fake-private-endpoint', problems[0])

    def test_detects_unnamed_api_route(self):
        """Mutation: an unnamed route under api/ is a completeness error, not a silent skip."""
        problems, _ = authz_gaps([path('api/v1/unnamed-secret/', _FakePrivateView.as_view())])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn('api/v1/unnamed-secret/', problems[0])
        self.assertIn('без name', problems[0])

    def test_detects_missing_method_row(self):
        rows = [c for c in MATRIX if not (c.name == 'me-trusted-shop-detail' and c.method == 'delete')]
        problems, _ = authz_gaps(get_resolver().url_patterns, rows)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn('me-trusted-shop-detail', problems[0])
        self.assertIn("'delete'", problems[0])


class PricingRatesAwaiting26Tests(CleanCacheTestCase):
    """Waits for task 2.6 (Q8): rate amounts are visible only to staff/broker. Right now pricing-rates is
public."""

    @unittest.expectedFailure
    def test_rates_closed_to_anonymous(self):
        self.assertIn(APIClient().get(reverse('pricing-rates')).status_code, (401, 403))


class AdminRolesTests(CleanCacheTestCase):
    """Django admin by roles (Q10): the admin has its own permission model (group permissions); it is not part of
the API matrix.

    moderator: payments, site settings and broker requests - 403, moderation queue - 200.
    broker: requests - 200, the rest from this list - 403. A regular user - redirect to login.
    """
    PAGES = {
        'payments': 'admin:payments_payment_changelist',
        'site_settings': 'admin:site_settings_sitesettings_changelist',
        'leads': 'admin:leads_lead_changelist',
        'moderation_queue': 'admin:local_listings_locallisting_changelist',
    }

    @classmethod
    def setUpTestData(cls):
        cls.users = {
            'buyer': make_user(),
            'staff': make_staff(),
            'moderator': make_moderator(),
            'broker': make_broker(),
        }

    def _status(self, role, page):
        self.client.force_login(self.users[role])
        return self.client.get(reverse(self.PAGES[page])).status_code

    def test_anonymous_redirected_to_login(self):
        for page, name in self.PAGES.items():
            with self.subTest(page=page):
                self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_buyer_redirected_to_login(self):
        for page in self.PAGES:
            with self.subTest(page=page):
                self.assertEqual(self._status('buyer', page), 302)

    def test_staff_without_role_gets_403_everywhere(self):
        for page in self.PAGES:
            with self.subTest(page=page):
                self.assertEqual(self._status('staff', page), 403)

    def test_moderator(self):
        expected = {'payments': 403, 'site_settings': 403, 'leads': 403, 'moderation_queue': 200}
        for page, code in expected.items():
            with self.subTest(page=page):
                self.assertEqual(self._status('moderator', page), code)

    def test_moderator_sees_pending_queue_section(self):
        """The section «Черга модерації» (proxy) is available to the moderator: the rights are granted by
users.0016."""
        self.client.force_login(self.users['moderator'])
        url = reverse('admin:local_listings_pendinglocallistingproxy_changelist')
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_broker(self):
        expected = {'payments': 403, 'site_settings': 403, 'leads': 200, 'moderation_queue': 403}
        for page, code in expected.items():
            with self.subTest(page=page):
                self.assertEqual(self._status('broker', page), code)


class InfraExposureTests(CleanCacheTestCase):
    """Brief §3, item 33: DB and Redis ports are not open to the outside (in compose only nginx faces outward)."""

    def test_only_nginx_publishes_public_port(self):
        import re
        from pathlib import Path

        text = (Path(settings.BASE_DIR) / 'docker-compose.yml').read_text(encoding='utf-8')
        mappings = []
        in_ports = False
        for line in text.splitlines():
            stripped = line.strip()
            if stripped == 'ports:':
                in_ports = True
            elif in_ports and stripped.startswith('#'):
                continue
            elif in_ports and stripped.startswith('- '):
                mappings.extend(re.findall(r'"([^"]*)"', stripped))
            else:
                in_ports = False
        self.assertTrue(mappings, 'no port mapping found in docker-compose.yml')
        public = [m for m in mappings if not m.startswith('127.0.0.1:')]
        self.assertEqual(public, ['${NGINX_PORT:-80}:80', '${NGINX_HTTPS_PORT:-443}:443'],
                         'only nginx may face outside (80 and 443, task 7.1)')


    def test_every_process_that_works_with_photos_has_the_media_volumes(self):
        from pathlib import Path

        import yaml

        services = yaml.safe_load((Path(settings.BASE_DIR) / 'docker-compose.yml').read_text(encoding='utf-8'))['services']
        media, private = 'media:/app/media', 'private_media:/app/private_media'
        for name, expected in (('backend', {media, private}), ('celery_worker', {media, private}), ('bot', {media})):
            with self.subTest(service=name):
                self.assertEqual({media, private} & set(services[name].get('volumes', [])), expected)


class ErrorTextsNotLeakedTests(CleanCacheTestCase):
    """Brief §3, item 19: the exception text does not go to the client (details go to the log)."""

    SECRET = 'SECRET-INTERNAL-DETAIL'

    def test_calculator_500_has_generic_text(self):
        from unittest import mock

        payload = {
            'auction': 'copart', 'auction_price_usd': '5000', 'engine_cc': 2000,
            'fuel_type': 'petrol', 'vehicle_year': 2018, 'member_type': 'broker',
            'payment_type': 'secured', 'title_type': 'salvage',
            'us_port': 'houston', 'eu_port': 'klaipeda',
        }
        with mock.patch('pricing.views.pricing_cache.get_exchange_rates', side_effect=RuntimeError(self.SECRET)):
            resp = APIClient().post('/api/v1/pricing/calculate/', payload, format='json')
        self.assertEqual(resp.status_code, 500)
        self.assertNotIn(self.SECRET, resp.content.decode())

    def test_lot_import_400_has_generic_text(self):
        from unittest import mock

        admin = make_admin_role()
        body = {'source': 'manual', 'lot_data': {
            'vin': 'A' * 17, 'make': 'Test', 'model': 'Test', 'year': 2020, 'fuel_type': 'electric',
            'mileage_km': 1, 'price': '1'}}
        with mock.patch('integrations.views.import_lot', side_effect=ValueError(self.SECRET)):
            resp = auth_client(admin).post('/api/v1/lots/import/', body, format='json')
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertNotIn(self.SECRET, resp.content.decode())


class TelegramWebhookSecretAuthzTests(CleanCacheTestCase):
    """5.5 (F12): a webhook without the secret header (or with a wrong one) - refusal 403, the update is not
passed to processing."""

    URL = '/api/v1/telegram/webhook/'
    SECRET = 'wh' + 'secret' * 3
    BODY = ('{"update_id": 1, "message": {"message_id": 1, "date": 1, '
            '"chat": {"id": 5, "type": "private"}, "text": "/start"}}')

    def _post(self, **headers):
        with override_settings(TELEGRAM_BOT_TOKEN='123456:' + 'ABCdef', TELEGRAM_WEBHOOK_SECRET=self.SECRET,
                               TELEGRAM_MODE='auto'), \
                unittest.mock.patch('telegram_bot.views.TelegramWebhookView._process_update') as proc:
            resp = APIClient().post(self.URL, self.BODY, content_type='application/json', **headers)
        return resp, proc

    def test_missing_secret_header_403_and_nothing_processed(self):
        resp, proc = self._post()
        self.assertEqual(resp.status_code, 403)
        proc.assert_not_called()

    def test_wrong_secret_header_403_and_nothing_processed(self):
        resp, proc = self._post(HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN='wrong')
        self.assertEqual(resp.status_code, 403)
        proc.assert_not_called()
