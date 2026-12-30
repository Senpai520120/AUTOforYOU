"""What an ad owner may do, how often and with which photos: shared by the site API and the Telegram bot.

Refusals are DRF exceptions: a view lets them through, the bot shows their text. The field rules stay in the
serializers, the status rules in ``transitions.py``, deletion in ``services.py``.
"""
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException, PermissionDenied, Throttled, ValidationError

from core.uploads import ImageUploadError, make_thumbnail, max_bytes_from_setting, sanitize_image
from metrics.models import MetricKey
from metrics.services import record_metric
from users.new_account import check_new_ad, lock_users
from users.permissions import IsEmailVerified

from .models import LocalListing, LocalListingImage
from .permissions import CanPostLocalListing, PhoneVerifiedForPosting
from .phone import PHONE_NEEDED, can_publish, verified_phone
from .serializers import LocalListingCreateSerializer, LocalListingUpdateSerializer
from .services import (
    BLOCKED_BY_MODERATOR_TEXT,
    MODERATE_PERM,
    ListingActionError,
    active_limit_error,
    claim_own_vin,
    min_photos,
    not_enough_photos_text,
    notify_pending,
    renew_listing_free,
    send_back_to_moderation,
    soft_delete_listing,
)
from .signals import delete_files_after_commit
from .status import Trigger, change_status
from .throttles import (
    ListingCreateDailyThrottle,
    ListingCreateThrottle,
    OwnerChangeThrottle,
    PhotoUploadThrottle,
    enforce_throttles,
)

SUBMIT_PERMISSIONS = (CanPostLocalListing, IsEmailVerified, PhoneVerifiedForPosting)
SUBMIT_THROTTLES = (ListingCreateThrottle, ListingCreateDailyThrottle)
CHANGE_PERMISSIONS = (CanPostLocalListing,)


@dataclass(frozen=True)
class OwnerRequest:
    """Stands in for the HTTP request where permissions, throttles and serializers read the user from one."""
    user: Any
    method: str = 'POST'


# ─── Shared with the views ───────────────────────────────────────────────────

def check_not_blocked(listing: LocalListing, user) -> None:
    """G1.3: an ad blocked by a moderator is neither changed nor deleted by its owner."""
    if listing.status == LocalListing.Status.BLOCKED and not user.has_perm(MODERATE_PERM):
        raise PermissionDenied(BLOCKED_BY_MODERATOR_TEXT)


def listing_for_photos(pk, user, *, lock=False) -> LocalListing:
    """Listing whose photos the user may change. ``lock=True`` (inside a transaction) serializes photo writes."""
    is_moderator = user.has_perm(MODERATE_PERM)
    queryset = LocalListing.objects.all() if is_moderator else LocalListing.objects.exclude(
        status=LocalListing.Status.DELETED)
    if not is_moderator:
        queryset = queryset.filter(owner=user)  # someone else's ad looks like a missing one: 404, not 403
    if lock:
        lock_users(*queryset.filter(pk=pk).values_list('owner_id', flat=True))  # before the ad, see no_place_error
        queryset = queryset.select_for_update()
    listing = get_object_or_404(queryset, pk=pk)
    check_not_blocked(listing, user)
    if listing.status == LocalListing.Status.SOLD and not is_moderator:
        # the public «Продано» page: photos do not change (otherwise they could be swapped after approval)
        raise ValidationError({'detail': 'Фото проданого оголошення не змінюються.'})
    return listing


def remoderate_photos(listing: LocalListing, user) -> None:
    """Changed photos go back to moderation (05-S9/B2). A refusal must roll the photo change back with it."""
    try:
        send_back_to_moderation(listing, actor=user)
    except ListingActionError as err:
        raise ValidationError({'detail': err.detail}) from err


def check_photo_limit(current: int, adding: int) -> None:
    limit = settings.LOCAL_LISTING_MAX_PHOTOS
    if current + adding > limit:
        raise ValidationError({'detail': f'Перевищено ліміт {limit} фото. Зараз: {current}.'})


def prepare_photo(file, *, quarter_turn=False) -> tuple:
    """(cleaned image, thumbnail) or ``ImageUploadError``.

    Type — by content (the client's content_type and extension are ignored), EXIF is stripped,
    the name is a uuid (task 1.10); 8.4: resize and thumbnail.
    Always JPEG: the social card (frontend/lib/og-card.tsx) cannot draw WebP, and a photo in PNG is
    several times larger.
    """
    content = sanitize_image(file, max_bytes=max_bytes_from_setting('LOCAL_LISTING_PHOTO_MAX_SIZE_MB'),
                             max_side=int(settings.LOCAL_LISTING_PHOTO_MAX_SIDE),
                             quarter_turn=quarter_turn, as_jpeg=True)
    return content, make_thumbnail(content, max_side=int(settings.LOCAL_LISTING_THUMB_MAX_SIDE))


def add_photos(pk, user, prepared) -> list[LocalListingImage]:
    """Save photos made by ``prepare_photo``: all or nothing. The first one becomes primary if there is none."""
    created = []
    try:
        with transaction.atomic():
            # 10.26: parallel uploads queue on the listing row, and everything checked before the slow image
            # processing (owner, status, limit) is checked again on fresh data.
            listing = listing_for_photos(pk, user, lock=True)
            check_photo_limit(listing.images.count(), len(prepared))
            has_primary = listing.images.filter(is_primary=True).exists()
            for i, (content, thumb) in enumerate(prepared):
                img = LocalListingImage(listing=listing, image=content, thumbnail=thumb,
                                        is_primary=not has_primary and i == 0)
                created.append(img)  # before save(): the file is written in pre_save, the row may not be saved
                img.save()
            if listing.status == LocalListing.Status.REJECTED:
                # The photo cleanup counts from updated_at: fresh photos must not go with the next nightly run.
                listing.save(update_fields=['updated_at'])
            remoderate_photos(listing, user)
    except Exception:
        delete_written_files(created)
        raise
    return created


def delete_written_files(images) -> None:
    # The rows were rolled back — files already written to the storage must not stay orphaned.
    for img in images:
        for f in (img.image, img.thumbnail):
            if f and f._committed:
                f.storage.delete(f.name)


def arrange_photos(images) -> None:
    """Store this order; the first photo is the main one. Call under the listing row lock."""
    for position, img in enumerate(images):
        img.position, img.is_primary = position, position == 0
    LocalListingImage.objects.bulk_update(images, ['position', 'is_primary'])


@transaction.atomic
def reorder_photos(pk, user, ids: list[int]) -> list[LocalListingImage]:
    listing = listing_for_photos(pk, user, lock=True)
    images = list(listing.images.all())
    by_id = {img.pk: img for img in images}
    if sorted(ids) != sorted(by_id):
        raise ValidationError({'detail': 'Передайте всі фото цього оголошення, кожне по одному разу.'})
    if ids == [img.pk for img in images]:
        return images
    images = [by_id[i] for i in ids]
    arrange_photos(images)
    remoderate_photos(listing, user)
    return images


def rotate_photo(pk, user, img_id) -> LocalListingImage:
    """Turn the stored photo 90 degrees clockwise. New file names, so caches never show the old picture."""
    written = []  # filled only with the new files in place: before that the photo still points to its only copy
    try:
        with transaction.atomic():
            listing = listing_for_photos(pk, user, lock=True)  # two parallel turns queue here
            img = get_object_or_404(LocalListingImage, pk=img_id, listing=listing)
            content, thumb = _turned_files(img)
            delete_files_after_commit(img.image, img.thumbnail)
            img.image, img.thumbnail = content, thumb
            written.append(img)
            img.save(update_fields=['image', 'thumbnail'])
            remoderate_photos(listing, user)
    except Exception:
        delete_written_files(written)
        raise
    return img


def _turned_files(img) -> tuple:
    unreadable = ValidationError({'detail': 'Це фото не вдається повернути. Видаліть його та завантажте знову.'})
    if not img.image:
        raise unreadable
    try:
        with img.image.open('rb') as stored:
            return prepare_photo(stored, quarter_turn=True)
    except (ImageUploadError, OSError):
        raise unreadable from None


def save_submission(serializer) -> LocalListing:
    user = serializer.context['request'].user
    with transaction.atomic():
        lock_users(user.pk)
        serializer.check_active_limit()  # again, under the lock: a parallel submission may have taken the last place
        check_new_ad(user)
        listing = serializer.save()
    record_metric(MetricKey.LISTING_SUBMITTED)
    return listing


def submit_draft(user, pk) -> LocalListing:
    """9.22: a draft goes to moderation under the rules of a new ad."""
    with transaction.atomic():
        lock_users(user.pk)  # two drafts submitted at once must not both take the last free place
        listing = get_object_or_404(own_listings(user).select_for_update(), pk=pk)
        if listing.status != LocalListing.Status.DRAFT:
            raise ValidationError({'detail': 'Надіслати на модерацію можна лише чернетку.'})
        if not (listing.agreed_to_rules and listing.legal_confirmed):
            raise ValidationError({'detail': 'У чернетці немає згоди з правилами. Подайте оголошення заново.'})
        if error := active_limit_error(user):
            raise ValidationError({'detail': error})
        if not can_publish(user):
            raise ValidationError({'detail': PHONE_NEEDED})
        check_new_ad(user)
        need = min_photos()
        if need and listing.images.count() < need:
            raise ValidationError({'detail': not_enough_photos_text(need)})
        try:
            claim_own_vin(user, listing.vin, listing.pk)
        except ListingActionError as err:
            raise ValidationError({'detail': err.detail}) from err
        listing.contact_phone = verified_phone(user) or listing.contact_phone
        listing.seller_type = (
            LocalListing.SellerType.DEALER if user.is_verified_dealer else LocalListing.SellerType.PRIVATE
        )
        change_status(listing, LocalListing.Status.PENDING, Trigger.SUBMIT, actor=user,
                      update_fields=['contact_phone', 'seller_type', 'updated_at'])
        notify_pending(listing)
    record_metric(MetricKey.LISTING_SUBMITTED)
    return listing


def refusal_text(detail) -> str:
    if isinstance(detail, dict):
        detail = detail.get('detail', detail)
    if isinstance(detail, dict):
        return ' '.join(refusal_text(value) for value in detail.values())
    if isinstance(detail, list):
        return ' '.join(str(item) for item in detail)
    return str(detail)


def submit_ready_drafts(user, after: int = 0) -> dict:
    """9.19: one bounded batch of the drafts that have photos, each under the rules of ``submit_draft``.

    ``after`` is the last id of the previous batch, so refused drafts do not stand in the way of the rest.
    """
    ready = own_listings(user).filter(
        status=LocalListing.Status.DRAFT, agreed_to_rules=True, legal_confirmed=True,
    ).exclude(
        feed_item__missing=True,  # 9.22: the car is gone from the dealer's file, so it is not offered in bulk
    ).annotate(photos=Count('images')).filter(photos__gte=max(1, min_photos())).order_by('pk')
    rows, last = [], after
    for listing in ready.filter(pk__gt=after)[:settings.LOCAL_LISTING_SUBMIT_BATCH]:
        outcome, message, stop = 'error', '', False
        try:
            enforce_throttles([throttle() for throttle in SUBMIT_THROTTLES], OwnerRequest(user))
            submit_draft(user, listing.pk)
            outcome = 'ok'
        except Throttled as error:  # the next rows would be refused too: they stay for the next request
            message, stop = refusal_text(error.detail), True
        except APIException as error:
            message = refusal_text(error.detail)
        except Http404:  # deleted or submitted from another tab meanwhile
            message = 'Чернетку вже видалено.'
        title = f'{listing.make} {listing.model} {listing.year}'
        rows.append({'listing_id': listing.pk, 'title': title, 'status': outcome, 'message': message})
        if stop:
            break
        last = listing.pk
    return {'rows': rows, 'next_after': last, 'remaining': ready.filter(pk__gt=last).count()}


# ─── The same actions without an HTTP request ────────────────────────────────

def _check_permissions(request: OwnerRequest, permission_classes) -> None:
    for permission in (cls() for cls in permission_classes):
        if not permission.has_permission(request, None):
            raise PermissionDenied(permission.message)


def check_can_submit(user) -> None:
    """Everything known before the form is filled in: rights, email, phone and the limit of ads."""
    request = OwnerRequest(user)
    _check_permissions(request, SUBMIT_PERMISSIONS)
    LocalListingCreateSerializer(context={'request': request}).check_active_limit()
    check_new_ad(user)


def check_submit_permissions(user) -> None:
    _check_permissions(OwnerRequest(user), SUBMIT_PERMISSIONS)


def check_photo_rate(user) -> None:
    """Every set of photos is decoded and saved again: call before the work starts."""
    enforce_throttles([PhotoUploadThrottle()], OwnerRequest(user))


def _check_change(request: OwnerRequest) -> None:
    _check_permissions(request, CHANGE_PERMISSIONS)
    enforce_throttles([OwnerChangeThrottle()], request)


def submit_listing(user, data: dict, photos=()) -> LocalListing:
    """New ad with its prepared photos: the site form does it in two requests, here it is all or nothing."""
    request = OwnerRequest(user)
    _check_permissions(request, SUBMIT_PERMISSIONS)
    enforce_throttles([throttle() for throttle in SUBMIT_THROTTLES], request)
    with transaction.atomic():
        serializer = LocalListingCreateSerializer(data=data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        listing = save_submission(serializer)
        if photos:
            add_photos(listing.pk, user, photos)
    return listing


def own_listings(user):
    """Ads the user sees as his own in the cabinet: any status but deleted."""
    return LocalListing.objects.filter(owner=user).exclude(status=LocalListing.Status.DELETED)


def edit_own_listing(user, pk, data: dict) -> LocalListing:
    _check_change(OwnerRequest(user, 'PATCH'))
    return save_own_edit(user, pk, data)


def save_own_edit(user, pk, data: dict) -> LocalListing:
    """The edit itself, for callers that have checked the rights and have a rate of their own (the dealer's feed)."""
    request = OwnerRequest(user, 'PATCH')
    with transaction.atomic():
        lock_users(user.pk)  # before the ad, see no_place_error
        listing = get_object_or_404(own_listings(user).select_for_update(), pk=pk)
        serializer = LocalListingUpdateSerializer(listing, data=data, partial=True, context={'request': request})
        serializer.is_valid(raise_exception=True)
        return serializer.save()


def renew_own_listing(user, pk) -> LocalListing:
    _check_change(OwnerRequest(user))
    try:
        return renew_listing_free(get_object_or_404(own_listings(user), pk=pk), actor=user)
    except ListingActionError as exc:
        raise ValidationError({'detail': exc.detail}) from None


def delete_own_listing(user, pk) -> LocalListing:
    _check_change(OwnerRequest(user, 'DELETE'))
    with transaction.atomic():
        listing = get_object_or_404(own_listings(user).select_for_update(), pk=pk)
        check_not_blocked(listing, user)
        return soft_delete_listing(listing, actor=user)
