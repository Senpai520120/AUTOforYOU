"""9.4: an ad that several trusted users complain about leaves the catalog until a moderator looks at it."""
from datetime import timedelta

from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from audit.models import AuditAction
from audit.services import log_action
from local_listings.models import LocalListing, ModerationThresholds, StatusTrigger
from local_listings.moderation_notify import (
    DEFERRED,
    notify_account_warning,
    notify_listing_hidden,
    notify_moderators,
    notify_report_reviewed,
)
from local_listings.services import send_back_to_moderation
from payments.models import HELD_STATUSES, Payment
from users.avatars import remove_avatar_by_moderator

from .models import Report, against_q

# An account whose complaints were rejected this many times is not trusted to hide anything.
MAX_DISMISSED_REPORTS = 3
# A rejected complaint is held against its author only this long after it was made.
DISMISSED_COUNTS_FOR = timedelta(days=180)
# One complaint never hides an ad: a lower stored threshold (only possible past the admin form) means "off".
MIN_AUTOHIDE_REPORTS = 2
# LiqPay has the money or is taking it right now.
_PAYMENT_HELD_STATUSES = (*HELD_STATUSES, 'processing')

# Shown to the seller: nothing about who complained or how many complaints it takes.
AUTOHIDE_REASON = 'Надійшли скарги користувачів. Оголошення тимчасово знято з каталогу до перевірки модератором.'


def close_report(
    report: Report, actor, new_status: str, request=None, decision: str = '', action_taken: bool | None = None,
) -> bool:
    """Status of the complaint, the audit row and the notice to its author.

    Only an open complaint is decided: False, and nothing happens, when it has been answered meanwhile.
    """
    with transaction.atomic():
        if not Report.objects.select_for_update().filter(pk=report.pk, status=Report.Status.NEW).values_list('pk'):
            return False
        before = {'status': Report.Status.NEW}
        after = {'status': new_status}
        report.status = new_status
        if new_status == Report.Status.DISMISSED:
            action_taken = False
        elif decision in (Report.Decision.WARNING, Report.Decision.BLOCKED):
            action_taken = True
        report.action_taken = action_taken
        if decision:
            report.decision = after['decision'] = decision
        report.save(update_fields=['status', 'decision', 'action_taken'])
        action = AuditAction.REPORT_DISMISS if new_status == Report.Status.DISMISSED else AuditAction.REPORT_REVIEW
        log_action(actor, action, report, request=request, before=before, after=after)
        notify_report_reviewed(report)  # 4.5b: the author learns the outcome, no details about the other side
    return True


def _decidable_by(reports, actor):
    """Open complaints that a decision of `actor` may answer: none against them, and not their own.

    What is left stays open for another moderator. A superuser may answer their own complaint.
    """
    reports = reports.exclude(against_q(actor))
    if not actor.is_superuser:
        reports = reports.exclude(reporter=actor)
    return reports.select_for_update(of=('self',))


def close_user_reports(target, actor, decision: str, request=None) -> int:
    """9.26: one decision about a person answers every open complaint about them. Returns how many."""
    with transaction.atomic():
        reports = list(_decidable_by(Report.objects.filter(reported_user=target, status=Report.Status.NEW), actor))
        for report in reports:
            close_report(report, actor, Report.Status.REVIEWED, request=request, decision=decision)
    return len(reports)


def close_open_request_reports(open_request, actor, request=None) -> int:
    """The request has left the feed by a moderator's decision: every open complaint on it is answered."""
    with transaction.atomic():
        reports = list(_decidable_by(
            Report.objects.filter(open_request=open_request, status=Report.Status.NEW), actor))
        for report in reports:
            close_report(report, actor, Report.Status.REVIEWED, request=request, action_taken=True)
    return len(reports)


def warn_user(target, actor, reason: str, request=None) -> int:
    """9.26: a warning to the reported person. Returns the complaints it closed; 0 means nothing was done."""
    with transaction.atomic():
        closed = close_user_reports(target, actor, Report.Decision.WARNING, request=request)
        if closed:
            log_action(actor, AuditAction.USER_WARN, target, reason=reason, request=request)
            notify_account_warning(target, reason)
    return closed


def remove_reported_avatar(target, actor, reason: str, request=None) -> bool:
    """Removes the photo of a person and answers the complaints about the photo; the rest stay open.

    False — the photo was already gone: the complaints are answered with the neutral outcome, nobody is warned.
    """
    with transaction.atomic():
        removed = remove_avatar_by_moderator(target, actor, reason, request=request)
        decision = Report.Decision.WARNING if removed else ''
        for report in _decidable_by(Report.objects.filter(
                reported_user=target, reason=Report.Reason.PROFILE_PHOTO, status=Report.Status.NEW), actor):
            close_report(report, actor, Report.Status.REVIEWED, request=request, decision=decision)
    return removed


def close_listing_reports(listing: LocalListing, actor, request=None, action_taken: bool | None = None) -> None:
    """A moderator has decided about the ad: every open complaint on it is answered.

    The only rule of the kind: each decision calls this in its own transaction. The outcome is neutral
    (reviewed): only the explicit "dismiss complaints" action counts against the authors.
    """
    with transaction.atomic():
        for report in _decidable_by(Report.objects.filter(listing=listing, status=Report.Status.NEW), actor):
            close_report(report, actor, Report.Status.REVIEWED, request=request, action_taken=action_taken)
        _mark_deferred(listing, None)


def _open_reports(listing: LocalListing):
    """Open complaints of active accounts about the content as it is published now."""
    reports = Report.objects.filter(
        listing=listing, status=Report.Status.NEW, reporter__is_active=True,
    ).exclude(reporter_id=listing.owner_id)
    # Approvals made before decisions closed complaints have left older ones open.
    if listing.moderated_at:
        reports = reports.filter(created_at__gt=listing.moderated_at)
    return reports


def _people(reports) -> int:
    return reports.aggregate(people=Count('reporter', distinct=True))['people']


def _trusted_reporters(listing: LocalListing, account_days: int) -> int:
    """Those of them whose complaints may hide the ad."""
    # A moderator has already answered them about this ad: they cannot hide it again.
    answered = Report.objects.filter(
        listing=listing, status__in=[Report.Status.REVIEWED, Report.Status.DISMISSED],
    ).values('reporter_id')
    often_wrong = (
        Report.objects.filter(status=Report.Status.DISMISSED, created_at__gt=timezone.now() - DISMISSED_COUNTS_FOR)
        .values('reporter_id')
        .annotate(total=Count('pk')).filter(total__gte=MAX_DISMISSED_REPORTS).order_by().values('reporter_id')
    )
    return _people(_open_reports(listing).filter(
        reporter__is_email_verified=True,
        reporter__is_banned=False,
        reporter__phone_verified_at__isnull=False,
        reporter__deleted_at__isnull=True,
        reporter__created_at__lte=timezone.now() - timedelta(days=account_days),
    ).exclude(reporter_id__in=answered).exclude(reporter_id__in=often_wrong))


def _seller_has_paid(listing: LocalListing) -> bool:
    """Paid days are running or money is on its way: hiding would burn it, so a person decides."""
    if listing.promoted_until is not None and listing.promoted_until > timezone.now():
        return True
    # An unpaid checkout protects nothing: anyone can open one.
    return Payment.objects.filter(
        local_listing=listing, purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE, status=Payment.Status.PENDING,
        liqpay_status__in=_PAYMENT_HELD_STATUSES,
    ).exists()


def _mark_deferred(listing: LocalListing, at) -> None:
    """Set while the complaints wait for a person; update() leaves the rest of the row alone."""
    LocalListing.objects.filter(pk=listing.pk).update(autohide_deferred_at=at)
    listing.autohide_deferred_at = at


def autohide_reported_listing(listing_id: int) -> bool:
    """Send a published ad back to moderation when the complaints reach the threshold. True - hidden now.

    Moderators are told instead, once per crossing, when the ad is paid for, or when the threshold is reached
    only together with accounts that may not hide anything.
    """
    config = ModerationThresholds.load()
    threshold = config.autohide_reports
    if threshold < MIN_AUTOHIDE_REPORTS:
        return False
    with transaction.atomic():
        # Parallel complaints queue on the row: the second one finds the ad already pending.
        listing = LocalListing.objects.select_for_update().get(pk=listing_id)
        if listing.status != LocalListing.Status.ACTIVE:
            return False
        people = _trusted_reporters(listing, config.autohide_account_days)
        enough = people >= threshold
        if not enough or _seller_has_paid(listing):
            if enough or _people(_open_reports(listing)) >= threshold:
                if listing.autohide_deferred_at is None:  # not on every further complaint
                    _mark_deferred(listing, timezone.now())
                    notify_moderators(DEFERRED, listing)
            elif listing.autohide_deferred_at:
                _mark_deferred(listing, None)  # the next crossing is news again
            return False
        _mark_deferred(listing, None)
        why = f'Автоматично за скаргами: {people}.'
        send_back_to_moderation(listing, trigger=StatusTrigger.COMPLAINTS, reason=why)  # tells the moderators
        log_action(
            None, AuditAction.LISTING_HIDE, listing, reason=why,
            before={'status': LocalListing.Status.ACTIVE}, after={'status': listing.status},
        )
        notify_listing_hidden(listing, AUTOHIDE_REASON)
    return True
