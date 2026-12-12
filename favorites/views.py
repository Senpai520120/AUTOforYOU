from django.db import IntegrityError
from django.db.models import Q
from django.http import Http404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.c2c import c2c_public_posting_enabled
from core.modules import module_enabled
from local_listings.models import LocalListing

from .models import Favorite
from .serializers import FavoriteSerializer


def _require_lots_for(listing_type):
    """Избранное по лотам при LOTS_ENABLED=false - 404 (задача 2.8); по C2C ('local') при выключенном
    разделе и в засеве - 404 (задача 6.7)."""
    if listing_type == 'local':
        if not c2c_public_posting_enabled():
            raise Http404
    elif not module_enabled('lots'):
        raise Http404


class FavoriteListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Favorite.objects.filter(user=request.user).select_related(
            'local_listing',
            'imported_listing__vehicle',
        ).prefetch_related(
            'local_listing__images',
            'imported_listing__vehicle__images',
        )
        if not module_enabled('lots'):
            qs = qs.filter(imported_listing__isnull=True)
        if not c2c_public_posting_enabled():
            qs = qs.filter(local_listing__isnull=True)
        # 4.3a (05-S5): мягко удалённое и заблокированное объявление из избранного исчезает (запись остаётся).
        # чужое - только публичное (active, sold); своё - в любом статусе, кроме удалённого
        public = [LocalListing.Status.ACTIVE, LocalListing.Status.SOLD]
        qs = qs.exclude(local_listing__status=LocalListing.Status.DELETED).filter(
            Q(local_listing__isnull=True) | Q(local_listing__status__in=public) | Q(local_listing__owner=request.user),
        )
        return Response(FavoriteSerializer(qs, many=True).data)

    def post(self, request):
        """Add to favorites. Body: {listing_type: 'local'|'imported', listing_id: <int>}"""
        listing_type = request.data.get('listing_type')
        listing_id = request.data.get('listing_id')
        if listing_type not in ('local', 'imported') or not listing_id:
            return Response({'detail': 'listing_type and listing_id required.'}, status=status.HTTP_400_BAD_REQUEST)
        _require_lots_for(listing_type)

        kwargs = {'user': request.user}
        if listing_type == 'local':
            kwargs['local_listing_id'] = listing_id
        else:
            kwargs['imported_listing_id'] = listing_id

        try:
            fav, created = Favorite.objects.get_or_create(**kwargs)
        except IntegrityError:
            fav = Favorite.objects.filter(**kwargs).first()
            created = False

        return Response(
            FavoriteSerializer(fav).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    def delete(self, request):
        """Remove from favorites. Body: {listing_type, listing_id}"""
        listing_type = request.data.get('listing_type')
        listing_id = request.data.get('listing_id')
        _require_lots_for(listing_type)
        kwargs = {'user': request.user}
        if listing_type == 'local':
            kwargs['local_listing_id'] = listing_id
        else:
            kwargs['imported_listing_id'] = listing_id
        deleted, _ = Favorite.objects.filter(**kwargs).delete()
        return Response({'deleted': deleted > 0})


class FavoriteStatusView(APIView):
    """Check if current user has favorited a specific listing."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        listing_type = request.query_params.get('listing_type')
        listing_id = request.query_params.get('listing_id')
        if not listing_type or not listing_id:
            return Response({'is_favorite': False})
        _require_lots_for(listing_type)
        kwargs = {'user': request.user}
        if listing_type == 'local':
            kwargs['local_listing_id'] = listing_id
        else:
            kwargs['imported_listing_id'] = listing_id
        return Response({'is_favorite': Favorite.objects.filter(**kwargs).exists()})
