"""API of the feed of requests (9.70). Rules live in feed.py; a foreign object is always 404."""
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Prefetch
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, permissions, serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from core.throttles import PageDataMixin
from core.uploads import ImageUploadError, private_file_response
from integrations.captcha import require_captcha
from local_listings.submission import prepare_photo
from messaging.throttles import MessagePhotoViewThrottle
from reports.models import Report
from users.authentication import CookieJWTAuthentication
from users.permissions import IsEmailVerified

from . import feed, notify, workflow
from .feed_serializers import (
    ChooseSerializer,
    ChosenSerializer,
    ClientOfferSerializer,
    ExtendSerializer,
    FeedItemSerializer,
    FeedSettingsSerializer,
    FeedUnseenSerializer,
    MyOfferSerializer,
    MyOpenRequestSerializer,
    OfferCreateSerializer,
    OpenRequestCreateSerializer,
    RequestPhotoSerializer,
    photo_link,
)
from .models import OfferStatus, OpenRequest, OpenRequestPhoto, ProProfile, RequestOffer
from .serializers import ReviewReportSerializer


def _run(operation, *args):
    """A refused state change is a 400 with its reason."""
    try:
        return operation(*args)
    except workflow.TransitionError as error:
        raise serializers.ValidationError({'detail': error.messages[0]})


def _valid(serializer_class, data):
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class _CreateThrottleMixin:
    """The general limit on every method, the scoped one on POST only."""

    def get_throttles(self):
        if self.request.method == 'POST':
            return [UserRateThrottle(), ScopedRateThrottle()]
        return [UserRateThrottle()]

    def get_permissions(self):
        if self.request.method == 'POST':
            return [permissions.IsAuthenticated(), IsEmailVerified()]
        return [permissions.IsAuthenticated()]


def _own_requests(user):
    requests = OpenRequest.objects.filter(author=user).select_related('category', 'city').prefetch_related('photos')
    return feed.with_offers_count(requests)


def _request_data(user, pk):
    return MyOpenRequestSerializer(_own_requests(user).get(pk=pk)).data


class OpenRequestListCreateView(_CreateThrottleMixin, generics.ListAPIView):
    """The caller's own requests to all masters."""
    serializer_class = MyOpenRequestSerializer
    throttle_scope = 'service_request'

    def get_queryset(self):
        return _own_requests(self.request.user)

    @extend_schema(request=OpenRequestCreateSerializer, responses={201: MyOpenRequestSerializer})
    def post(self, request):
        require_captcha(request, request.data, point='service_request')
        data = _valid(OpenRequestCreateSerializer, request.data)
        open_request = _run(feed.create_open_request, request.user, dict(data))
        return Response(_request_data(request.user, open_request.pk), status=status.HTTP_201_CREATED)


class OpenRequestDetailView(generics.RetrieveAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = MyOpenRequestSerializer

    def get_queryset(self):
        return _own_requests(self.request.user)


class OpenRequestExtendView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsEmailVerified]

    @extend_schema(request=ExtendSerializer, responses=MyOpenRequestSerializer)
    def post(self, request, pk):
        get_object_or_404(OpenRequest, pk=pk, author=request.user)
        _run(feed.extend, pk, _valid(ExtendSerializer, request.data)['days'])
        return Response(_request_data(request.user, pk))


class OpenRequestCloseView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=None, responses=MyOpenRequestSerializer)
    def post(self, request, pk):
        get_object_or_404(OpenRequest, pk=pk, author=request.user)
        _run(feed.close, pk)
        return Response(_request_data(request.user, pk))


@extend_schema(parameters=[OpenApiParameter('sort', str, enum=list(feed.OFFER_ORDERS))])
class OpenRequestOfferListView(generics.ListAPIView):
    """Offers of the caller's request with the public cards of their masters."""
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = ClientOfferSerializer

    def get_queryset(self):
        open_request = get_object_or_404(OpenRequest, pk=self.kwargs['pk'], author=self.request.user)
        order = feed.OFFER_ORDERS.get(self.request.query_params.get('sort', feed.DEFAULT_OFFER_ORDER))
        if order is None:
            raise serializers.ValidationError({'detail': 'Невідоме сортування.'})
        return feed.visible_offers().filter(request=open_request).order_by(*order)

    def list(self, request, *args, **kwargs):
        offers = self.paginate_queryset(self.get_queryset())
        cards = (
            ProProfile.objects.public().with_saves_count()
            .select_related('city', 'region', 'user__messaging_preference')
            .prefetch_related('services__category', 'photos').in_bulk([offer.master_id for offer in offers])
        )
        context = {**self.get_serializer_context(), 'public_profiles': cards}
        return self.get_paginated_response(ClientOfferSerializer(offers, many=True, context=context).data)


class ChooseOfferView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsEmailVerified]

    @extend_schema(request=ChooseSerializer, responses=ChosenSerializer)
    def post(self, request, pk, offer_pk):
        get_object_or_404(RequestOffer, pk=offer_pk, request_id=pk, request__author=request.user)
        data = _valid(ChooseSerializer, request.data)
        service_request = _run(feed.choose_offer, request.user, pk, offer_pk, data['contact_phone'])
        return Response({'service_request': service_request.pk})


class OpenRequestPhotoListView(APIView):
    """The client adds photos to his own request while it is open."""
    permission_classes = [permissions.IsAuthenticated, IsEmailVerified]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'uploads'

    @extend_schema(
        request={'multipart/form-data': {'type': 'object', 'properties': {
            'image': {'type': 'string', 'format': 'binary'}}}},
        responses={201: RequestPhotoSerializer},
    )
    def post(self, request, pk):
        get_object_or_404(OpenRequest, pk=pk, author=request.user)
        upload = request.FILES.get('image')
        if upload is None:
            raise serializers.ValidationError({'detail': 'Файл не передано (поле image).'})
        try:
            image, thumbnail = prepare_photo(upload)
        except ImageUploadError as error:
            raise serializers.ValidationError({'detail': str(error)})
        photo = _run(feed.add_photo, pk, image, thumbnail)
        return Response(photo_link(photo), status=status.HTTP_201_CREATED)


# Named by hand: the two authentication classes would otherwise claim one schema component name.
_PHOTO_AUTH = [{'jwtAuth': []}, {'cookieAuth': []}]


class OpenRequestPhotoView(APIView):
    """The private file of a photo; anybody who may not see the request gets 404."""
    permission_classes = [permissions.IsAuthenticated]
    # JWT first, so a guest gets 401; the Django session is for the thumbnails in the admin.
    authentication_classes = [CookieJWTAuthentication, SessionAuthentication]
    # A page of the feed loads many thumbnails: the general limit would run out.
    throttle_classes = [MessagePhotoViewThrottle]

    @extend_schema(
        parameters=[OpenApiParameter('thumb', OpenApiTypes.BOOL)],
        responses={(200, 'image/*'): OpenApiTypes.BINARY},
        auth=_PHOTO_AUTH,
    )
    def get(self, request, pk):
        user = request.user
        moderator = user.is_staff and user.has_perm('services.moderate_proprofile')
        photos = OpenRequestPhoto.objects.all() if moderator else feed.visible_photos(user)
        photo = get_object_or_404(photos, pk=pk)
        return private_file_response(photo.thumbnail if request.query_params.get('thumb') == '1' else photo.image)

    @extend_schema(responses={204: None}, auth=_PHOTO_AUTH)
    def delete(self, request, pk):
        photo = get_object_or_404(OpenRequestPhoto, pk=pk, request__author=request.user)
        _run(feed.remove_photo, photo)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _public_profile(user) -> ProProfile:
    """The feed is for published masters; everybody else gets 404."""
    return get_object_or_404(ProProfile.objects.public(), user=user)


@extend_schema(parameters=[OpenApiParameter('city', int), OpenApiParameter('category', str)])
class FeedView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = FeedItemSerializer

    def get_queryset(self):
        profile = _public_profile(self.request.user)
        city = self.request.query_params.get('city', '')
        city_id = int(city) if city.isascii() and city.isdigit() and len(city) < 10 else None
        feed.mark_feed_seen(profile)
        requests = feed.in_city(feed.visible_to(profile), profile, city_id)
        if category := self.request.query_params.get('category'):
            requests = requests.filter(category__slug=category)
        own = Prefetch(
            'offers', queryset=RequestOffer.objects.filter(master=profile).exclude(status=OfferStatus.WITHDRAWN),
            to_attr='own_offers',
        )
        reported = Exists(Report.objects.filter(reporter=profile.user_id, open_request=OuterRef('pk')))
        return feed.with_offers_count(
            requests.annotate(reported=reported).select_related('category', 'city').prefetch_related(own, 'photos')
        ).order_by('-created_at', '-pk')


class FeedUnseenView(PageDataMixin, APIView):
    """The number for the badge next to the feed."""
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses=FeedUnseenSerializer)
    def get(self, request):
        return Response({'count': feed.unseen_count(_public_profile(request.user))})


class FeedSettingsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses=FeedSettingsSerializer)
    def get(self, request):
        return Response(FeedSettingsSerializer(_public_profile(request.user)).data)

    @extend_schema(request=FeedSettingsSerializer, responses=FeedSettingsSerializer)
    def patch(self, request):
        profile = _public_profile(request.user)
        serializer = FeedSettingsSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class OfferCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsEmailVerified]
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'service_offer'

    @extend_schema(request=OfferCreateSerializer, responses={201: MyOfferSerializer})
    def post(self, request, pk):
        profile = _public_profile(request.user)
        open_request = get_object_or_404(feed.visible_to(profile), pk=pk)
        data = _valid(OfferCreateSerializer, request.data)
        offer = _run(feed.create_offer, profile, open_request, dict(data))
        return Response(MyOfferSerializer(offer).data, status=status.HTTP_201_CREATED)


class FeedReportView(APIView):
    """A master's complaint about a request he may see; moderators handle it in the common report queue."""
    permission_classes = [permissions.IsAuthenticated, IsEmailVerified]
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'reports'

    @extend_schema(request=ReviewReportSerializer, responses={201: None})
    def post(self, request, pk):
        profile = _public_profile(request.user)
        open_request = get_object_or_404(feed.visible_to(profile), pk=pk)
        data = _valid(ReviewReportSerializer, request.data)
        duplicate = serializers.ValidationError({'detail': 'Ви вже поскаржилися на цю заявку.'})
        if Report.objects.filter(reporter=request.user, open_request=open_request).exists():
            raise duplicate
        try:
            with transaction.atomic():
                report = Report.objects.create(reporter=request.user, open_request=open_request, **data)
        except IntegrityError:
            raise duplicate
        notify.request_reported(report)
        return Response(status=status.HTTP_201_CREATED)


class MyOfferListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = MyOfferSerializer

    def get_queryset(self):
        user = self.request.user
        return (
            RequestOffer.objects.filter(master__user=user)
            .exclude(feed.blocked_with(user.pk, 'request__author_id'))
            .select_related('request__category', 'request__city', 'request__service_request')
            .prefetch_related('request__photos')
            .order_by('-created_at', '-pk')
        )


class OfferWithdrawView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=None, responses=MyOfferSerializer)
    def post(self, request, pk):
        get_object_or_404(RequestOffer, pk=pk, master__user=request.user)
        offer = _run(feed.withdraw_offer, pk)
        return Response(MyOfferSerializer(offer).data)
