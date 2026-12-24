from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, permissions, serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from core.uploads import ImageUploadError, make_thumbnail, sanitize_image
from integrations.captcha import require_captcha
from local_listings.submission import prepare_photo
from local_listings.throttles import ContactDailyThrottle
from reports.models import Report
from users.permissions import IsEmailVerified

from . import notify, workflow
from .contact_log import record_contact_view
from .filters import filter_pros
from .models import (
    MAX_PHOTOS,
    MAX_WORK_CARDS,
    ProPhoto,
    ProProfile,
    ProReview,
    ProStatus,
    RequestStatus,
    SavedMaster,
    ServiceCategory,
    ServiceRequest,
    WorkCard,
)
from .serializers import (
    CategorySerializer,
    ClientOutcomeSerializer,
    ClientRequestSerializer,
    IncomingRequestSerializer,
    MasterStatusSerializer,
    MyProfileSerializer,
    PhotoSerializer,
    PublicProDetailSerializer,
    PublicProSerializer,
    RequestCreateSerializer,
    ReviewReplySerializer,
    ReviewReportSerializer,
    ReviewSerializer,
    SavedMasterSerializer,
    SaveStateSerializer,
    SaveStatusSerializer,
    WorkCardPatchSerializer,
    WorkCardSerializer,
)

_CARD_RELATED = ('services__category', 'photos')
# One page of the catalogue is far below this; the limit only keeps the query bounded.
_STATUS_IDS_LIMIT = 100


def _public_cards():
    """Published masters with everything a catalogue card shows."""
    return (
        ProProfile.objects.public().with_saves_count()
        .select_related('city', 'region', 'user__messaging_preference').prefetch_related(*_CARD_RELATED)
    )


def _raise_validation(error):
    raise serializers.ValidationError({'detail': error.messages[0]})


def _own_profile(user):
    """The caller's profile; a blocked master can read nothing back into the catalogue."""
    profile = get_object_or_404(ProProfile, user=user)
    if profile.status == ProStatus.BLOCKED:
        raise PermissionDenied('Профіль заблоковано модератором.')
    return profile


def _locked_own_profile(user):
    """The same check on a locked row: a moderator may block the profile while the request is running."""
    get_object_or_404(ProProfile.objects.select_for_update(), user=user)
    return _own_profile(user)


class CategoryListView(generics.ListAPIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = CategorySerializer
    pagination_class = None

    def get_queryset(self):
        public = ProProfile.objects.public().values('pk')
        return ServiceCategory.objects.filter(is_active=True).annotate(
            pros_count=Count('offers', filter=Q(offers__profile__in=public)),
        ).order_by('order', 'name')


class _CitySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    region = serializers.IntegerField()
    region_name = serializers.CharField()
    categories = serializers.ListField(child=serializers.CharField())


class CatalogCityListView(APIView):
    """Cities that have published masters, with their specialities: filters and sitemap."""
    permission_classes = [permissions.AllowAny]

    @extend_schema(responses=_CitySerializer(many=True))
    def get(self, request):
        rows = (
            ProProfile.objects.public().filter(city__isnull=False, services__category__is_active=True)
            .values_list('city_id', 'city__name', 'region_id', 'region__name', 'services__category__slug')
            .order_by('city__name', 'city_id').distinct()
        )
        cities = {}
        for city_id, name, region_id, region_name, slug in rows:
            city = cities.setdefault(city_id, {
                'id': city_id, 'name': name, 'region': region_id, 'region_name': region_name, 'categories': [],
            })
            city['categories'].append(slug)
        return Response(list(cities.values()))


@extend_schema(parameters=[
    OpenApiParameter(name, str) for name in
    ('category', 'region', 'city', 'verified', 'on_site', 'min_rating', 'max_price', 'sort')
])
class ProListView(generics.ListAPIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = PublicProSerializer

    def get_queryset(self):
        return filter_pros(_public_cards(), self.request.query_params)


class ProDetailView(generics.RetrieveAPIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = PublicProDetailSerializer

    def get_queryset(self):
        return _public_cards().prefetch_related('works')


class _ContactSerializer(serializers.Serializer):
    phone = serializers.CharField(allow_null=True)


class ProContactView(APIView):
    """The master's phone: signed-in users only, limited and logged like sellers' phones."""
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle, ContactDailyThrottle]
    throttle_scope = 'contact'

    @extend_schema(responses=_ContactSerializer)
    def get(self, request, pk):
        profile = get_object_or_404(ProProfile.objects.public().select_related('user'), pk=pk)
        record_contact_view(profile, request.user)
        return Response({'phone': workflow.contact_phone(profile) or None})


def _save_state(profile_id, saved):
    public = ProProfile.objects.public().with_saves_count().filter(pk=profile_id).first()
    return {'saved': saved, 'saves_count': public.saves_count if public else 0}


class ProSaveView(APIView):
    """Keep a master in «Мої майстри» or drop him; both may be repeated."""
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=None, responses={200: SaveStateSerializer, 201: SaveStateSerializer})
    def post(self, request, pk):
        profile = get_object_or_404(ProProfile.objects.public(), pk=pk)
        if profile.user_id == request.user.pk:
            raise serializers.ValidationError({'detail': 'Не можна зберегти власний профіль.'})
        # get_or_create + the unique constraint: two simultaneous requests leave one row.
        _, created = SavedMaster.objects.get_or_create(user=request.user, profile=profile)
        return Response(_save_state(pk, True), status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @extend_schema(responses=SaveStateSerializer)
    def delete(self, request, pk):
        SavedMaster.objects.filter(user=request.user, profile_id=pk).delete()
        return Response(_save_state(pk, False))


class SavedMasterListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = SavedMasterSerializer

    def get_queryset(self):
        return SavedMaster.objects.filter(user=self.request.user)

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        # One query for the whole page; masters who are no longer public are simply absent from it.
        public = _public_cards().in_bulk([row.profile_id for row in page])
        context = {**self.get_serializer_context(), 'public_profiles': public}
        return self.get_paginated_response(SavedMasterSerializer(page, many=True, context=context).data)


class SavedMasterDetailView(APIView):
    """Removal by the id of the record: an unavailable master has no other id in the list."""
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        get_object_or_404(SavedMaster, pk=pk, user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SaveStatusView(APIView):
    """The caller's own state of the masters on a page: public answers are cached and carry none of it."""
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(parameters=[OpenApiParameter('ids', str)], responses=SaveStatusSerializer(many=True))
    def get(self, request):
        ids = [
            int(value) for value in request.query_params.get('ids', '').split(',')[:_STATUS_IDS_LIMIT]
            if value.isascii() and value.isdigit() and len(value) < 19
        ]
        profiles = ProProfile.objects.public().with_saves_count().filter(pk__in=ids).annotate(
            saved=Exists(SavedMaster.objects.filter(user=request.user, profile=OuterRef('pk'))),
        )
        return Response([
            {'id': p.pk, 'saved': p.saved, 'own': p.user_id == request.user.pk, 'saves_count': p.saves_count}
            for p in profiles
        ])


class MyProfileView(APIView):
    """GET the own profile (404 until the first save), PATCH saves a draft step."""
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses=MyProfileSerializer)
    def get(self, request):
        profile = get_object_or_404(ProProfile, user=request.user)
        return Response(MyProfileSerializer(profile, context={'request': request}).data)

    @extend_schema(request=MyProfileSerializer, responses=MyProfileSerializer)
    def patch(self, request):
        with transaction.atomic():
            ProProfile.objects.get_or_create(user=request.user)
            profile = ProProfile.objects.select_for_update().get(user=request.user)
            if profile.status == ProStatus.BLOCKED:
                raise PermissionDenied('Профіль заблоковано модератором.')
            serializer = MyProfileSerializer(profile, data=request.data, partial=True,
                                             context={'request': request})
            serializer.is_valid(raise_exception=True)
            serializer.save()
        return Response(serializer.data)


class MyProfileSubmitView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsEmailVerified]

    @extend_schema(request=None, responses=MyProfileSerializer)
    def post(self, request):
        with transaction.atomic():
            profile = ProProfile.objects.select_for_update().get(pk=_own_profile(request.user).pk)
            try:
                workflow.submit_profile(profile)
            except workflow.TransitionError as error:
                _raise_validation(error)
        return Response(MyProfileSerializer(profile, context={'request': request}).data)


class MyPhotoListView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'uploads'

    @extend_schema(
        request={'multipart/form-data': {'type': 'object', 'properties': {
            'image': {'type': 'string', 'format': 'binary'}, 'caption': {'type': 'string'}}}},
        responses={201: PhotoSerializer},
    )
    def post(self, request):
        profile = _own_profile(request.user)
        caption = PhotoSerializer(data={'caption': request.data.get('caption', '')})
        caption.is_valid(raise_exception=True)
        upload = request.FILES.get('image')
        if upload is None:
            raise serializers.ValidationError({'detail': 'Файл не передано (поле image).'})
        try:
            image = sanitize_image(upload, max_side=settings.LOCAL_LISTING_PHOTO_MAX_SIDE)
            thumbnail = make_thumbnail(image, max_side=settings.LOCAL_LISTING_THUMB_MAX_SIDE)
        except ImageUploadError as error:
            raise serializers.ValidationError({'detail': str(error)})
        with transaction.atomic():
            profile = _locked_own_profile(request.user)
            if profile.photos.count() >= MAX_PHOTOS:
                raise serializers.ValidationError({'detail': f'Не більше {MAX_PHOTOS} фото.'})
            photo = ProPhoto.objects.create(
                profile=profile, image=image, thumbnail=thumbnail,
                caption=caption.validated_data.get('caption', ''),
            )
            workflow.after_owner_edit(profile, {'photos'})
        return Response(PhotoSerializer(photo, context={'request': request}).data, status=status.HTTP_201_CREATED)


class MyPhotoDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def _photo(self, request, pk):
        _own_profile(request.user)
        return get_object_or_404(ProPhoto.objects.select_related('profile'), pk=pk, profile__user=request.user)

    @extend_schema(request=PhotoSerializer, responses=PhotoSerializer)
    def patch(self, request, pk):
        with transaction.atomic():
            profile = _locked_own_profile(request.user)
            photo = get_object_or_404(profile.photos, pk=pk)
            serializer = PhotoSerializer(photo, data=request.data, partial=True, context={'request': request})
            serializer.is_valid(raise_exception=True)
            changed = serializer.validated_data.get('caption', photo.caption) != photo.caption
            serializer.save()
            if changed:
                workflow.after_owner_edit(profile, {'photos'})
        return Response(serializer.data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        self._photo(request, pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _prepared_picture(upload, field: str):
    if upload is None:
        raise serializers.ValidationError({'detail': f'Файл не передано (поле {field}).'})
    try:
        return prepare_photo(upload)
    except ImageUploadError as error:
        raise serializers.ValidationError({'detail': str(error)})


class MyWorkListView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'uploads'

    @extend_schema(
        request={'multipart/form-data': {'type': 'object', 'properties': {
            'before': {'type': 'string', 'format': 'binary'}, 'after': {'type': 'string', 'format': 'binary'},
            'text': {'type': 'string'}, 'price_uah': {'type': 'string'}}}},
        responses={201: WorkCardSerializer},
    )
    def post(self, request):
        _own_profile(request.user)
        fields = {'text': request.data.get('text', '')}
        if request.data.get('price_uah'):
            fields['price_uah'] = request.data['price_uah']
        card = WorkCardSerializer(data=fields)
        card.is_valid(raise_exception=True)
        before, before_thumbnail = _prepared_picture(request.FILES.get('before'), 'before')
        after, after_thumbnail = _prepared_picture(request.FILES.get('after'), 'after')
        with transaction.atomic():
            profile = _locked_own_profile(request.user)
            positions = list(profile.works.values_list('position', flat=True))
            if len(positions) >= MAX_WORK_CARDS:
                raise serializers.ValidationError({'detail': f'Не більше {MAX_WORK_CARDS} робіт.'})
            work = card.save(
                profile=profile, before=before, before_thumbnail=before_thumbnail, after=after,
                after_thumbnail=after_thumbnail, position=max(positions, default=-1) + 1,
            )
            workflow.after_owner_edit(profile, {'works'})
        return Response(WorkCardSerializer(work, context={'request': request}).data, status=status.HTTP_201_CREATED)


def _move(profile, card, position: int):
    cards = [other for other in profile.works.all() if other.pk != card.pk]
    cards.insert(position, card)
    for index, other in enumerate(cards):
        other.position = index
    profile.works.bulk_update(cards, ['position'])


class MyWorkDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=WorkCardPatchSerializer, responses=WorkCardSerializer)
    def patch(self, request, pk):
        with transaction.atomic():
            profile = _locked_own_profile(request.user)
            card = get_object_or_404(profile.works, pk=pk)
            serializer = WorkCardPatchSerializer(card, data=request.data, partial=True, context={'request': request})
            serializer.is_valid(raise_exception=True)
            data = dict(serializer.validated_data)
            position = data.pop('position', None)
            changed = any(getattr(card, name) != value for name, value in data.items())
            for name, value in data.items():
                setattr(card, name, value)
            card.save(update_fields=list(data))
            if position is not None:
                _move(profile, card, position)
            # A new order shows nothing a moderator has not seen; new words and a new price do.
            if changed:
                workflow.after_owner_edit(profile, {'works'})
        return Response(WorkCardSerializer(card, context={'request': request}).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        _own_profile(request.user)
        get_object_or_404(WorkCard, pk=pk, profile__user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class RequestListCreateView(generics.ListCreateAPIView):
    """The caller's own requests to masters."""
    throttle_scope = 'service_request'

    def get_permissions(self):
        if self.request.method == 'POST':
            return [permissions.IsAuthenticated(), IsEmailVerified()]
        return [permissions.IsAuthenticated()]

    def get_throttles(self):
        if self.request.method == 'POST':
            return [UserRateThrottle(), ScopedRateThrottle()]
        return [UserRateThrottle()]

    def get_serializer_class(self):
        return RequestCreateSerializer if self.request.method == 'POST' else ClientRequestSerializer

    def get_queryset(self):
        return ServiceRequest.objects.filter(author=self.request.user).select_related(
            'author', 'master', 'category', 'review')

    def create(self, request, *args, **kwargs):
        require_captcha(request, request.data, point='service_request')
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        notify.request_created(serializer.save())


class IncomingRequestListView(generics.ListAPIView):
    """Requests addressed to the caller's profile."""
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = IncomingRequestSerializer

    def get_queryset(self):
        return ServiceRequest.objects.filter(master__user=self.request.user).select_related(
            'author', 'master', 'category', 'review')


def _request_of_either_side(user, pk):
    """404 for strangers, so ids of other people's requests tell nothing."""
    return get_object_or_404(
        ServiceRequest.objects.filter(Q(author=user) | Q(master__user=user)).select_related('master'), pk=pk,
    )


class RequestStatusView(APIView):
    """Accept, decline or finish: the master of the request only."""
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=MasterStatusSerializer, responses=IncomingRequestSerializer)
    def post(self, request, pk):
        service_request = _request_of_either_side(request.user, pk)
        if service_request.master.user_id != request.user.pk:
            raise PermissionDenied('Статус змінює лише майстер.')
        _own_profile(request.user)
        serializer = MasterStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            service_request = workflow.change_request_status(
                pk, serializer.validated_data['status'], workflow.MASTER_TRANSITIONS,
            )
        except workflow.TransitionError as error:
            _raise_validation(error)
        notify.status_changed_by_master(service_request)
        return Response(IncomingRequestSerializer(service_request).data)


class RequestCancelView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    @extend_schema(request=None, responses=ClientRequestSerializer)
    def post(self, request, pk):
        service_request = _request_of_either_side(request.user, pk)
        if service_request.author_id != request.user.pk:
            raise PermissionDenied('Скасувати заявку може лише її автор.')
        try:
            service_request = workflow.change_request_status(
                pk, RequestStatus.CANCELLED, workflow.CLIENT_TRANSITIONS,
            )
        except workflow.TransitionError as error:
            _raise_validation(error)
        notify.cancelled_by_client(service_request)
        return Response(ClientRequestSerializer(service_request).data)


class RequestOutcomeView(APIView):
    """The client says how the job ended: the only thing the public counter of jobs trusts."""
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=ClientOutcomeSerializer, responses=ClientRequestSerializer)
    def post(self, request, pk):
        service_request = get_object_or_404(ServiceRequest, pk=pk, author=request.user)
        serializer = ClientOutcomeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            service_request = workflow.set_client_outcome(
                service_request.pk, serializer.validated_data['outcome'])
        except workflow.TransitionError as error:
            _raise_validation(error)
        notify.outcome_reported(service_request)
        return Response(ClientRequestSerializer(service_request).data)


class ProReviewListView(generics.ListAPIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = ReviewSerializer

    def get_queryset(self):
        profile = get_object_or_404(ProProfile.objects.public(), pk=self.kwargs['pk'])
        return ProReview.objects.filter(request__master=profile, is_published=True).select_related(
            'request__author', 'request__category')


class RequestReviewView(APIView):
    """A review needs a finished request of the caller, one per request."""
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=ReviewSerializer, responses={201: ReviewSerializer})
    def post(self, request, pk):
        service_request = _request_of_either_side(request.user, pk)
        if service_request.author_id != request.user.pk:
            raise PermissionDenied('Відгук залишає лише автор заявки.')
        if service_request.status != RequestStatus.DONE:
            raise serializers.ValidationError({'detail': 'Відгук можна залишити після виконаної заявки.'})
        serializer = ReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        duplicate = serializers.ValidationError({'detail': 'Відгук на цю заявку вже залишено.'})
        if ProReview.objects.filter(request=service_request).exists():
            raise duplicate
        try:
            with transaction.atomic():
                review = serializer.save(request=service_request)
        except IntegrityError:
            # Two parallel submits: the one-to-one constraint decides.
            raise duplicate
        notify.review_created(review)
        return Response(ReviewSerializer(review).data, status=status.HTTP_201_CREATED)


class ReviewReplyView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=ReviewReplySerializer, responses=ReviewSerializer)
    def post(self, request, pk):
        review = get_object_or_404(
            ProReview.objects.filter(Q(request__author=request.user) | Q(request__master__user=request.user))
            .select_related('request__author', 'request__category', 'request__master'), pk=pk,
        )
        if review.request.master.user_id != request.user.pk:
            raise PermissionDenied('Відповісти на відгук може лише майстер.')
        _own_profile(request.user)
        serializer = ReviewReplySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review.reply = serializer.validated_data['reply']
        review.replied_at = timezone.now()
        review.save(update_fields=['reply', 'replied_at'])
        return Response(ReviewSerializer(review).data)


class ReviewReportView(APIView):
    """Complaint about a published review; moderators handle it in the common report queue."""
    permission_classes = [permissions.IsAuthenticated, IsEmailVerified]
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'reports'

    @extend_schema(request=ReviewReportSerializer, responses={201: None})
    def post(self, request, pk):
        review = get_object_or_404(
            ProReview.objects.filter(is_published=True, request__master__in=ProProfile.objects.public())
            .select_related('request'), pk=pk,
        )
        if review.request.author_id == request.user.pk:
            raise serializers.ValidationError({'detail': 'Не можна поскаржитися на власний відгук.'})
        serializer = ReviewReportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        duplicate = serializers.ValidationError({'detail': 'Ви вже поскаржилися на цей відгук.'})
        if Report.objects.filter(reporter=request.user, pro_review=review, status=Report.Status.NEW).exists():
            raise duplicate
        try:
            with transaction.atomic():
                report = Report.objects.create(
                    reporter=request.user, pro_review=review, **serializer.validated_data)
        except IntegrityError:
            raise duplicate
        notify.review_reported(report)
        return Response(status=status.HTTP_201_CREATED)
