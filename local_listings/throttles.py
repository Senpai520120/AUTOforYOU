"""Phone-view limits (task 4.5a, 05-S6, F3.2, Н-33).

- ``ContactDailyThrottle`` - a daily limit per account, in addition to the hourly ``contact``.
- ``GuestContactThrottle`` - a daily limit of views for a guest. The cache key is
HMAC-SHA256(PHONE_LOG_IP_SALT, ip),
  so the IP is in neither Redis, nor the DB, nor the logs. The IP is taken as in the other DRF limits
  (``get_ident`` with ``NUM_PROXIES``): spoofing X-Forwarded-For does not bypass the limit when
  NUM_PROXIES is correct.
  The slot is reserved atomically (``cache.add`` + ``incr``) before the view and returned (``release``) if
  the view did not happen (captcha, 404): parallel requests do not pass on «one slot» (review 4.5a),
  and a captcha refusal does not spend the guest's limit. The window is fixed: a day from the first view.
- ``GuestAnonThrottle`` - the common limit of anonymous requests to this endpoint (captcha brute force) by
the same
  hash, not by the IP in plain form.
"""
import hashlib
import hmac

from django.conf import settings
from rest_framework.exceptions import Throttled
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle, SimpleRateThrottle, UserRateThrottle

from .dealer_limits import is_trusted_with_bulk

DAILY_LIMIT_MESSAGE = 'Ліміт переглядів телефонів на сьогодні вичерпано'


def ip_hash(ip: str) -> str:
    """64 hex characters; an empty salt is an empty string (guest viewing is then closed, 503)."""
    salt = settings.PHONE_LOG_IP_SALT
    if not salt or not ip:
        return ''
    return hmac.new(salt.encode(), ip.encode(), hashlib.sha256).hexdigest()


def throttled_error(throttle) -> Throttled:
    """429 with the limit text without the English «Expected available in…»; Retry-After stays."""
    message = getattr(throttle, 'message', None)
    if message is None:
        return Throttled(wait=throttle.wait())
    exc = Throttled(detail=message)
    wait = throttle.wait()
    exc.wait = None if wait is None else max(1, int(wait))
    return exc


def enforce_throttles(throttles, request, view=None) -> None:
    for throttle in throttles:
        if not throttle.allow_request(request, view):
            raise throttled_error(throttle)


class _ListingCreateThrottle(UserRateThrottle):
    """
    8.5 (B7.2): only the POST that creates a listing; GET of the catalog and staff (seeding) are not
    limited.
"""
    message = 'Забагато нових оголошень. Спробуйте пізніше'
    dealer_scope = None  # rate of a package holder; None - no limit of this kind

    def allow_request(self, request, view):
        user = getattr(request, 'user', None)
        if request.method != 'POST':
            return True
        if user and user.is_authenticated:
            if user.is_staff or user.is_admin_role or user.is_partner:  # 9.19: a partner has no submission limit
                return True
            if is_trusted_with_bulk(user):
                if self.dealer_scope is None:
                    return True
                self.num_requests, self.duration = self.parse_rate(self.THROTTLE_RATES[self.dealer_scope])
        return super().allow_request(request, view)


class ListingCreateThrottle(_ListingCreateThrottle):
    scope = 'listing_create'


class ListingCreateDailyThrottle(_ListingCreateThrottle):
    scope = 'listing_create_daily'
    dealer_scope = 'listing_create_dealer'


class ListingPhotoThrottle(ScopedRateThrottle):
    """``uploads``, with the higher rate of partner and package dealers: every imported car needs photos."""

    def allow_request(self, request, view):
        self.trusted = is_trusted_with_bulk(request.user)
        return super().allow_request(request, view)

    def get_rate(self):
        return self.THROTTLE_RATES['uploads_dealer'] if self.trusted else super().get_rate()


class PhotoUploadThrottle(UserRateThrottle):
    """The ``uploads`` limit of the site for photos sent through the bot: same counter, one per user."""
    scope = 'uploads'
    message = 'Забагато завантажень фото. Спробуйте пізніше'

    def allow_request(self, request, view):
        if is_trusted_with_bulk(request.user):
            self.num_requests, self.duration = self.parse_rate(self.THROTTLE_RATES['uploads_dealer'])
        return super().allow_request(request, view)


class OwnerChangeThrottle(UserRateThrottle):
    """The general per-user limit of the API for changes made without an HTTP request."""
    message = 'Забагато змін. Спробуйте пізніше'


class ContactDailyThrottle(UserRateThrottle):
    scope = 'contact_daily'
    message = DAILY_LIMIT_MESSAGE


class GuestAnonThrottle(AnonRateThrottle):
    """
    anon limit of the guest POST /contact/ with the key by HMAC IP (without the salt the endpoint answers
    503 earlier).
"""

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            return None
        digest = ip_hash(self.get_ident(request))
        if not digest:
            return None
        return self.cache_format % {'scope': 'contact_guest_anon', 'ident': digest}


class GuestContactThrottle(SimpleRateThrottle):
    scope = 'contact_guest'
    message = DAILY_LIMIT_MESSAGE

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            return None
        digest = ip_hash(self.get_ident(request))
        if not digest:
            return None
        return self.cache_format % {'scope': self.scope, 'ident': digest}

    def allow_request(self, request, view):
        """Atomically take the slot; True — the view can be shown. If not shown, call ``release()``."""
        self.key = None
        if self.rate is None:
            return True
        key = self.get_cache_key(request, view)
        if key is None:
            return True
        self.cache.add(key, 0, timeout=self.duration)
        try:
            count = self.cache.incr(key)
        except ValueError:  # the key expired between add and incr
            self.cache.set(key, 1, timeout=self.duration)
            count = 1
        if count > self.num_requests:
            self._safe_decr(key)
            return False
        self.key = key
        return True

    def release(self):
        """Return the slot if the view did not happen (captcha refusal, 404)."""
        if self.key is not None:
            self._safe_decr(self.key)
            self.key = None

    def _safe_decr(self, key):
        try:
            self.cache.decr(key)
        except ValueError:
            pass

    def wait(self):
        return self.duration
