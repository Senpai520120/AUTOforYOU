"""10.23 (F1, F4): the listing phone is the owner's confirmed number.

The confirmed number (`CustomUser.verified_phone` + `phone_verified_at`, set by the bot in 4.10) is
substituted
by the server; the client field `contact_phone` is ignored for such an owner. Exceptions: admin/superuser
(«засев», seeding)
and the mode `PHONE_VERIFICATION_REQUIRED=false` — there the number from the request stays (the former
behavior).
Display: the confirmation is removed (`/unlink`, admin) — the phone is hidden in the listings, the data is
not deleted.
"""
from django.conf import settings

PHONE_NEEDED = (
    'Підтвердіть телефон через Telegram (розділ «Telegram» в особистому кабінеті), '
    'щоб подати або відправити оголошення на модерацію.'
)


def verified_phone(user) -> str:
    """The owner's confirmed number, or an empty string."""
    if user is not None and user.phone_verified_at is not None and user.verified_phone:
        return user.verified_phone
    return ''


def phone_exempt(user) -> bool:
    """Confirmation is not required: the flag is off or the role is admin/superuser (seeding).

    A moderator and a broker with `is_staff` are not exempt: they may not publish an unverified number.
    """
    return (not settings.PHONE_VERIFICATION_REQUIRED) or bool(getattr(user, 'is_admin_role', False))


def can_publish(user) -> bool:
    return bool(verified_phone(user)) or phone_exempt(user)


def effective_contact_phone(listing) -> str:
    """The phone that may be shown for a listing (contact endpoint, owner's cabinet)."""
    owner = listing.owner
    if phone_exempt(owner):
        return listing.contact_phone or ''
    return verified_phone(owner)
