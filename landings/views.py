from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import (
    AdLandingSerializer,
    LandingDetailSerializer,
    LandingListSerializer,
    SelectionDetailSerializer,
    SelectionListSerializer,
)
from .services import (
    available_selections,
    get_ad_page,
    get_published_page,
    hub_intro,
    published_with_calculation,
)


class _PublicView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    # Публичный GET без ПДн и без записи в БД. Throttle выключен: SSR Next ходит с одного IP (как content/).
    # Нагрузку держит кэш расчётов (landings.services, TTL CACHE_TTL); лимита запросов на этих адресах
    # нет ни в Django, ни в nginx (limit_req стоит только на auth и admin/login).
    throttle_classes = []


@extend_schema(
    tags=['landings'], operation_id='landings_list', summary='Опубликованные страницы моделей',
    description='Только страницы, у которых расчёт получается при активных ставках. Поля: slug, make, model, '
                'total_usd, total_uah, is_estimate, is_demo, rates_valid_from, is_home_example, updated_at; '
                '`intro` - вступный текст хаба из админки. Ничего не пишет в БД.',
    responses={200: inline_serializer('LandingListResponse', {
        'intro': serializers.CharField(), 'results': serializers.ListField()})},
)
class LandingListView(_PublicView):
    def get(self, request):
        return Response({'intro': hub_intro(),
                         'results': LandingListSerializer(published_with_calculation(), many=True).data})


@extend_schema(
    tags=['landings'], operation_id='landings_detail', summary='Страница модели «Пригон з США» с расчётом',
    description='Расчёт - чистая функция по ставкам из БД, `is_estimate: true`, суммы - Decimal-строки. '
                '404, если страница не опубликована или расчёт не получается. Не создаёт Calculation.',
    responses={200: LandingDetailSerializer, 404: OpenApiResponse(description='Нет страницы или расчёта')},
)
class LandingDetailView(_PublicView):
    def get(self, request, slug):
        pair = get_published_page(slug)
        if pair is None:
            raise NotFound()
        return Response(LandingDetailSerializer(pair).data)


@extend_schema(
    tags=['landings'], operation_id='landings_selections_list', summary='Подборки моделей (бюджет, электро)',
    description='Только опубликованные подборки, где сейчас достаточно моделей с расчётом.',
    responses={200: inline_serializer('LandingSelectionListResponse', {'results': serializers.ListField()})},
)
class SelectionListView(_PublicView):
    def get(self, request):
        return Response({'results': SelectionListSerializer(available_selections(), many=True).data})


@extend_schema(
    tags=['landings'], operation_id='landings_selections_detail', summary='Подборка с моделями',
    responses={200: SelectionDetailSerializer, 404: OpenApiResponse(description='Нет подборки или мало моделей')},
)
class SelectionDetailView(_PublicView):
    def get(self, request, slug):
        pair = next((p for p in available_selections() if p[0].slug == slug), None)
        if pair is None:
            raise NotFound()
        return Response(SelectionDetailSerializer(pair).data)


@extend_schema(
    tags=['landings'], operation_id='landings_ad_detail', summary='Рекламная страница /l/<slug>',
    description='Только опубликованные, черновик и неизвестный slug - 404. `price` есть только при связи '
                'с опубликованной страницей модели, у которой получается расчёт (`is_estimate: true`).',
    responses={200: AdLandingSerializer, 404: OpenApiResponse(description='Нет страницы')},
)
class AdLandingDetailView(_PublicView):
    def get(self, request, slug):
        pair = get_ad_page(slug)
        if pair is None:
            raise NotFound()
        return Response(AdLandingSerializer(pair).data)
