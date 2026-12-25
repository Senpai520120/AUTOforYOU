from django.conf import settings
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from core.throttles import PageDataMixin
from core.uploads import ImageUploadError, private_file_response
from local_listings.submission import prepare_photo
from users.authentication import CookieJWTAuthentication
from users.permissions import IsEmailVerified

from .direct import accepts_direct, ads_messaging_open, chosen_audience, find_recipient, page_key
from .exceptions import (
    ContactsInTextError,
    DirectContentError,
    MessagingBlocked,
    RecipientDeleted,
    RecipientUnavailable,
)
from .models import Conversation, Message, MessageImage, MessagingPreference
from .serializers import (
    BlockStateSerializer,
    ConversationDetailSerializer,
    ConversationListSerializer,
    DirectStateSerializer,
    DirectTargetSerializer,
    MessageSerializer,
    MessagingChoiceSerializer,
    MessagingSettingsSerializer,
    SendMessageSerializer,
    StartConversationSerializer,
    StartDirectSerializer,
)
from .services import (
    ListingUnavailable,
    block_refusal,
    ensure_can_send,
    get_or_create_conversation,
    incoming_q,
    mark_as_read,
    send_message_to_conversation,
    set_blocked,
    start_direct_conversation,
    unread_count_for_user,
)
from .services import handles_imports as _handles_imports
from .throttles import MessagePhotoDailyThrottle, MessagePhotoUploadThrottle, MessagePhotoViewThrottle

CONTACTS_WARNING = (
    'Повідомлення містить контактні дані. '
    'Для безпеки угоди рекомендуємо спілкуватися на платформі.'
)


def _contacts_error(exc):
    # 06-Q1: ошибка содержимого - 400 у поля text, а не 500/403.
    return Response({'text': [str(exc)]}, status=status.HTTP_400_BAD_REQUEST)


def _access_q(user):
    access = Q(participants=user)
    if not ads_messaging_open():
        return access & Q(direct_key__isnull=False)  # 9.71: only direct dialogs stay open
    if _handles_imports(user):
        access |= Q(imported_listing__isnull=False)
    return access


def _own_conversation(pk, user):
    # Own dialogs only: a foreign id is indistinguishable from a missing one (404).
    return get_object_or_404(
        Conversation.objects.filter(pk__in=Conversation.objects.filter(_access_q(user)).values('pk'))
        .select_related('local_listing', 'imported_listing__vehicle')
        .prefetch_related('participants__pro_profile'),
        pk=pk,
    )


class StartConversationView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerified]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'messages'

    def post(self, request):
        sr = StartConversationSerializer(data=request.data)
        sr.is_valid(raise_exception=True)
        try:
            conv, created, _ = get_or_create_conversation(
                initiator=request.user,
                listing_type=sr.validated_data['listing_type'],
                listing_id=sr.validated_data['listing_id'],
                first_text=sr.validated_data['text'],
            )
        except ContactsInTextError as e:
            return _contacts_error(e)
        except MessagingBlocked as e:
            return Response({'detail': str(e)}, status=status.HTTP_403_FORBIDDEN)
        except ListingUnavailable as e:
            return Response({'detail': str(e)}, status=status.HTTP_404_NOT_FOUND)
        except ValueError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {'conversation_id': conv.pk, 'created': created},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ConversationPagination(PageNumberPagination):
    page_size = settings.REST_FRAMEWORK['PAGE_SIZE']


class ConversationListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ConversationListSerializer(many=True))
    def get(self, request):
        """Фиксированное число запросов независимо от числа диалогов (06-Q6, E4)."""
        user = request.user
        visible = Conversation.objects.filter(_access_q(user)).values('pk')
        last_text = (
            Message.objects.filter(conversation=OuterRef('pk'))
            .order_by('-created_at', '-pk').values('text')[:1]
        )
        unread = (
            Message.objects.filter(incoming_q(user), conversation=OuterRef('pk'), read_at__isnull=True)
            .order_by().values('conversation')
            .annotate(c=Count('pk')).values('c')
        )
        qs = (
            Conversation.objects.filter(pk__in=visible)
            .select_related('local_listing', 'imported_listing__vehicle')
            .prefetch_related('participants__pro_profile')
            .annotate(
                last_text=Subquery(last_text),
                unread=Coalesce(Subquery(unread, output_field=IntegerField()), 0),
            )
            .order_by('-last_message_at', '-pk')
        )
        paginator = ConversationPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        data = ConversationListSerializer(page, many=True, context={'request': request}).data
        return paginator.get_paginated_response(data)


class ConversationDetailView(PageDataMixin, APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = 'messages_reply'

    def get_permissions(self):
        # Читать переписку можно и без подтверждения, писать - нет.
        if self.request.method == 'POST':
            return [IsAuthenticated(), IsEmailVerified()]
        return super().get_permissions()

    def get_throttles(self):
        # 06-S6: ответы в диалоге - свой лимит messages_reply поверх общих anon/user.
        throttles = super().get_throttles()
        if self.request.method == 'POST':
            throttles += [ScopedRateThrottle(), MessagePhotoUploadThrottle(), MessagePhotoDailyThrottle()]
        return throttles

    @extend_schema(
        parameters=[OpenApiParameter('before', OpenApiTypes.INT, description='id сообщения: порция более ранних')],
        responses=ConversationDetailSerializer,
    )
    def get(self, request, pk):
        conv = _own_conversation(pk, request.user)
        before = request.query_params.get('before')
        if before is not None and not (before.isascii() and before.isdigit() and len(before) <= 18):
            return Response({'before': ['Очікується число.']}, status=status.HTTP_400_BAD_REQUEST)
        size = int(settings.MESSAGES_PAGE_SIZE)
        msgs = conv.messages.select_related('sender__pro_profile').prefetch_related('images')
        if before is not None:
            msgs = msgs.filter(pk__lt=int(before))
        chunk = list(msgs.order_by('-pk')[:size + 1])
        has_earlier = len(chunk) > size
        chunk = chunk[:size][::-1]
        if before is None:
            mark_as_read(request.user, conv)
        data = ConversationDetailSerializer(
            conv, context={'request': request, 'messages': chunk, 'has_earlier': has_earlier},
        ).data
        return Response(data)

    def post(self, request, pk):
        conv = _own_conversation(pk, request.user)
        sr = SendMessageSerializer(data=request.data)
        sr.is_valid(raise_exception=True)
        try:
            # Slow image processing before the transaction of the service takes its locks.
            if sr.validated_data['images']:
                ensure_can_send(request.user, conv, sr.validated_data['text'], has_photos=True)
            photos = [prepare_photo(file) for file in sr.validated_data['images']]
            msg, detected = send_message_to_conversation(
                sender=request.user,
                conversation=conv,
                text=sr.validated_data['text'],
                photos=photos,
            )
        except ImageUploadError as e:
            return Response({'images': [str(e)]}, status=status.HTTP_400_BAD_REQUEST)
        except ContactsInTextError as e:
            return _contacts_error(e)
        except DirectContentError as e:
            return Response({e.field: [str(e)]}, status=status.HTTP_400_BAD_REQUEST)
        except RecipientDeleted as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except PermissionError as e:
            return Response({'detail': str(e)}, status=status.HTTP_403_FORBIDDEN)

        resp = MessageSerializer(msg, context={'request': request, 'conversation': conv}).data
        if detected:
            resp['warning'] = CONTACTS_WARNING
        return Response(resp, status=status.HTTP_201_CREATED)


@extend_schema(
    parameters=[OpenApiParameter('thumb', OpenApiTypes.BOOL, description='1 - мініатюра')],
    responses={(200, 'image/*'): OpenApiTypes.BINARY},
    auth=[{'jwtAuth': []}, {'cookieAuth': []}],
)
class MessagePhotoView(APIView):
    """9.14: the file of a message photo, for those who can read the dialog. Anyone else gets 404."""

    permission_classes = [IsAuthenticated]
    # JWT first, so a guest gets 401; the Django session is for the thumbnails in the admin.
    authentication_classes = [CookieJWTAuthentication, SessionAuthentication]
    throttle_classes = [MessagePhotoViewThrottle]

    def get(self, request, pk):
        user = request.user
        images = MessageImage.objects.all()
        if user.is_staff and user.has_perm('messaging.view_message') and ads_messaging_open():
            # 9.71: a moderator sees direct dialogs only through a complaint.
            images = images.filter(
                Q(message__conversation__direct_key__isnull=True)
                | Q(message__conversation__in=Conversation.objects.filter(participants=user)))
        else:
            images = images.filter(
                message__conversation__in=Conversation.objects.filter(_access_q(user)).values('pk'))
        image = get_object_or_404(images, pk=pk)
        file = image.thumbnail if request.query_params.get('thumb') == '1' else image.image
        if not file:
            raise Http404
        return private_file_response(file)


class ConversationBlockView(APIView):
    """9.14: block (POST) or unblock (DELETE) the other participant of one's own dialog."""
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'blocks'

    @extend_schema(request=None, responses=BlockStateSerializer)
    def post(self, request, pk):
        return self._set(request, pk, True)

    @extend_schema(responses=BlockStateSerializer)
    def delete(self, request, pk):
        return self._set(request, pk, False)

    def _set(self, request, pk, blocked):
        try:
            set_blocked(request.user, _own_conversation(pk, request.user), blocked)
        except ValueError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'can_block': True, 'blocked_by_me': blocked})


def _page_of(data):
    return {'master_id': data.get('master'), 'seller_id': data.get('seller')}


def _direct_target(data):
    """(recipient, role) of the public page named in the request; 404 for everything else."""
    found = find_recipient(**_page_of(data))
    if found is None:
        raise RecipientUnavailable()
    return found


class DirectConversationView(APIView):
    """9.71: «Написати» on a public page. GET finds the dialog with its owner, POST writes to them."""

    permission_classes = [IsAuthenticated]
    throttle_scope = 'messages'

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), IsEmailVerified()]
        return super().get_permissions()

    def get_throttles(self):
        throttles = super().get_throttles()
        if self.request.method == 'POST':
            throttles += [ScopedRateThrottle()]
        return throttles

    def handle_exception(self, exc):
        if isinstance(exc, RecipientUnavailable):
            return Response({'detail': str(exc)}, status=status.HTTP_404_NOT_FOUND)
        return super().handle_exception(exc)

    @extend_schema(parameters=[DirectTargetSerializer], responses=DirectStateSerializer)
    def get(self, request):
        sr = DirectTargetSerializer(data=request.query_params)
        sr.is_valid(raise_exception=True)
        recipient, role = _direct_target(sr.validated_data)
        if recipient.pk == request.user.pk:
            return _self_refusal()
        conversation_id = Conversation.objects.filter(
            direct_key=page_key(request.user.pk, recipient, role),
        ).values_list('pk', flat=True).first()
        if conversation_id is None and (
            block_refusal(request.user.pk, recipient.pk) or not accepts_direct(recipient, role)
        ):
            raise RecipientUnavailable()
        return Response({'conversation_id': conversation_id})

    @extend_schema(request=StartDirectSerializer, responses=DirectStateSerializer)
    def post(self, request):
        sr = StartDirectSerializer(data=request.data)
        sr.is_valid(raise_exception=True)
        recipient, _ = _direct_target(sr.validated_data)
        if recipient.pk == request.user.pk:
            return _self_refusal()
        try:
            conv, created = start_direct_conversation(
                request.user, sr.validated_data['text'], **_page_of(sr.validated_data))
        except ContactsInTextError as e:
            return _contacts_error(e)
        except DirectContentError as e:
            return Response({e.field: [str(e)]}, status=status.HTTP_400_BAD_REQUEST)
        except RecipientDeleted as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except PermissionError as e:
            return Response({'detail': str(e)}, status=status.HTTP_403_FORBIDDEN)
        return Response(
            {'conversation_id': conv.pk, 'created': created},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


def _self_refusal():
    return Response({'detail': 'Не можна писати самому собі.'}, status=status.HTTP_400_BAD_REQUEST)


class MessagingSettingsView(APIView):
    """9.71: «Хто може мені писати»."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=MessagingChoiceSerializer)
    def get(self, request):
        # null: nothing chosen, so each page follows its default (direct.accepts_direct).
        return Response({'direct_messages': chosen_audience(request.user)})

    @extend_schema(request=MessagingSettingsSerializer, responses=MessagingSettingsSerializer)
    def put(self, request):
        sr = MessagingSettingsSerializer(data=request.data)
        sr.is_valid(raise_exception=True)
        MessagingPreference.objects.update_or_create(user=request.user, defaults=sr.validated_data)
        return Response(sr.validated_data)


class UnreadCountView(PageDataMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({'unread_count': unread_count_for_user(request.user)})
