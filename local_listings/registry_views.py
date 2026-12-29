"""Registrations of an ad's car by the open MVS register (9.62)."""
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from core.modules import module_enabled
from core.throttles import FailOpenScopedRateThrottle
from integrations import mvs_lookup

from .models import LocalListing
from .services import published_ads


def _manages(user, listing):
    return user.is_authenticated and (
        listing.owner_id == user.pk or user.has_perm('local_listings.moderate_locallisting'))


class _RegistryView(APIView):
    throttle_classes = [FailOpenScopedRateThrottle]
    throttle_scope = 'mvs_registry'

    def get_listing(self, pk, *, public):
        """The ad for its owner and moderators; with `public`, an active one for anybody. 404 for the rest."""
        if not module_enabled('mvs_registry'):
            raise Http404
        user = self.request.user
        listings = LocalListing.objects.all()
        if not user.has_perm('local_listings.moderate_locallisting'):
            allowed = Q(pk__in=published_ads().values('pk')) if public else Q(pk__in=[])
            if user.is_authenticated:
                allowed |= Q(owner=user) & ~Q(status=LocalListing.Status.DELETED)
            listings = listings.filter(allowed)
        return get_object_or_404(listings, pk=pk)


class ListingRegistryView(_RegistryView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=['local'], summary='Whether the car in the listing is in the open MVS registry',
        description='No VIN and no operation dates; if the seller hid the VIN - only `verdict` '
                    '(matches, differs, not_found). `available: false` - the listing has no VIN '
                    'or the registry is not yet loaded. 404 - module disabled or listing unavailable.',
        responses={200: OpenApiResponse(description='Registry summary')},
    )
    def get(self, request, pk):
        listing = self.get_listing(pk, public=True)
        manages = _manages(request.user, listing)
        data = mvs_lookup.summary(listing, detailed=manages or listing.show_vin) if listing.vin else None
        if data is None:
            return Response({'available': False})
        return Response({'available': True, 'can_see_operations': manages, **data})


class ListingRegistryOperationsView(_RegistryView):
    permission_classes = [permissions.IsAuthenticated]
    # stricter than the summary: the VIN of any ad is the owner's own input, and this answers with dates
    throttle_scope = 'mvs_registry_operations'

    @extend_schema(
        tags=['local'], summary='All registry operations for the car in my listing',
        description='For the owner and moderator: VIN and operation dates. For others - 404, for anonymous - 401.',
        responses={200: OpenApiResponse(description='VIN and list of operations')},
    )
    def get(self, request, pk):
        listing = self.get_listing(pk, public=False)
        rows = mvs_lookup.operations(listing.vin) if listing.vin else []
        return Response({
            'vin': listing.vin,
            'results': [
                {'date': row.reg_date, 'operation': row.operation, 'make': row.make, 'model': row.model,
                 'year': row.make_year, 'engine_cc': row.engine_cc, 'fuel': row.fuel}
                for row in rows
            ],
        })
