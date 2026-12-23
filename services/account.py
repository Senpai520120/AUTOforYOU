"""What account export and account anonymisation do with the data of this app."""
from django.db import transaction
from django.db.models import Q

from users.display import DELETED_NAME, public_display_name

from .models import (
    OPEN_REQUEST_STATUSES,
    ProProfile,
    ProReview,
    ProStatus,
    RequestStatus,
    SavedMaster,
    ServiceRequest,
)

_REVIEW_FIELDS = ('quality', 'politeness', 'punctuality', 'text', 'reply', 'created_at')
_REQUEST_FIELDS = (
    'category__name', 'car_make', 'car_model', 'car_year', 'description', 'desired_date', 'status', 'created_at',
)


def export_services_data(user) -> dict:
    profile = ProProfile.objects.filter(user=user).select_related('city').first()
    data = {
        'pro_profile': None,
        'saved_masters': _saved_masters(user),
        'service_requests': list(
            ServiceRequest.objects.filter(author=user).order_by('pk')
            .values('master__display_name', 'contact_phone', 'consent_at', *_REQUEST_FIELDS)),
        'service_requests_received': [],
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
        'services': list(profile.services.values('category__name', 'price_from', 'currency')),
        'photos': [{'url': p.image.url, 'caption': p.caption} for p in profile.photos.all()],
    }
    data['service_requests_received'] = [
        {'client': public_display_name(r.author), **{name: _value(r, name) for name in _REQUEST_FIELDS}}
        for r in profile.requests.select_related('author', 'category').order_by('pk')
    ]
    return data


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
    profile = ProProfile.objects.filter(user=user).first()
    involved = Q(author=user) | Q(master__user=user)
    ServiceRequest.objects.filter(involved, status__in=OPEN_REQUEST_STATUSES).update(status=RequestStatus.CANCELLED)
    ServiceRequest.objects.filter(author=user).update(
        contact_phone='', description='', car_make='', car_model='', car_year=None)
    if profile is None:
        return
    # Clients agreed to share the phone with this master only.
    ServiceRequest.objects.filter(master=profile).update(contact_phone='')
    ProReview.objects.filter(request__master=profile).update(reply='', replied_at=None)
    files = [file for photo in profile.photos.all() for file in (photo.image, photo.thumbnail)]
    profile.photos.all().delete()
    ProProfile.objects.filter(pk=profile.pk).update(
        display_name=DELETED_NAME, phone='', address='', description='', schedule='', moderation_comment='',
        status=ProStatus.DRAFT, is_verified=False, verified_at=None, verified_by=None,
    )
    transaction.on_commit(lambda: [file.delete(save=False) for file in files])
