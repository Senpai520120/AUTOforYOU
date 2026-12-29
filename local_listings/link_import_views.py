"""9.46: the form of a new ad filled from the dealer's own post or page (``link_import.py``). Saves nothing."""
from django.http import Http404, HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from core.modules import module_enabled
from telegram_bot.ad_text import TEXT_MAX
from users.permissions import IsVerifiedDealer

from . import link_import
from .submission import SUBMIT_PERMISSIONS

NOTHING_GIVEN = 'Вставте посилання або текст оголошення.'
OWN_NEEDED = 'Переносити можна лише свої оголошення.'


class LinkImportInputSerializer(serializers.Serializer):
    url = serializers.CharField(max_length=1000, required=False, allow_blank=True, default='')
    text = serializers.CharField(max_length=TEXT_MAX, required=False, allow_blank=True, default='')
    is_own = serializers.BooleanField(default=False)

    def validate(self, attrs):
        if not attrs['is_own']:
            raise serializers.ValidationError({'is_own': [OWN_NEEDED]})
        if not attrs['url'] and not attrs['text']:
            raise serializers.ValidationError({'url': [NOTHING_GIVEN]})
        return attrs


class LinkImportResultSerializer(serializers.Serializer):
    answers = serializers.DictField(help_text='Відповіді для форми подачі, назви полів ті самі')
    missing = serializers.ListField(child=serializers.CharField(), help_text='Назви обовʼязкових полів, яких не знайшли')
    contacts_removed = serializers.BooleanField()
    photos = serializers.ListField(child=serializers.CharField(), help_text='Токени для завантаження фото')


class LinkImportPhotoSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=link_import.PHOTO_TOKEN_MAX)


class _LinkImportView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsVerifiedDealer, *SUBMIT_PERMISSIONS]
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not module_enabled('link_import'):
            raise Http404


class LinkImportView(_LinkImportView):
    throttle_scope = 'link_import'

    @extend_schema(tags=['local'], summary='Прочитати своє оголошення за посиланням або з тексту (нічого не зберігає)',
                   request=LinkImportInputSerializer, responses=LinkImportResultSerializer)
    def post(self, request):
        serializer = LinkImportInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        given = serializer.validated_data
        return Response(link_import.read_ad(request.user, url=given['url'], text=given['text']))


class LinkImportPhotoView(_LinkImportView):
    throttle_scope = 'link_import_photo'

    @extend_schema(tags=['local'], summary='A photo from the ad that was read (JPEG)', request=LinkImportPhotoSerializer,
                   responses={(200, 'image/jpeg'): OpenApiTypes.BINARY})
    def post(self, request):
        serializer = LinkImportPhotoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        picture = link_import.photo(request.user, serializer.validated_data['token'])
        return HttpResponse(picture, content_type='image/jpeg', headers={'Cache-Control': 'private, no-store'})
