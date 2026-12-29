from django.db import IntegrityError
from django.db.models import Prefetch
from django.http import Http404
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.c2c import c2c_public_posting_enabled
from core.modules import module_enabled
from core.throttles import PageDataMixin
from listings.models import Listing
from local_listings.models import LocalListing
from local_listings.services import public_prices
from local_listings.stats import is_countable_favorite, record_listing_event
from metrics.models import MetricKey
from metrics.services import record_metric

from .models import Favorite
from .serializers import FavoriteSerializer, FavoriteTargetSerializer, is_imported_visible, is_local_visible


def _require_lots_for(listing_type):
    """Favourites for lots when LOTS_ENABLED=false - 404 (task 2.8); for C2C ('local') when the section is
disabled
    or in seeding - 404 (task 6.7)."""
    if listing_type == 'local':
        if not c2c_public_posting_enabled():
            raise Http404
    elif not module_enabled('lots'):
        raise Http404


def _target(data):
    """Validated (listing_type, listing_id); garbage or a missing field -> 400; closed section -> 404."""
    serializer = FavoriteTargetSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    listing_type = serializer.validated_data['listing_type']
    _require_lots_for(listing_type)
    return listing_type, serializer.validated_data['listing_id']


def _lookup(listing_type, listing_id):
    """Favorite filter kwargs and the target object (None if it does not exist)."""
    if listing_type == 'local':
        return {'local_listing_id': listing_id}, LocalListing.objects.filter(pk=listing_id).first()
    return {'imported_listing_id': listing_id}, Listing.objects.filter(pk=listing_id).first()


def _params(request):
    """DELETE parameters: query string first (10-Q17), JSON body still accepted for old clients."""
    if 'listing_type' in request.query_params or 'listing_id' in request.query_params:
        return request.query_params
    return request.data if hasattr(request.data, 'get') else {}


class FavoriteListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Favorite.objects.filter(user=request.user).select_related(
            'local_listing',
            'imported_listing__vehicle',
        ).prefetch_related(
            'local_listing__images',
            'imported_listing__vehicle__images',
            Prefetch('local_listing__price_history', queryset=public_prices(), to_attr='public_prices'),
        )
        if not module_enabled('lots'):
            qs = qs.filter(imported_listing__isnull=True)
        if not c2c_public_posting_enabled():
            qs = qs.filter(local_listing__isnull=True)
        # 05-S7 / 05-Q21: paginated; listings that stopped being visible stay in the list as `unavailable`
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        data = FavoriteSerializer(page, many=True, context={'request': request}).data
        return paginator.get_paginated_response(data)

    def post(self, request):
        """Add to favorites. Body: {listing_type: 'local'|'imported', listing_id: <int>}"""
        listing_type, listing_id = _target(request.data)
        kwargs, target = _lookup(listing_type, listing_id)
        # not visible = does not exist for the caller (404, no row): existence of hidden listings is not revealed
        visible = is_local_visible(target) if listing_type == 'local' else is_imported_visible(target, request.user)
        if not visible:
            raise Http404

        try:
            fav, created = Favorite.objects.get_or_create(user=request.user, **kwargs)
        except IntegrityError:
            fav = Favorite.objects.filter(user=request.user, **kwargs).first()
            created = False
        if created:
            record_metric(MetricKey.FAVORITE_ADDED)
            if listing_type == 'local' and is_countable_favorite(request.user, target):
                record_listing_event(listing_id, 'favorite_added')

        return Response(
            FavoriteSerializer(fav, context={'request': request}).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    def delete(self, request):
        """Remove from favorites. Query: ?listing_type=&listing_id= (a JSON body is still accepted)."""
        listing_type, listing_id = _target(_params(request))
        kwargs, target = _lookup(listing_type, listing_id)
        if target is None:
            raise Http404
        deleted, _ = Favorite.objects.filter(user=request.user, **kwargs).delete()
        return Response({'deleted': deleted > 0})


class FavoriteStatusView(PageDataMixin, APIView):
    """Check if current user has favorited a specific listing."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        listing_type, listing_id = _target(request.query_params)
        kwargs, target = _lookup(listing_type, listing_id)
        if target is None:
            raise Http404
        is_favorite = Favorite.objects.filter(user=request.user, **kwargs).exists()
        visible = is_local_visible(target) if listing_type == 'local' else is_imported_visible(target, request.user)
        if not visible and not is_favorite:
            raise Http404  # no existence oracle for hidden listings
        return Response({'is_favorite': is_favorite})
