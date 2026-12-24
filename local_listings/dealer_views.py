"""Dealer pages (9.21): the public page, its phone, the sitemap list and the dealer's own cabinet.

All routes live under /api/v1/local/, so a closed private catalogue answers 404 for them too.
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import generics, permissions, serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from core.uploads import ImageUploadError, max_bytes_from_setting, sanitize_image
from messaging.direct import seller_page_accepts
from metrics.models import MetricKey
from metrics.services import record_metric
from services.contact_log import record_dealer_contact_view
from services.serializers import reject_contacts
from users.authentication import session_ended
from users.new_account import lock_users
from users.permissions import IsEmailVerified, IsVerifiedDealer

from . import dealer_pages
from .dealer_limits import active_listing_limit, live_subscription
from .models import City, DealerPage, DealerPageStatus, DealerPlan, DealerSubscription, LocalListing
from .phone import verified_phone
from .serializers import CitySearchSerializer, LocalListingListSerializer
from .services import active_listings_count
from .signals import delete_files_after_commit
from .throttles import ContactDailyThrottle
from .views import base_queryset, seller_reputation, seller_reviews


class DealerReviewSerializer(serializers.Serializer):
    rating = serializers.IntegerField()
    text = serializers.CharField()
    created_at = serializers.DateTimeField()
    author_name = serializers.CharField()


class _ListingPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = LocalListingListSerializer(many=True)


class PublicDealerSerializer(serializers.ModelSerializer):
    """Everything a visitor gets. The phone is not here: only ``has_phone``."""
    city_name = serializers.CharField(source='city.name', read_only=True, default='')
    region_name = serializers.CharField(source='city.region.name', read_only=True, default='')
    logo = serializers.ImageField(read_only=True)
    seller_id = serializers.IntegerField(source='user_id', read_only=True)
    is_partner = serializers.BooleanField(source='user.is_partner', read_only=True)
    has_phone = serializers.SerializerMethodField()
    accepts_messages = serializers.SerializerMethodField()
    active_listings_count = serializers.IntegerField(read_only=True)
    deal_count = serializers.IntegerField(read_only=True)
    avg_rating = serializers.FloatField(read_only=True, allow_null=True)
    reviews = DealerReviewSerializer(many=True, read_only=True)
    listings = _ListingPageSerializer(read_only=True)

    class Meta:
        model = DealerPage
        fields = [
            'slug', 'name', 'description', 'city_name', 'region_name', 'address', 'working_hours', 'logo',
            'seller_id', 'is_partner', 'has_phone', 'accepts_messages', 'active_listings_count', 'deal_count', 'avg_rating',
            'reviews', 'listings',
        ]

    def get_has_phone(self, page) -> bool:
        return bool(verified_phone(page.user))

    def get_accepts_messages(self, page) -> bool:
        return seller_page_accepts(page.user)


class DealerAddressSerializer(serializers.ModelSerializer):
    """One line of the sitemap."""

    class Meta:
        model = DealerPage
        fields = ['slug', 'updated_at']


def _public_pages():
    return DealerPage.objects.public().select_related('city__region', 'user')


class DealerListView(generics.ListAPIView):
    """Addresses of the pages a search engine may index: published and with an active ad."""
    permission_classes = [permissions.AllowAny]
    serializer_class = DealerAddressSerializer

    def get_queryset(self):
        active = LocalListing.objects.filter(owner=OuterRef('user'), status=LocalListing.Status.ACTIVE)
        return DealerPage.objects.public().filter(Exists(active)).order_by('pk')


class DealerPublicView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(tags=['local'], summary='Публічна сторінка автосалону', responses=PublicDealerSerializer)
    def get(self, request, slug):
        page = get_object_or_404(_public_pages(), slug=slug)
        listings = base_queryset().filter(owner=page.user, status=LocalListing.Status.ACTIVE).order_by(
            '-created_at', '-pk')
        paginator = PageNumberPagination()
        rows = paginator.paginate_queryset(listings, request, view=self)
        context = {'request': request}
        for name, value in seller_reputation(page.user, seller_reviews(page.user)).items():
            setattr(page, name, value)
        page.active_listings_count = paginator.page.paginator.count
        page.listings = {
            'count': page.active_listings_count, 'next': paginator.get_next_link(),
            'previous': paginator.get_previous_link(), 'results': rows,
        }
        return Response(PublicDealerSerializer(page, context=context).data)


class _DealerPhoneSerializer(serializers.Serializer):
    phone = serializers.CharField(allow_null=True)


class DealerContactView(APIView):
    """The salon's phone: signed-in users only, within the limits of sellers' and masters' phones."""
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle, ContactDailyThrottle]
    throttle_scope = 'contact'

    @extend_schema(tags=['local'], responses=_DealerPhoneSerializer)
    def get(self, request, slug):
        page = get_object_or_404(_public_pages(), slug=slug)
        record_dealer_contact_view(page, request.user)
        phone = verified_phone(page.user)
        if phone:
            record_metric(MetricKey.PHONE_VIEW)
        return Response({'phone': phone or None})


class MyDealerPageSerializer(serializers.ModelSerializer):
    city = serializers.PrimaryKeyRelatedField(
        queryset=City.objects.filter(is_active=True), required=False, allow_null=True,
    )
    city_option = serializers.SerializerMethodField()
    logo = serializers.ImageField(read_only=True)
    missing = serializers.SerializerMethodField()
    public_slug = serializers.SerializerMethodField()
    has_phone = serializers.SerializerMethodField()

    class Meta:
        model = DealerPage
        fields = [
            'name', 'description', 'city', 'city_option', 'address', 'working_hours', 'logo', 'status',
            'moderation_comment', 'missing', 'public_slug', 'has_phone',
        ]
        read_only_fields = ['status', 'moderation_comment']

    @extend_schema_field(CitySearchSerializer(allow_null=True))
    def get_city_option(self, page):
        return CitySearchSerializer(page.city).data if page.city else None

    def get_missing(self, page) -> list[str]:
        return dealer_pages.missing_fields(page)

    def get_public_slug(self, page) -> str | None:
        return dealer_pages.public_slug(page.user)

    def get_has_phone(self, page) -> bool:
        return bool(verified_phone(page.user))

    def validate_name(self, value):
        return reject_contacts(value)

    def validate_description(self, value):
        return reject_contacts(value)

    def validate_address(self, value):
        return reject_contacts(value)

    def validate_working_hours(self, value):
        return reject_contacts(value)


def _refuse_blocked(page):
    if page.status == DealerPageStatus.BLOCKED:
        raise PermissionDenied('Сторінку заблоковано модератором.')
    return page


def _lock_dealer(user):
    """The account before the page, and read again: it may have been erased or lost the right while we waited."""
    lock_users(user.pk)
    owner = get_user_model().objects.get(pk=user.pk)
    if owner.deleted_at is not None or owner.is_banned or not owner.is_active:
        raise session_ended()
    if not owner.is_verified_dealer:
        raise PermissionDenied()


def _locked_page(user, *, create=False):
    """The caller's page on a locked row: a moderator may act on it while the request is running."""
    _lock_dealer(user)
    if create:
        DealerPage.objects.get_or_create(user=user)
    return _refuse_blocked(get_object_or_404(DealerPage.objects.select_for_update(), user=user))


def _answer(request, page, code=status.HTTP_200_OK):
    return Response(MyDealerPageSerializer(page, context={'request': request}).data, status=code)


class _CabinetView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsVerifiedDealer]


class MyDealerPageView(_CabinetView):
    """GET the own page (404 until the first save), PATCH saves it."""

    @extend_schema(tags=['local'], responses=MyDealerPageSerializer)
    def get(self, request):
        return _answer(request, get_object_or_404(DealerPage, user=request.user))

    @extend_schema(tags=['local'], request=MyDealerPageSerializer, responses=MyDealerPageSerializer)
    def patch(self, request):
        with transaction.atomic():
            page = _locked_page(request.user, create=True)
            serializer = MyDealerPageSerializer(page, data=request.data, partial=True, context={'request': request})
            serializer.is_valid(raise_exception=True)
            changed = any(getattr(page, name) != value for name, value in serializer.validated_data.items())
            serializer.save()
            if changed:
                dealer_pages.after_owner_edit(page)
        return _answer(request, page)


class MyDealerLogoView(_CabinetView):
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'uploads'

    @extend_schema(
        tags=['local'],
        request={'multipart/form-data': {'type': 'object', 'properties': {
            'image': {'type': 'string', 'format': 'binary'}}}},
        responses={201: MyDealerPageSerializer},
    )
    def post(self, request):
        upload = request.FILES.get('image')
        if upload is None:
            raise serializers.ValidationError({'detail': 'Файл не передано (поле image).'})
        try:
            logo = sanitize_image(
                upload, max_bytes=max_bytes_from_setting('LOCAL_LISTING_PHOTO_MAX_SIZE_MB'),
                max_side=int(settings.LOCAL_LISTING_THUMB_MAX_SIDE), as_jpeg=True)
        except ImageUploadError as error:
            raise serializers.ValidationError({'detail': str(error)})
        with transaction.atomic():
            page = _locked_page(request.user, create=True)
            delete_files_after_commit(page.logo)
            page.logo = logo
            page.save(update_fields=['logo', 'updated_at'])
            dealer_pages.after_owner_edit(page)
        return _answer(request, page, status.HTTP_201_CREATED)

    @extend_schema(tags=['local'], responses=MyDealerPageSerializer)
    def delete(self, request):
        with transaction.atomic():
            page = _locked_page(request.user)
            if page.logo:
                delete_files_after_commit(page.logo)
                page.logo = ''
                page.save(update_fields=['logo', 'updated_at'])
                dealer_pages.after_owner_edit(page)
        return _answer(request, page)


class _TransitionView(_CabinetView):
    transition = None

    @extend_schema(tags=['local'], request=None, responses=MyDealerPageSerializer)
    def post(self, request):
        with transaction.atomic():
            page = _locked_page(request.user)
            try:
                type(self).transition(page)
            except dealer_pages.TransitionError as error:
                raise serializers.ValidationError({'detail': error.messages[0]})
        return _answer(request, page)


class MyDealerSubmitView(_TransitionView):
    permission_classes = [permissions.IsAuthenticated, IsVerifiedDealer, IsEmailVerified]
    transition = staticmethod(dealer_pages.submit)


class MyDealerWithdrawView(_TransitionView):
    transition = staticmethod(dealer_pages.withdraw)


class DealerPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = DealerPlan
        fields = ['name', 'price_uah', 'duration_days', 'max_active_listings']


class _DealerPackageSerializer(serializers.Serializer):
    name = serializers.CharField()
    ends_at = serializers.DateTimeField()


class MyDealerLimitSerializer(serializers.Serializer):
    active = serializers.IntegerField()
    limit = serializers.IntegerField(allow_null=True)  # null - no limit
    is_partner = serializers.BooleanField()
    package = _DealerPackageSerializer(allow_null=True)
    plans = DealerPlanSerializer(many=True)


class MyDealerLimitView(_CabinetView):
    @extend_schema(tags=['local'], summary='Ліміт оголошень і пакет дилера', responses=MyDealerLimitSerializer)
    def get(self, request):
        user = request.user
        current, package = live_subscription(user), None
        if current:
            # periods granted ahead prolong the date the dealer is interested in
            ends_at = DealerSubscription.objects.filter(user=user).order_by('-ends_at')[0].ends_at
            package = {'name': current.plan_name, 'ends_at': ends_at}
        return Response(MyDealerLimitSerializer({
            'active': active_listings_count(user), 'limit': active_listing_limit(user) or None,
            'is_partner': user.is_partner, 'package': package,
            'plans': [] if user.is_partner else DealerPlan.objects.on_sale(),
        }).data)
