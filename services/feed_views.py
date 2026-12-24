"""API of the feed of requests (9.70). Rules live in feed.py; a foreign object is always 404."""
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, permissions, serializers, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from integrations.captcha import require_captcha
from users.permissions import IsEmailVerified

from . import feed, workflow
from .feed_serializers import (
    ChooseSerializer,
    ChosenSerializer,
    ClientOfferSerializer,
    ExtendSerializer,
    FeedItemSerializer,
    FeedSettingsSerializer,
    MyOfferSerializer,
    MyOpenRequestSerializer,
    OfferCreateSerializer,
    OpenRequestCreateSerializer,
)
from .models import OfferStatus, OpenRequest, ProProfile, RequestOffer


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
    return feed.with_offers_count(OpenRequest.objects.filter(author=user).select_related('category', 'city'))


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


class OpenRequestOfferListView(APIView):
    """Offers of the caller's request with the public cards of their masters."""
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses=ClientOfferSerializer(many=True))
    def get(self, request, pk):
        open_request = get_object_or_404(OpenRequest, pk=pk, author=request.user)
        offers = list(feed.visible_offers().filter(request=open_request))
        cards = (
            ProProfile.objects.public().with_saves_count().select_related('city', 'region')
            .prefetch_related('services__category', 'photos').in_bulk([offer.master_id for offer in offers])
        )
        context = {'request': request, 'public_profiles': cards}
        return Response(ClientOfferSerializer(offers, many=True, context=context).data)


class ChooseOfferView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsEmailVerified]

    @extend_schema(request=ChooseSerializer, responses=ChosenSerializer)
    def post(self, request, pk, offer_pk):
        get_object_or_404(RequestOffer, pk=offer_pk, request_id=pk, request__author=request.user)
        data = _valid(ChooseSerializer, request.data)
        service_request = _run(feed.choose_offer, request.user, pk, offer_pk, data['contact_phone'])
        return Response({'service_request': service_request.pk})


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
        requests = feed.in_city(feed.visible_to(profile), profile, city_id)
        if category := self.request.query_params.get('category'):
            requests = requests.filter(category__slug=category)
        own = Prefetch(
            'offers', queryset=RequestOffer.objects.filter(master=profile).exclude(status=OfferStatus.WITHDRAWN),
            to_attr='own_offers',
        )
        return feed.with_offers_count(
            requests.select_related('category', 'city').prefetch_related(own)
        ).order_by('-created_at', '-pk')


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


class MyOfferListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = MyOfferSerializer

    def get_queryset(self):
        user = self.request.user
        return (
            RequestOffer.objects.filter(master__user=user)
            .exclude(feed.blocked_with(user.pk, 'request__author_id'))
            .select_related('request__category', 'request__city')
            .order_by('-created_at', '-pk')
        )


class OfferWithdrawView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=None, responses=MyOfferSerializer)
    def post(self, request, pk):
        get_object_or_404(RequestOffer, pk=pk, master__user=request.user)
        offer = _run(feed.withdraw_offer, pk)
        return Response(MyOfferSerializer(offer).data)
