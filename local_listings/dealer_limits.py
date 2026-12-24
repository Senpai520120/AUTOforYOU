"""9.19: how many ads a dealer may keep, and the admin's two ways to raise it.

Partner mark: no limit. A live package: its limit. Otherwise the ordinary setting. Ads already published stay until
their own expiry when a mark or a package ends: the limit is asked only for a new submission or a restore.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from audit.models import AuditAction
from audit.services import log_action
from notifications.services import notify
from users.new_account import lock_users

from .models import DealerSubscription

CABINET_LINK = '/me/local-listings'
# The owner's decision: the dealer is told three days before a package ends.
WARN_BEFORE = timedelta(days=3)


class DealerGrantError(Exception):
    pass


def live_subscription(user) -> DealerSubscription | None:
    if not user.is_verified_dealer:
        return None
    now = timezone.now()
    return (DealerSubscription.objects.filter(user=user, starts_at__lte=now, ends_at__gt=now)
            .order_by('-starts_at', '-pk').first())


def active_listing_limit(user) -> int:
    """Most active and pending ads the user may have; 0 - no limit."""
    if user.is_partner:
        return 0
    if subscription := live_subscription(user):
        return subscription.max_active_listings
    return max(0, int(settings.LOCAL_LISTING_MAX_ACTIVE or 0))


def is_trusted_with_bulk(user) -> bool:
    """A partner or a package holder: the submission and photo rates must not stop a whole catalogue."""
    return user.is_partner or live_subscription(user) is not None


def _locked_user(user):
    lock_users(user.pk)
    return get_user_model().objects.get(pk=user.pk)


def set_partner(user, partner: bool, actor, request=None) -> bool:
    """True when the mark has changed. Only a verified dealer can get it."""
    with transaction.atomic():
        fresh = _locked_user(user)
        if fresh.is_partner_dealer == partner:
            return False
        if partner and (not fresh.is_verified_dealer or fresh.deleted_at is not None):
            raise DealerGrantError('Партнером може бути лише перевірений дилер.')
        fresh.is_partner_dealer = partner
        fresh.save(update_fields=['is_partner_dealer'])
        action = AuditAction.USER_PARTNER_ASSIGN if partner else AuditAction.USER_PARTNER_REVOKE
        log_action(actor, action, fresh, before={'partner': not partner}, after={'partner': partner},
                   request=request)
        if not partner and live_subscription(fresh) is None:
            notify(fresh.pk, 'dealer_plan_ended', {}, CABINET_LINK, override=(
                'Позначку «Партнер AUTOforYOU» знято',
                'Опубліковані оголошення залишаються до кінця строку. Нові подаються в межах звичайного ліміту.'))
    return True


def grant_plan(user, plan, actor, request=None) -> DealerSubscription:
    """A new period of `plan`; it starts when the periods already granted are over."""
    with transaction.atomic():
        fresh = _locked_user(user)
        if not fresh.is_verified_dealer or fresh.deleted_at is not None:
            raise DealerGrantError('Пакет видається лише перевіреному дилеру.')
        now = timezone.now()
        last_end = (DealerSubscription.objects.filter(user=fresh, ends_at__gt=now)
                    .order_by('-ends_at').values_list('ends_at', flat=True).first())
        starts_at = last_end or now
        subscription = DealerSubscription.objects.create(
            user=fresh, plan=plan, plan_name=plan.name, price_uah=plan.price_uah,
            duration_days=plan.duration_days, max_active_listings=plan.max_active_listings,
            starts_at=starts_at, ends_at=starts_at + timedelta(days=plan.duration_days), granted_by=actor)
        log_action(actor, AuditAction.DEALER_PLAN_GRANT, fresh, request=request, after={
            'subscription': subscription.pk, 'price_uah': str(subscription.price_uah),
            'max_active_listings': subscription.max_active_listings,
            'ends_at': subscription.ends_at.isoformat(),
        })
    return subscription


def close_periods(user) -> list[dict]:
    """Ends the current and the future periods now; returns what they were. The caller holds the user's lock.

    A period that has not begun becomes empty, so the history shows that it never worked.
    """
    now = timezone.now()
    rows = DealerSubscription.objects.filter(user=user, ends_at__gt=now)
    closed = [{'subscription': row.pk, 'starts_at': row.starts_at.isoformat(), 'ends_at': row.ends_at.isoformat()}
              for row in rows.order_by('starts_at', 'pk')]
    rows.filter(starts_at__gt=now).update(starts_at=now)
    rows.update(ends_at=now, ending_notified=True, ended_notified=True)  # whoever closes them tells the dealer
    return closed


def end_plans(user, actor, reason: str, request=None) -> bool:
    """An admin ends the package early. False when there is nothing to end."""
    with transaction.atomic():
        fresh = _locked_user(user)
        closed = close_periods(fresh)
        if not closed:
            return False
        log_action(actor, AuditAction.DEALER_PLAN_END, fresh, request=request, reason=reason,
                   before={'periods': closed})
        text = 'Пакет завершив адміністратор. Опубліковані оголошення залишаються до кінця строку.'
        if not fresh.is_partner:
            text += ' Нові подаються в межах звичайного ліміту.'
        notify(fresh.pk, 'dealer_plan_ended', {}, CABINET_LINK, override=('Пакет дилера завершено', text))
    return True


def drop_old_terms(user, actor) -> None:
    """The mark and the packages belong to one verification: the next approval must not bring them back.

    Called on approval of a dealer who is not verified at the moment. The caller holds the user's lock.
    """
    reason = 'verified again: the terms of the previous verification are over'
    if closed := close_periods(user):
        log_action(actor, AuditAction.DEALER_PLAN_END, user, reason=reason, before={'periods': closed})
    if user.is_partner_dealer:
        user.is_partner_dealer = False
        user.save(update_fields=['is_partner_dealer'])
        log_action(actor, AuditAction.USER_PARTNER_REVOKE, user, reason=reason,
                   before={'partner': True}, after={'partner': False})


def _notify_once(subscription, flag: str, ntype: str) -> bool:
    """The flag is taken first, so two workers cannot send the same notice."""
    with transaction.atomic():
        if not DealerSubscription.objects.filter(pk=subscription.pk, **{flag: False}).update(**{flag: True}):
            return False
        user = subscription.user
        replaced = DealerSubscription.objects.filter(user=user, ends_at__gt=subscription.ends_at).exists()
        if replaced or user.is_partner:  # nothing changes for the dealer
            return False
        date = timezone.localtime(subscription.ends_at).strftime('%d.%m.%Y')
        notify(user.pk, ntype, {'date': date}, CABINET_LINK)
    return True


def send_plan_notices() -> dict:
    now = timezone.now()
    rows = DealerSubscription.objects.select_related('user')
    ending = rows.filter(ending_notified=False, ends_at__gt=now, ends_at__lte=now + WARN_BEFORE)
    ended = rows.filter(ended_notified=False, ends_at__lte=now)
    return {
        'ending': sum(_notify_once(row, 'ending_notified', 'dealer_plan_ending') for row in ending),
        'ended': sum(_notify_once(row, 'ended_notified', 'dealer_plan_ended') for row in ended),
    }
