"""Profile photo: storing, replacing and removing it.

The upload goes through the site's image pipeline (core/uploads.py): content check, limits, EXIF/GPS
removal, re-encoding, random names. Here it is only cut to a square and tied to the account.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from audit.models import AuditAction
from audit.services import log_action
from core.uploads import make_thumbnail, sanitize_image
from local_listings.signals import delete_files_after_commit

from .models import CustomUser

logger = logging.getLogger(__name__)

_FIELDS = ['avatar', 'avatar_thumbnail']
# A file is written before its row is committed: a younger one may belong to an upload in progress.
ORPHAN_MIN_AGE = timedelta(days=1)


def set_avatar(user, upload) -> None:
    """Replace the photo of `user`. Raises ImageUploadError with a text for the user."""
    picture = sanitize_image(
        upload, max_side=settings.AVATAR_SIDE, min_side=settings.AVATAR_MIN_SIDE, square=True, as_jpeg=True)
    thumbnail = make_thumbnail(picture, max_side=settings.AVATAR_THUMB_SIDE)
    _store(user, picture, thumbnail)


def remove_avatar(user) -> bool:
    """False — there was no photo."""
    return _store(user, '', '')


def remove_avatar_by_moderator(target, actor, reason: str, request=None) -> bool:
    """The same removal with the audit row and a warning to the person. The caller checks the right."""
    from local_listings.moderation_notify import notify_avatar_removed

    with transaction.atomic():
        removed = remove_avatar(target)
        if removed:
            log_action(actor, AuditAction.USER_AVATAR_REMOVE, target, reason=reason, request=request)
            notify_avatar_removed(target, reason)
    return removed


def _store(user, picture, thumbnail) -> bool:
    with transaction.atomic():
        # Two uploads at once queue here, so neither leaves the other's files behind.
        locked = CustomUser.objects.select_for_update(no_key=True).get(pk=user.pk)  # as _lock_account
        had_photo = bool(locked.avatar)
        # An upload that was being processed while the account was anonymised must not bring a photo back.
        if locked.deleted_at is not None or (not picture and not had_photo):
            return False
        delete_files_after_commit(locked.avatar, locked.avatar_thumbnail)
        locked.avatar, locked.avatar_thumbnail = picture, thumbnail
        locked.save(update_fields=_FIELDS)
    # The caller's object answers the request: give it the stored values.
    user.avatar, user.avatar_thumbnail = locked.avatar, locked.avatar_thumbnail
    return had_photo or bool(picture)


def delete_orphan_files() -> int:
    """Removes photos that no account refers to: a removal that failed must not leave a face public.

    Looks only into the folders of profile photos. Returns how many files were removed.
    """
    # The storage and the folders of the model fields themselves, local disk or S3 alike.
    folders = [(field.storage, field.upload_to.subdir) for field in map(CustomUser._meta.get_field, _FIELDS)]
    stored = []
    for storage, folder in folders:
        try:
            files = storage.listdir(folder)[1]
        except FileNotFoundError:  # nobody has uploaded a photo yet
            continue
        stored += [(storage, f'{folder}/{name}') for name in files]
    # Read after the listing: a row saved meanwhile is seen.
    used = {name for row in CustomUser.objects.values_list(*_FIELDS) for name in row}
    border = timezone.now() - ORPHAN_MIN_AGE
    removed = 0
    for storage, name in stored:
        if name in used:
            continue
        try:
            if storage.get_modified_time(name) < border:
                storage.delete(name)
                removed += 1
        except Exception as exc:  # every storage has its own errors; the next run tries again
            logger.warning('orphan profile photo not removed: %s (%s)', name, type(exc).__name__)
    return removed


@receiver(post_delete, sender=CustomUser)
def delete_avatar_files(sender, instance, **kwargs):
    delete_files_after_commit(instance.avatar, instance.avatar_thumbnail)
