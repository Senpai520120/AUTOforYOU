"""Site (and Telegram, when linked) notifications of the directory. Texts carry no names or phones."""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.db.models import Count, Q
from django.utils import timezone

from notifications.models import Notification
from notifications.preferences import SITE, group_of, muted_users
from notifications.services import notify, notify_site_many

from .models import OpenRequest, RequestStatus

CLIENT_LINK = '/me/service-requests'
MASTER_LINK = '/me/master-requests'
PROFILE_LINK = '/me/master'
FEED_LINK = '/me/master-requests/feed'
CALENDAR_LINK = '/me/master-requests/calendar'
# A master hears about new requests of one client at most this many times a day.
NOTICES_PER_AUTHOR = 2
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


def review_replied(review):
    text = ('Майстер відповів на ваш відгук', f'Послуга: {review.request.category.name}.')
    notify(review.request.author_id, 'service_review_new', {}, CLIENT_LINK, override=text)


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


# 9.74: booking calendar. The notices carry the time only.

def _slot_context(booking):
    return {'time': timezone.localtime(booking.slot.starts_at).strftime('%d.%m о %H:%M')}


def booking_proposed(booking):
    notify(booking.slot.master.user_id, 'booking_proposed', _slot_context(booking), CALENDAR_LINK)


def booking_confirmed(booking):
    notify(booking.client_id, 'booking_confirmed', _slot_context(booking), CLIENT_LINK)


def booking_declined(booking):
    notify(booking.client_id, 'booking_declined', _slot_context(booking), CLIENT_LINK)


def booking_cancelled(booking):
    notify(booking.slot.master.user_id, 'booking_cancelled', _slot_context(booking), CALENDAR_LINK)


def booking_expired(booking):
    time = _slot_context(booking)['time']
    text = ('Запис скасовано', f'Майстер не відповів на запис {time}. Оберіть інший час.')
    notify(booking.client_id, 'booking_declined', {}, CLIENT_LINK, override=text)


def request_reported(report):
    _to_moderators('Скарга на заявку в стрічці.', ADMIN_REPORTS_LINK, excluded=report.party_ids())


# 9.70: feed of requests. No notice carries the text of a request, a name or a phone.

def _request_link(request_id) -> str:
    """The link also tells whose request a notice was about: no other record of the sending is kept."""
    return f'{FEED_LINK}?request={request_id}'


def open_request_published(open_request, masters):
    """To every suitable master, within the daily limits: all such notices and those about one client."""
    user_ids = list(masters.values_list('user_id', flat=True).distinct())
    now = timezone.now()
    day_ago = now - timedelta(days=1)
    today = Notification.objects.filter(
        user_id__in=user_ids, type=Notification.Type.OPEN_REQUEST_NEW, created_at__gte=day_ago,
    ).values_list('user_id').annotate(total=Count('pk')).order_by()
    authors_links = [
        _request_link(pk) for pk in OpenRequest.objects.filter(
            author_id=open_request.author_id, created_at__gte=day_ago - timedelta(days=1),
        ).values_list('pk', flat=True)
    ]
    sent_today = dict(today)
    from_author = dict(today.filter(link__in=authors_links))
    context = {'service': open_request.category.name, 'city': open_request.city.name}
    # With the site notices off there is no row to count, so what went to such a master is kept in the cache.
    muted = muted_users(user_ids, group_of(Notification.Type.OPEN_REQUEST_NEW), SITE)
    keys = {user_id: f'service-feed-notices:{user_id}' for user_id in muted}
    stored = cache.get_many(keys.values())
    for user_id in user_ids:
        unlisted = [row for row in stored.get(keys.get(user_id), []) if row[0] > day_ago.timestamp()]
        if (
            sent_today.get(user_id, 0) + len(unlisted) < settings.SERVICE_FEED_MASTER_DAILY_NOTICES
            and from_author.get(user_id, 0) + sum(author == open_request.author_id for _, author in unlisted)
            < NOTICES_PER_AUTHOR
        ):
            notify(user_id, 'open_request_new', context, _request_link(open_request.pk))
            if user_id in muted:
                row = (now.timestamp(), open_request.author_id)
                cache.set(keys[user_id], [*unlisted, row], timedelta(days=1).total_seconds())


def offer_received(open_request):
    notify(open_request.author_id, 'open_request_offer', {'service': open_request.category.name}, CLIENT_LINK)


def new_offers_received(open_request, count: int):
    # A fixed text: the template of the first offer has no place for the number.
    text = ('Нові відгуки на вашу заявку', f'Послуга: {open_request.category.name}. Нових відгуків: {count}.')
    notify(open_request.author_id, 'open_request_offer', {}, CLIENT_LINK, override=text)


def offer_chosen(service_request):
    notify(service_request.master.user_id, 'open_request_chosen', _context(service_request), MASTER_LINK)


def offers_turned_down(open_request, master_user_ids):
    notify_site_many(master_user_ids, 'open_request_ended', {'service': open_request.category.name}, FEED_LINK)


def open_request_closing(open_request):
    notify(open_request.author_id, 'open_request_closing', {'service': open_request.category.name}, CLIENT_LINK)


def open_request_without_offers(open_request):
    catalogue = f'/services/{open_request.category.slug}?city={open_request.city_id}'
    notify(open_request.author_id, 'open_request_no_offers', {'service': open_request.category.name}, catalogue)


def outcome_reported(service_request):
    context = {'service': service_request.category.name, 'status': service_request.get_client_outcome_display()}
    notify(service_request.master.user_id, 'service_request_status', context, MASTER_LINK)


def open_request_hidden(open_request):
    notify(open_request.author_id, 'open_request_hidden', {'service': open_request.category.name}, CLIENT_LINK,
           telegram=False)
