"""The photo Meta downloads (task 5.6): a signed short-lived link, rendered on the fly, while the ad is active."""
import logging

from django.http import Http404, HttpResponse
from rest_framework.permissions import AllowAny
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from instagram import content, service
from instagram.models import LIVE_STATUSES, InstagramPost

logger = logging.getLogger(__name__)


class PhotoThrottle(AnonRateThrottle):
    scope = 'instagram_photo'


class InstagramPhotoView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [PhotoThrottle]
    schema = None  # not part of the public API

    def perform_content_negotiation(self, request, force=False):
        # The answer is a JPEG whatever the client accepts; DRF would answer 406 to `Accept: image/*`.
        return super().perform_content_negotiation(request, force=True)

    def get(self, request, token: str):
        post_id = content.post_id_from_token(token)
        post = (InstagramPost.objects.filter(pk=post_id, status__in=LIVE_STATUSES)
                .select_related('local_listing__owner').first()) if post_id else None
        listing = post.local_listing if post else None
        if service.withdrawal_reason(listing) or not service.c2c_enabled():
            raise Http404
        photo = content.photo_of(listing)
        if photo is None:
            raise Http404
        try:
            with photo.open('rb') as source:
                data = content.instagram_jpeg(source)
        except OSError as exc:
            logger.warning('instagram.photo unreadable listing=%s error=%s', listing.pk, type(exc).__name__)
            raise Http404 from None
        response = HttpResponse(data, content_type='image/jpeg')
        response['Cache-Control'] = 'no-store'
        return response
