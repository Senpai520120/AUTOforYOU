"""State changes of master profiles and service requests. Views and admin actions only call these."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, F, Sum
from django.utils import timezone

from local_listings.phone import phone_exempt, verified_phone

from . import notify
from .models import ProProfile, ProReview, ProStatus, RequestStatus, ServiceRequest

# Changing any of these on a published profile sends it back to the moderator.
MODERATED_FIELDS = ('display_name', 'kind', 'phone', 'city', 'address', 'description', 'schedule')
# Changing any of these makes the moderator's check of the person void.
IDENTITY_FIELDS = ('display_name', 'kind', 'phone', 'city', 'address')

# (from, to) pairs allowed to each side of a request.
MASTER_TRANSITIONS = {
    (RequestStatus.NEW, RequestStatus.ACCEPTED),
    (RequestStatus.NEW, RequestStatus.DECLINED),
    (RequestStatus.ACCEPTED, RequestStatus.DECLINED),
    (RequestStatus.ACCEPTED, RequestStatus.DONE),
}
CLIENT_TRANSITIONS = {
    (RequestStatus.NEW, RequestStatus.CANCELLED),
    (RequestStatus.ACCEPTED, RequestStatus.CANCELLED),
}


class TransitionError(ValidationError):
    pass


def contact_phone(profile) -> str:
    """The number that may be shown: the one the master confirmed through Telegram, by the rule of the listings."""
    return profile.phone if phone_exempt(profile.user) else verified_phone(profile.user)


def sync_phone(profile) -> bool:
    """Copy the confirmed number to the profile. True when it differs from the number stored before."""
    phone = contact_phone(profile)
    if phone == profile.phone:
        return False
    profile.phone = phone
    profile.save(update_fields=['phone', 'updated_at'])
    return True


def missing_fields(profile) -> list:
    """What still has to be filled before the profile can go to moderation."""
    missing = []
    if not profile.pk or not profile.services.exists():
        missing.append('services')
    if not profile.city_id:
        missing.append('city')
    if not profile.kind:
        missing.append('kind')
    if not profile.display_name:
        missing.append('display_name')
    if not contact_phone(profile):
        missing.append('phone')
    return missing


def _send_to_moderation(profile):
    profile.status = ProStatus.MODERATION
    profile.submitted_at = timezone.now()
    profile.moderation_comment = ''
    profile.save(update_fields=['status', 'submitted_at', 'moderation_comment', 'updated_at'])
    notify.profile_submitted()


def submit_profile(profile):
    if profile.status not in (ProStatus.DRAFT, ProStatus.REJECTED):
        raise TransitionError('Профіль уже подано.')
    if sync_phone(profile):
        clear_verification(profile)
    if missing_fields(profile):
        raise TransitionError('Заповніть обовʼязкові поля перед відправкою.')
    _send_to_moderation(profile)


def after_owner_edit(profile, changed: set):
    """Apply what an edit by the master does to verification and to publication.

    ``changed`` holds names of changed profile fields, plus ``services`` and ``photos``.
    """
    if changed:
        profile.content_revision += 1
        profile.save(update_fields=['content_revision', 'updated_at'])
    if profile.is_verified and changed.intersection(IDENTITY_FIELDS):
        clear_verification(profile)
    if profile.status not in (ProStatus.PUBLISHED, ProStatus.MODERATION):
        return
    if missing_fields(profile):
        profile.status = ProStatus.DRAFT
        profile.save(update_fields=['status', 'updated_at'])
    elif profile.status == ProStatus.PUBLISHED and changed.intersection((*MODERATED_FIELDS, 'photos')):
        _send_to_moderation(profile)


def publish_profile(profile):
    if profile.status != ProStatus.MODERATION:
        raise TransitionError('Опублікувати можна лише профіль на модерації.')
    if not contact_phone(profile):
        raise TransitionError('Майстер не підтвердив телефон через Telegram.')
    profile.status = ProStatus.PUBLISHED
    profile.moderation_comment = ''
    profile.save(update_fields=['status', 'moderation_comment', 'updated_at'])
    notify.profile_decided(profile)


def reject_profile(profile, reason: str):
    if profile.status not in (ProStatus.MODERATION, ProStatus.PUBLISHED):
        raise TransitionError('Відхилити можна профіль на модерації або опублікований.')
    profile.status = ProStatus.REJECTED
    profile.moderation_comment = reason[:500]
    profile.save(update_fields=['status', 'moderation_comment', 'updated_at'])
    notify.profile_decided(profile)


def block_profile(profile, reason: str):
    profile.status = ProStatus.BLOCKED
    profile.moderation_comment = reason[:500]
    profile.save(update_fields=['status', 'moderation_comment', 'updated_at'])
    notify.profile_decided(profile)
    clear_verification(profile)


def unblock_profile(profile):
    if profile.status != ProStatus.BLOCKED:
        raise TransitionError('Профіль не заблокований.')
    profile.status = ProStatus.DRAFT
    profile.save(update_fields=['status', 'updated_at'])


def verify_profile(profile, moderator):
    if profile.status == ProStatus.BLOCKED:
        raise TransitionError('Заблокований профіль не можна позначити перевіреним.')
    profile.is_verified = True
    profile.verified_at = timezone.now()
    profile.verified_by = moderator
    profile.save(update_fields=['is_verified', 'verified_at', 'verified_by', 'updated_at'])


def clear_verification(profile):
    profile.is_verified = False
    profile.verified_at = profile.verified_by = None
    profile.save(update_fields=['is_verified', 'verified_at', 'verified_by', 'updated_at'])


@transaction.atomic
def change_request_status(request_id, new_status, transitions) -> ServiceRequest:
    """Move a request along ``transitions``; the caller has already checked who is asking."""
    service_request = ServiceRequest.objects.select_for_update().get(pk=request_id)
    if (service_request.status, new_status) not in transitions:
        raise TransitionError('Такий перехід статусу неможливий.')
    service_request.status = new_status
    service_request.save(update_fields=['status', 'updated_at'])
    return service_request


def recalculate_rating(profile_id):
    """Average and number of the published reviews, stored on the profile for filtering and sorting."""
    with transaction.atomic():
        # Parallel reviews queue on the profile row, so the last writer sees all of them.
        ProProfile.objects.select_for_update().filter(pk=profile_id).first()
        totals = ProReview.objects.filter(request__master_id=profile_id, is_published=True).aggregate(
            count=Count('pk'), points=Sum(F('quality') + F('politeness') + F('punctuality')),
        )
        count = totals['count']
        average = (Decimal(totals['points']) / (3 * count)).quantize(Decimal('0.01')) if count else None
        ProProfile.objects.filter(pk=profile_id).update(rating_avg=average, rating_count=count)


def public_profile_or_none(pk):
    return ProProfile.objects.public().filter(pk=pk).first()
