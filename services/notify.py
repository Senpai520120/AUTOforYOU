"""Site (and Telegram, when linked) notifications of the directory. Texts carry no names or phones."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db.models import Q

from notifications.services import notify

from .models import RequestStatus

CLIENT_LINK = '/me/service-requests'
MASTER_LINK = '/me/master-requests'
PROFILE_LINK = '/me/master'
ADMIN_PROFILES_LINK = '/admin/services/proprofile/?status__exact=moderation'
ADMIN_REPORTS_LINK = '/admin/reports/report/?status__exact=new'


def _context(service_request):
    return {'service': service_request.category.name, 'status': service_request.get_status_display()}


def request_created(service_request):
    notify(service_request.master.user_id, 'service_request_new', _context(service_request), MASTER_LINK)


def status_changed_by_master(service_request):
    # A finished job asks for a review instead of only reporting the status.
    done = service_request.status == RequestStatus.DONE
    notify(service_request.author_id, 'service_review_ask' if done else 'service_request_status',
           _context(service_request), CLIENT_LINK)


def cancelled_by_client(service_request):
    notify(service_request.master.user_id, 'service_request_status', _context(service_request), MASTER_LINK)


def review_created(review):
    notify(review.request.master.user_id, 'service_review_new', {'rating': review.score}, MASTER_LINK)


def profile_decided(profile):
    context = {'status': profile.get_status_display(), 'reason': profile.moderation_comment}
    notify(profile.user_id, 'service_profile_status', context, PROFILE_LINK)


def _moderator_ids():
    holders = Permission.objects.filter(content_type__app_label='services', codename='moderate_proprofile')
    return get_user_model().objects.filter(
        Q(is_superuser=True) | Q(groups__permissions__in=holders) | Q(user_permissions__in=holders),
        is_active=True, deleted_at__isnull=True,
    ).values_list('pk', flat=True).distinct()


def _to_moderators(subject: str, link: str, excluded=()):
    for user_id in _moderator_ids().exclude(pk__in=excluded):
        notify(user_id, 'service_moderation', {'service': subject}, link, telegram=False)


def profile_submitted():
    _to_moderators('Профіль майстра чекає перевірки.', ADMIN_PROFILES_LINK)


def review_reported(report):
    # 9.26: whoever has a side in the complaint is not told of it.
    _to_moderators('Скарга на відгук про майстра.', ADMIN_REPORTS_LINK, excluded=report.party_ids())
