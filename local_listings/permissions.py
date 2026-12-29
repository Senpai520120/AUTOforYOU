"""Permissions for C2C listing submission (task 6.7).

`CanPostLocalListing`: while `C2C_PUBLIC_POSTING_ENABLED=false` («засев», i.e. seeding), only staff/admin
can submit
(`is_staff` or the admin role); others get 403 «Подача оголошень поки закрита». A disabled section as a
whole is closed
by the middleware (404). It is placed AFTER IsAuthenticated: an anonymous user gets 401 from it, not 403
from here.

Write endpoints of submission (Grep in local_listings/urls.py), all have this class (test
local_listings/tests_posting.py):
- POST  listings/                         LocalListingListCreateView   - create a listing
- PATCH/DELETE listings/<pk>/             LocalListingDetailView       - edit and delete
- POST  listings/<pk>/images/             LocalListingImageUploadView  - upload photos
- PATCH/DELETE listings/<pk>/images/<id>/ LocalListingImageDetailView  - main photo, delete a photo
- GET   vin-prefill/<vin>/                VinPrefillView               - helper of the submission form
(calls NHTSA);
                                         public (AllowAny), so the `posting_allowed` check is inside get()
Not affected: reading the catalog and cards, contact, my-listings (and my-listings/<pk>/), config,
tariffs, regions, cities;
promote is closed separately (the middleware in seeding, PAYMENTS_ENABLED).
"""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from core.c2c import c2c_public_posting_enabled

POSTING_CLOSED_DETAIL = 'Подача оголошень поки закрита'


def is_staff_or_admin(user) -> bool:
    return bool(user and user.is_authenticated and (user.is_staff or getattr(user, 'is_admin_role', False)))


def posting_allowed(user) -> bool:
    """Submission is open to everyone, or the user is staff/admin."""
    return c2c_public_posting_enabled() or is_staff_or_admin(user)


PHONE_NOT_VERIFIED = {
    'detail': 'Підтвердіть телефон через Telegram, щоб подати оголошення.',
    'code': 'phone_not_verified',
}


class PhoneVerifiedForPosting(BasePermission):
    """4.10: a new listing can be submitted only with a phone confirmed by a contact in Telegram.

    Admin/superuser (seeding) are not blocked; a moderator and a broker with is_staff are blocked (10.23).
    Turned off by
    PHONE_VERIFICATION_REQUIRED=false. Put it together with IsAuthenticated: it is IsAuthenticated that
    sets the response code for an anonymous user.
    """
    message = PHONE_NOT_VERIFIED

    def has_permission(self, request, view):
        from django.conf import settings
        if request.method in SAFE_METHODS or not settings.PHONE_VERIFICATION_REQUIRED:
            return True
        user = request.user
        if not (user and user.is_authenticated):
            return False
        return bool(getattr(user, 'is_admin_role', False)) or user.phone_verified_at is not None


class CanPostLocalListing(BasePermission):
    message = POSTING_CLOSED_DETAIL

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return posting_allowed(request.user)
