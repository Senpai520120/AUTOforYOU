"""Booking a master's free time (9.74): every state change goes through here.

Lock order, the same everywhere: account rows first (users.new_account.lock_users), then the profile or slot row.
A slot holds one live booking (a database constraint); slots of one master never overlap (the profile row lock).
"""
from datetime import UTC, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Prefetch, Q
from django.utils import timezone

from messaging.services import block_refusal
from users.new_account import lock_users

from . import notify
from .models import (
    ALIVE_CHOSEN_STATUSES,
    LIVE_BOOKING_STATUSES,
    Booking,
    BookingSlot,
    BookingStatus,
    OpenRequest,
    ProContactView,
    ProProfile,
)
from .workflow import TransitionError

MAX_UPCOMING_SLOTS = 60
BOOKING_HORIZON = timedelta(days=60)
# A client who cancelled a slot this many times may not propose it again: each proposal notifies the master.
MAX_CANCELLATIONS_PER_SLOT = 2

PAST_TEXT = 'Цей час уже минув.'
TOO_FAR_TEXT = f'Час можна відкрити не далі ніж на {BOOKING_HORIZON.days} днів уперед.'
OVERLAP_TEXT = 'Цей час перетинається з уже відкритим.'
TOO_MANY_SLOTS_TEXT = f'Не більше {MAX_UPCOMING_SLOTS} майбутніх слотів.'
BUSY_SLOT_TEXT = 'На цей час є запис. Спочатку відхиліть його.'
TAKEN_TEXT = 'Цей час уже зайнятий.'
ONE_PER_MASTER_TEXT = 'У вас уже є запис до цього майстра. Скасуйте його, щоб обрати інший час.'
DECLINED_BEFORE_TEXT = 'Майстер уже відхилив цей час. Оберіть інший.'
WRONG_STATE_TEXT = 'Зараз це неможливо: статус запису вже змінився.'
DAILY_LIMIT_TEXT = 'Забагато записів до цього майстра за добу. Спробуйте завтра.'
CANCELLED_TWICE_TEXT = 'Ви вже двічі скасовували цей час. Оберіть інший.'
CLIENT_GONE_TEXT = 'Акаунт клієнта більше не активний.'


def may_book(user, profile) -> bool:
    """The client who chose this master in the feed or has opened his phone, and nobody blocked either of them."""
    if user.pk == profile.user_id or block_refusal(user.pk, profile.user_id):
        return False
    return (
        ProContactView.objects.filter(user=user, profile=profile).exists()
        or OpenRequest.objects.filter(
            author=user, service_request__master=profile, service_request__status__in=ALIVE_CHOSEN_STATUSES,
        ).exists()
    )


def _account_alive(user_id) -> bool:
    return get_user_model().objects.filter(
        pk=user_id, is_active=True, deleted_at__isnull=True, deletion_scheduled_at__isnull=True,
    ).exists()


def upcoming_slots(profile):
    return BookingSlot.objects.filter(master=profile, ends_at__gt=timezone.now())


def free_slots(profile):
    return upcoming_slots(profile).filter(starts_at__gt=timezone.now()).exclude(
        bookings__status__in=LIVE_BOOKING_STATUSES)


def with_live_booking(slots):
    live = Booking.objects.filter(status__in=LIVE_BOOKING_STATUSES).select_related('client')
    return slots.prefetch_related(Prefetch('bookings', queryset=live, to_attr='live_bookings'))


@transaction.atomic
def create_slot(profile, starts_at, duration_minutes: int) -> BookingSlot:
    now = timezone.now()
    if starts_at <= now:
        raise TransitionError(PAST_TEXT)
    if starts_at > now + BOOKING_HORIZON:
        raise TransitionError(TOO_FAR_TEXT)
    # In UTC: adding to local time would stretch or shrink a slot on the night the clock changes.
    ends_at = starts_at.astimezone(UTC) + timedelta(minutes=duration_minutes)
    # Two new slots of one master queue here, so both cannot find the time free.
    ProProfile.objects.select_for_update(no_key=True).get(pk=profile.pk)
    upcoming = upcoming_slots(profile)
    if upcoming.filter(starts_at__lt=ends_at, ends_at__gt=starts_at).exists():
        raise TransitionError(OVERLAP_TEXT)
    if upcoming.count() >= MAX_UPCOMING_SLOTS:
        raise TransitionError(TOO_MANY_SLOTS_TEXT)
    return BookingSlot.objects.create(master=profile, starts_at=starts_at, ends_at=ends_at)


@transaction.atomic
def delete_slot(slot_id) -> None:
    slot = BookingSlot.objects.select_for_update().get(pk=slot_id)
    if slot.ends_at > timezone.now() and slot.bookings.filter(status__in=LIVE_BOOKING_STATUSES).exists():
        raise TransitionError(BUSY_SLOT_TEXT)
    slot.delete()


def _locked_slot(slot_id, client_id) -> BookingSlot:
    """The accounts of both sides, then the slot."""
    master_user_id = BookingSlot.objects.values_list('master__user_id', flat=True).get(pk=slot_id)
    lock_users(client_id, master_user_id)
    return BookingSlot.objects.select_for_update(of=('self',)).select_related('master').get(pk=slot_id)


@transaction.atomic
def book(client, slot_id) -> Booking:
    """The caller has checked may_book() for the master of the slot; it is checked again under the locks."""
    slot = _locked_slot(slot_id, client.pk)
    if slot.starts_at <= timezone.now():
        raise TransitionError(PAST_TEXT)
    # Either side may have left while this request was waiting for the locks.
    if not ProProfile.objects.public().filter(pk=slot.master_id).exists():
        raise BookingSlot.DoesNotExist
    if not _account_alive(client.pk):
        raise TransitionError(CLIENT_GONE_TEXT)
    if not may_book(client, slot.master):
        raise TransitionError(block_refusal(client.pk, slot.master.user_id) or WRONG_STATE_TEXT)
    if slot.bookings.filter(status__in=LIVE_BOOKING_STATUSES).exists():
        raise TransitionError(TAKEN_TEXT)
    if slot.bookings.filter(client=client, status=BookingStatus.DECLINED).exists():
        raise TransitionError(DECLINED_BEFORE_TEXT)
    if slot.bookings.filter(client=client, status=BookingStatus.CANCELLED).count() >= MAX_CANCELLATIONS_PER_SLOT:
        raise TransitionError(CANCELLED_TWICE_TEXT)
    day_ago = timezone.now() - timedelta(days=1)
    proposed_today = Booking.objects.filter(client=client, slot__master=slot.master, created_at__gt=day_ago)
    if proposed_today.count() >= settings.SERVICE_BOOKING_DAILY_LIMIT:
        raise TransitionError(DAILY_LIMIT_TEXT)
    if Booking.objects.filter(
        client=client, slot__master=slot.master, slot__ends_at__gt=timezone.now(), status__in=LIVE_BOOKING_STATUSES,
    ).exists():
        raise TransitionError(ONE_PER_MASTER_TEXT)
    booking = Booking.objects.create(slot=slot, client=client)
    notify.booking_proposed(booking)
    return booking


def _locked_booking(booking_id) -> Booking:
    slot_id, client_id = Booking.objects.values_list('slot_id', 'client_id').get(pk=booking_id)
    slot = _locked_slot(slot_id, client_id)
    booking = Booking.objects.get(pk=booking_id)
    booking.slot = slot
    return booking


def _move(booking, allowed, status):
    if booking.status not in allowed:
        raise TransitionError(WRONG_STATE_TEXT)
    if booking.slot.starts_at <= timezone.now():
        raise TransitionError(PAST_TEXT)
    booking.status = status
    booking.save(update_fields=['status', 'updated_at'])


@transaction.atomic
def confirm(booking_id) -> Booking:
    booking = _locked_booking(booking_id)
    refusal = block_refusal(booking.slot.master.user_id, booking.client_id)
    if refusal:
        raise TransitionError(refusal)
    if not _account_alive(booking.client_id):
        raise TransitionError(CLIENT_GONE_TEXT)
    _move(booking, (BookingStatus.PROPOSED,), BookingStatus.CONFIRMED)
    notify.booking_confirmed(booking)
    return booking


@transaction.atomic
def decline(booking_id) -> Booking:
    booking = _locked_booking(booking_id)
    _move(booking, LIVE_BOOKING_STATUSES, BookingStatus.DECLINED)
    notify.booking_declined(booking)
    return booking


@transaction.atomic
def cancel(booking_id) -> Booking:
    booking = _locked_booking(booking_id)
    _move(booking, LIVE_BOOKING_STATUSES, BookingStatus.CANCELLED)
    notify.booking_cancelled(booking)
    return booking


@transaction.atomic
def cancel_for(user_id, *, other_id=None) -> None:
    """A ban, a request to delete the account or a personal block (`other_id`): future bookings end.

    As a client the user cancels, as a master he declines; the other side gets the matching notice.
    """
    live = Booking.objects.filter(
        status__in=LIVE_BOOKING_STATUSES, slot__starts_at__gt=timezone.now(),
    ).select_related('slot__master').select_for_update(of=('self',))
    as_client, as_master = Q(client_id=user_id), Q(slot__master__user_id=user_id)
    if other_id is not None:
        as_client &= Q(slot__master__user_id=other_id)
        as_master &= Q(client_id=other_id)
    # One ordered query: two masters booked with each other may block each other at the same moment.
    for booking in live.filter(as_client | as_master).order_by('pk'):
        cancelled = booking.client_id == user_id
        booking.status = BookingStatus.CANCELLED if cancelled else BookingStatus.DECLINED
        booking.save(update_fields=['status', 'updated_at'])
        (notify.booking_cancelled if cancelled else notify.booking_declined)(booking)


@transaction.atomic
def decline_upcoming(profile) -> None:
    """A moderator took the master off the site: his future bookings end and the clients are told."""
    # A booking in progress waits on its slot and then sees that the profile is no longer public.
    list(upcoming_slots(profile).select_for_update().values_list('pk', flat=True))
    live = Booking.objects.filter(
        status__in=LIVE_BOOKING_STATUSES, slot__master=profile, slot__starts_at__gt=timezone.now(),
    ).select_related('slot').select_for_update(of=('self',))
    for booking in live.order_by('pk'):
        booking.status = BookingStatus.DECLINED
        booking.save(update_fields=['status', 'updated_at'])
        notify.booking_declined(booking)


@transaction.atomic
def expire_unanswered() -> None:
    """A proposal the master did not answer before its time came."""
    due = Booking.objects.filter(
        status=BookingStatus.PROPOSED, slot__starts_at__lte=timezone.now(),
    ).select_related('slot').select_for_update(of=('self',), skip_locked=True)
    for booking in due.order_by('pk'):
        booking.status = BookingStatus.EXPIRED
        booking.save(update_fields=['status', 'updated_at'])
        notify.booking_expired(booking)


def release_account(user) -> None:
    """For account anonymisation: end the live future bookings, then drop both sides' rows."""
    cancel_for(user.pk)
    Booking.objects.filter(client=user).delete()
    BookingSlot.objects.filter(master__user=user).delete()


def erase_old() -> None:
    """Past slots and their bookings are kept only for the retention period."""
    cutoff = timezone.now() - timedelta(days=settings.SERVICE_BOOKING_RETENTION_DAYS)
    BookingSlot.objects.filter(ends_at__lte=cutoff).delete()
