"""State changes of master profiles and service requests. Views and admin actions only call these."""
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Exists, F, Max, OuterRef, Q, Sum
from django.utils import timezone
from django.utils.crypto import salted_hmac

from local_listings.phone import phone_exempt, verified_phone
from messaging.services import block_refusal
from users.new_account import lock_users

from . import notify
from .models import ClientOutcome, ProProfile, ProReview, ProStatus, RequestStatus, ServiceRequest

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


# A client adds to the public counter of a master at most once per this period.
JOB_COUNT_PERIOD = timedelta(days=30)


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
        raise TransitionError('Заповніть обов’язкові поля перед відправкою.')
    _send_to_moderation(profile)


def after_owner_edit(profile, changed: set):
    """Apply what an edit by the master does to verification and to publication.

    ``changed`` holds names of changed profile fields, plus ``services``, ``photos`` and ``works``.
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
    elif profile.status == ProStatus.PUBLISHED and changed.intersection((*MODERATED_FIELDS, 'photos', 'works')):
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
    _end_bookings(profile)


def _end_bookings(profile):
    from .booking import decline_upcoming  # booking.py imports TransitionError from this module
    decline_upcoming(profile)


def block_profile(profile, reason: str):
    profile.status = ProStatus.BLOCKED
    profile.moderation_comment = reason[:500]
    profile.save(update_fields=['status', 'moderation_comment', 'updated_at'])
    notify.profile_decided(profile)
    clear_verification(profile)
    _end_bookings(profile)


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
    if new_status == RequestStatus.ACCEPTED:
        # A personal block holds the blocker's account row: wait for it, or it would miss this acceptance.
        # Accounts before requests, the order of the block itself.
        lock_users(*ServiceRequest.objects.filter(pk=request_id).values_list('master__user_id', 'author_id').get())
    service_request = ServiceRequest.objects.select_for_update().get(pk=request_id)
    if (service_request.status, new_status) not in transitions:
        raise TransitionError('Такий перехід статусу неможливий.')
    if new_status == RequestStatus.ACCEPTED:
        refusal = block_refusal(service_request.master.user_id, service_request.author_id)
        if refusal:
            raise TransitionError(refusal)
    service_request.status = new_status
    if new_status == RequestStatus.ACCEPTED:
        service_request.accepted_at = timezone.now()
    service_request.save(update_fields=['status', 'accepted_at', 'updated_at'])
    return service_request


@transaction.atomic
def end_accepted_between(blocker_id, blocked_id) -> None:
    """A personal block ends an accepted job, as it ends a booking: the blocker cancels or declines.

    A client who cancels this way has said the job was not done, so blocking the master keeps the right to review.
    """
    pair = (Q(author_id=blocker_id, master__user_id=blocked_id)
            | Q(author_id=blocked_id, master__user_id=blocker_id))
    accepted = ServiceRequest.objects.filter(pair, status=RequestStatus.ACCEPTED).select_related(
        'master', 'category').select_for_update(of=('self',))
    for service_request in accepted.order_by('pk'):
        cancelled = service_request.author_id == blocker_id
        service_request.status = RequestStatus.CANCELLED if cancelled else RequestStatus.DECLINED
        update = ['status', 'updated_at']
        if cancelled:
            service_request.client_outcome = ClientOutcome.NOT_DONE
            service_request.client_outcome_at = timezone.now()
            update += ['client_outcome', 'client_outcome_at']
        service_request.save(update_fields=update)
        (notify.cancelled_by_client if cancelled else notify.status_changed_by_master)(service_request)


@transaction.atomic
def set_client_outcome(request_id, outcome) -> ServiceRequest:
    """The client's final word; the caller has already checked that the request is theirs.

    «Виконано» confirms a job the master has marked as done. The other two also end a job still in progress.
    """
    service_request = ServiceRequest.objects.select_for_update(of=('self',)).select_related(
        'author', 'master', 'category').get(pk=request_id)
    if service_request.client_outcome:
        raise TransitionError('Ви вже повідомили, чим закінчилася робота.')
    allowed = [RequestStatus.DONE]
    if outcome != ClientOutcome.COMPLETED:
        allowed.append(RequestStatus.ACCEPTED)
    if service_request.status not in allowed:
        raise TransitionError('Зараз це неможливо: дочекайтеся, поки майстер прийме чи завершить заявку.')
    if service_request.status == RequestStatus.ACCEPTED:
        service_request.status = RequestStatus.CANCELLED
    service_request.client_outcome = outcome
    service_request.client_outcome_at = timezone.now()
    service_request.save(update_fields=['status', 'client_outcome', 'client_outcome_at', 'updated_at'])
    if outcome == ClientOutcome.COMPLETED:
        _count_job(service_request)
    return service_request


def _count_job(service_request):
    """Whether a confirmed job adds to the public counter.

    The client needs a verified phone that is not the master's own, and neither the account nor the phone may
    have added to this master within JOB_COUNT_PERIOD (a cancelled confirmation still occupies that place).
    """
    # Two confirmations for one master queue here, so both cannot find the place free.
    profile = ProProfile.objects.select_for_update(of=('self',)).select_related('user').get(
        pk=service_request.master_id)
    phone = verified_phone(service_request.author)
    if not phone or phone in (profile.phone, verified_phone(profile.user)):
        return
    mark = salted_hmac('services.client_phone', phone, algorithm='sha256').hexdigest()
    if ServiceRequest.objects.filter(
        Q(author_id=service_request.author_id) | Q(client_phone_hmac=mark),
        Q(job_counted=True) | Q(job_voided_at__isnull=False),
        master_id=profile.pk, client_outcome_at__gt=service_request.client_outcome_at - JOB_COUNT_PERIOD,
    ).exists():
        return
    service_request.job_counted = True
    service_request.client_phone_hmac = mark
    service_request.save(update_fields=['job_counted', 'client_phone_hmac'])
    recalculate_jobs_done(profile.pk)


@transaction.atomic
def void_confirmation(request_id) -> ServiceRequest:
    """A moderator takes a false confirmation out of the public counter."""
    service_request = ServiceRequest.objects.select_for_update().get(pk=request_id)
    if not service_request.job_counted:
        raise TransitionError('Ця заявка не зарахована в лічильник.')
    service_request.job_counted = False
    service_request.job_voided_at = timezone.now()
    service_request.save(update_fields=['job_counted', 'job_voided_at', 'updated_at'])
    recalculate_jobs_done(service_request.master_id)
    return service_request


def erase_phone_marks():
    """A phone HMAC older than the counting period can no longer stop anything."""
    ServiceRequest.objects.filter(
        client_outcome_at__lte=timezone.now() - JOB_COUNT_PERIOD,
    ).exclude(client_phone_hmac='').update(client_phone_hmac='')


def recalculate_jobs_done(profile_id):
    """Public counter and the date of the last counted job."""
    with transaction.atomic():
        ProProfile.objects.select_for_update().filter(pk=profile_id).first()
        totals = ServiceRequest.objects.filter(master_id=profile_id, job_counted=True).aggregate(
            count=Count('pk'), last=Max('client_outcome_at'))
        ProProfile.objects.filter(pk=profile_id).update(
            jobs_done_count=totals['count'], last_job_done_at=totals['last'])


def recalculate_rating(profile_id):
    """Average and number of the reviews, stored on the profile for filtering and sorting.

    One author counts once, with his latest published review: repeated jobs must not inflate the rating.
    """
    with transaction.atomic():
        # Parallel reviews queue on the profile row, so the last writer sees all of them.
        ProProfile.objects.select_for_update().filter(pk=profile_id).first()
        published = ProReview.objects.filter(request__master_id=profile_id, is_published=True)
        newer = published.filter(request__author_id=OuterRef('request__author_id'), pk__gt=OuterRef('pk'))
        totals = published.filter(~Exists(newer)).aggregate(
            count=Count('pk'), points=Sum(F('quality') + F('politeness') + F('punctuality')),
        )
        count = totals['count']
        average = (Decimal(totals['points']) / (3 * count)).quantize(Decimal('0.01')) if count else None
        ProProfile.objects.filter(pk=profile_id).update(rating_avg=average, rating_count=count)


def public_profile_or_none(pk):
    return ProProfile.objects.public().filter(pk=pk).first()
