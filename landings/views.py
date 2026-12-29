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
    # Public GET without personal data and without DB writes. Throttle is off: SSR Next calls from one IP (as
    # content/).
    # The calculation cache carries the load (landings.services, TTL CACHE_TTL); there is no request limit
    # on these addresses in Django or nginx (limit_req is only on auth and admin/login).
    throttle_classes = []


@extend_schema(
    tags=['landings'], operation_id='landings_list', summary='Published model pages',
    description='Only pages where the calculation works with active rates. Fields: slug, make, model, '
                'total_usd, total_uah, is_estimate, is_demo, rates_valid_from, is_home_example, updated_at; '
                '`intro` - the hub intro text from the admin. Writes nothing to the DB.',
    responses={200: inline_serializer('LandingListResponse', {
        'intro': serializers.CharField(), 'results': serializers.ListField()})},
)
class LandingListView(_PublicView):
    def get(self, request):
        return Response({'intro': hub_intro(),
                         'results': LandingListSerializer(published_with_calculation(), many=True).data})


@extend_schema(
    tags=['landings'], operation_id='landings_detail', summary='Model page «Пригон з США» with calculation',
    description='Calculation is a pure function of the DB rates, `is_estimate: true`, amounts as Decimal strings. '
                '404 if the page is not published or the calculation fails. Does not create a Calculation.',
    responses={200: LandingDetailSerializer, 404: OpenApiResponse(description='No page or calculation')},
)
class LandingDetailView(_PublicView):
    def get(self, request, slug):
        pair = get_published_page(slug)
        if pair is None:
            raise NotFound()
        return Response(LandingDetailSerializer(pair).data)


@extend_schema(
    tags=['landings'], operation_id='landings_selections_list', summary='Model collections (budget, electric)',
    description='Only published collections where enough models currently have a calculation.',
    responses={200: inline_serializer('LandingSelectionListResponse', {'results': serializers.ListField()})},
)
class SelectionListView(_PublicView):
    def get(self, request):
        return Response({'results': SelectionListSerializer(available_selections(), many=True).data})


@extend_schema(
    tags=['landings'], operation_id='landings_selections_detail', summary='Collection with models',
    responses={200: SelectionDetailSerializer, 404: OpenApiResponse(description='No collection or too few models')},
)
class SelectionDetailView(_PublicView):
    def get(self, request, slug):
        pair = next((p for p in available_selections() if p[0].slug == slug), None)
        if pair is None:
            raise NotFound()
        return Response(SelectionDetailSerializer(pair).data)


@extend_schema(
    tags=['landings'], operation_id='landings_ad_detail', summary='Ad landing page /l/<slug>',
    description='Only published; a draft or unknown slug — 404. `price` is present only when linked '
                'to a published model page whose calculation works (`is_estimate: true`).',
    responses={200: AdLandingSerializer, 404: OpenApiResponse(description='No page')},
)
class AdLandingDetailView(_PublicView):
    def get(self, request, slug):
        pair = get_ad_page(slug)
        if pair is None:
            raise NotFound()
        return Response(AdLandingSerializer(pair).data)
