"""What account export and account anonymisation do with the data of this app."""
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from users.display import DELETED_NAME, public_display_name

from .booking import release_account
from .models import (
    ALIVE_CHOSEN_STATUSES,
    OPEN_REQUEST_STATUSES,
    Booking,
    BookingSlot,
    FeedStatus,
    OfferStatus,
    OpenRequest,
    OpenRequestPhoto,
    ProProfile,
    ProReview,
    ProStatus,
    RequestOffer,
    RequestStatus,
    SavedMaster,
    ServiceRequest,
)

_REVIEW_FIELDS = ('quality', 'politeness', 'punctuality', 'text', 'reply', 'created_at')
_REQUEST_FIELDS = (
    'category__name', 'car_make', 'car_model', 'car_year', 'description', 'desired_date', 'status', 'created_at',
    'accepted_at', 'client_outcome',
)
_OPEN_REQUEST_FIELDS = (
    'category__name', 'city__name', 'car_make', 'car_model', 'car_year', 'description', 'visit', 'budget_uah',
    'status', 'created_at', 'expires_at',
)
_OFFER_FIELDS = ('request__category__name', 'price_uah', 'price_type', 'text', 'status', 'created_at')


def export_services_data(user) -> dict:
    profile = ProProfile.objects.filter(user=user).select_related('city').first()
    data = {
        'pro_profile': None,
        'saved_masters': _saved_masters(user),
        'service_requests': list(
            ServiceRequest.objects.filter(author=user).order_by('pk')
            .values('master__display_name', 'contact_phone', 'consent_at', *_REQUEST_FIELDS)),
        'service_requests_received': [],
        'open_requests': _open_requests(user),
        'service_bookings': [
            {'master': row['slot__master__display_name'], 'starts_at': row['slot__starts_at'],
             'status': row['status']}
            for row in Booking.objects.filter(client=user).order_by('pk')
            .values('slot__master__display_name', 'slot__starts_at', 'status')
        ],
        'booking_slots': list(
            BookingSlot.objects.filter(master__user=user).order_by('pk').values('starts_at', 'ends_at')),
        'open_request_offers': list(
            RequestOffer.objects.filter(master__user=user).order_by('pk').values(*_OFFER_FIELDS)),
        'service_reviews_written': list(
            ProReview.objects.filter(request__author=user).order_by('pk').values(*_REVIEW_FIELDS)),
        'service_reviews_received': list(
            ProReview.objects.filter(request__master__user=user).order_by('pk').values(*_REVIEW_FIELDS)),
    }
    if profile is None:
        return data
    data['pro_profile'] = {
        'display_name': profile.display_name, 'kind': profile.kind, 'phone': profile.phone,
        'city': profile.city.name if profile.city else '', 'address': profile.address,
        'description': profile.description, 'schedule': profile.schedule,
        'works_on_site': profile.works_on_site, 'status': profile.status,
        'moderation_comment': profile.moderation_comment, 'is_verified': profile.is_verified,
        'created_at': profile.created_at,
        'jobs_done_count': profile.jobs_done_count,
        'notify_open_requests': profile.notify_open_requests,
        'feed_seen_at': profile.feed_seen_at,
        'services': list(profile.services.values('category__name', 'price_from', 'currency')),
        'photos': [{'url': p.image.url, 'caption': p.caption} for p in profile.photos.all()],
        'works': [
            {'before': w.before.url, 'after': w.after.url, 'text': w.text, 'price_uah': w.price_uah}
            for w in profile.works.all()
        ],
    }
    data['service_requests_received'] = [
        _received_request(r) for r in profile.requests.select_related('author', 'category').order_by('pk')
    ]
    return data


def _received_request(service_request):
    row = {'client': public_display_name(service_request.author),
           **{name: _value(service_request, name) for name in _REQUEST_FIELDS}}
    # What the cabinet hides from the master (IncomingRequestSerializer) is not handed out here either.
    if service_request.from_feed and service_request.status not in ALIVE_CHOSEN_STATUSES:
        row.update(description='', car_make='', car_model='', car_year=None)
    return row


def _open_requests(user):
    photos = {}
    for pk, request_id in OpenRequestPhoto.objects.filter(request__author=user).values_list('pk', 'request_id'):
        # private files: the link works for the signed-in author
        photos.setdefault(request_id, []).append(reverse('service-open-request-photo', args=[pk]))
    rows = OpenRequest.objects.filter(author=user).order_by('pk').values('pk', *_OPEN_REQUEST_FIELDS)
    return [{**row, 'photos': photos.get(row.pop('pk'), [])} for row in rows]


def _saved_masters(user):
    """An unavailable master is not named here either, as in «Мої майстри»."""
    rows = SavedMaster.objects.filter(user=user).order_by('pk')
    names = dict(
        ProProfile.objects.public().filter(pk__in=rows.values('profile_id')).values_list('pk', 'display_name'))
    return [
        {'master': names.get(row.profile_id, 'Майстер більше недоступний'), 'created_at': row.created_at}
        for row in rows
    ]


def _value(obj, path):
    for name in path.split('__'):
        obj = getattr(obj, name)
    return obj


def anonymize_services_data(user):
    """Rows the other side relies on stay, without the personal data of the leaving account."""
    SavedMaster.objects.filter(user=user).delete()
    release_account(user)
    _anonymize_feed(user)
    profile = ProProfile.objects.filter(user=user).first()
    involved = Q(author=user) | Q(master__user=user)
    live = ServiceRequest.objects.filter(involved, status__in=OPEN_REQUEST_STATUSES)
    # The other side sees who left: the client cancels, the master declines.
    live.filter(author=user).update(status=RequestStatus.CANCELLED)
    live.filter(master__user=user).update(status=RequestStatus.DECLINED)
    ServiceRequest.objects.filter(author=user).update(
        contact_phone='', description='', car_make='', car_model='', car_year=None)
    if profile is None:
        return
    # Clients agreed to share the phone with this master only.
    ServiceRequest.objects.filter(master=profile).update(contact_phone='')
    ProReview.objects.filter(request__master=profile).update(reply='', replied_at=None)
    profile.photos.all().delete()
    profile.works.all().delete()
    ProProfile.objects.filter(pk=profile.pk).update(
        display_name=DELETED_NAME, phone='', address='', description='', schedule='', moderation_comment='',
        status=ProStatus.DRAFT, is_verified=False, verified_at=None, verified_by=None,
        jobs_done_count=0, last_job_done_at=None, feed_seen_at=None,
    )


def _anonymize_feed(user):
    """Open requests close, offers of both sides leave the game, free texts are erased."""
    now = timezone.now()
    own = OpenRequest.objects.filter(author=user)
    # Lock, then close: a parallel upload waits and finds the request closed, so no photo appears after the deletion.
    list(own.select_for_update(no_key=True).values_list('pk', flat=True))
    received = RequestOffer.objects.filter(request__in=own)
    received.filter(status=OfferStatus.ACTIVE).update(status=OfferStatus.NOT_CHOSEN)
    # A master's answer may repeat what the client wrote.
    received.update(text='')
    own.filter(status=FeedStatus.OPEN).update(status=FeedStatus.CLOSED, closed_at=now)
    own.update(description='', car_make='', car_model='', car_year=None, text_erased_at=now)
    OpenRequestPhoto.objects.filter(request__in=own).delete()
    made = RequestOffer.objects.filter(master__user=user)
    made.filter(status=OfferStatus.ACTIVE).update(status=OfferStatus.WITHDRAWN)
    made.update(text='')
