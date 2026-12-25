"""What a master does with requests: shared by the site API and the Telegram bot.

Refusals are DRF exceptions: a view lets them through, the bot shows their text. A foreign object is always a 404.
"""
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied, ValidationError

from . import feed, notify, workflow
from .feed_serializers import OfferCreateSerializer
from .models import OfferStatus, ProProfile, ProStatus, RequestOffer, ServiceRequest


def own_profile(user) -> ProProfile:
    """The caller's profile; a blocked master can read nothing back into the catalogue."""
    profile = get_object_or_404(ProProfile, user=user)
    if profile.status == ProStatus.BLOCKED:
        raise PermissionDenied('Профіль заблоковано модератором.')
    return profile


def public_profile(user) -> ProProfile:
    """The feed is for published masters; everybody else gets 404."""
    return get_object_or_404(ProProfile.objects.public(), user=user)


def incoming_requests(user):
    """Requests addressed to the caller's profile."""
    return ServiceRequest.objects.filter(master__user=user).select_related('author', 'master', 'category', 'review')


def change_status(user, pk, status) -> ServiceRequest:
    """Accept, decline or finish a request of the caller."""
    own_profile(user)
    service_request = get_object_or_404(incoming_requests(user), pk=pk)
    service_request = _run(workflow.change_request_status, service_request.pk, status, workflow.MASTER_TRANSITIONS)
    notify.status_changed_by_master(service_request)
    return service_request


def with_own_offers(requests, profile):
    """``own_offers`` of every request: the live answer of this master, if any."""
    return requests.prefetch_related(Prefetch(
        'offers', queryset=RequestOffer.objects.filter(master=profile).exclude(status=OfferStatus.WITHDRAWN),
        to_attr='own_offers',
    ))


def send_offer(user, pk, data: dict) -> RequestOffer:
    """The caller has checked the confirmed e-mail and the rate."""
    profile = public_profile(user)
    open_request = get_object_or_404(feed.visible_to(profile), pk=pk)
    serializer = OfferCreateSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    return _run(feed.create_offer, profile, open_request, dict(serializer.validated_data))


def _run(operation, *args):
    """A refused state change is a 400 with its reason."""
    try:
        return operation(*args)
    except workflow.TransitionError as error:
        raise ValidationError({'detail': error.messages[0]}) from None
