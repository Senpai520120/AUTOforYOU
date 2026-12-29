"""9.22: CSV import of a verified dealer and the submission of the drafts it creates.

All routes live under /api/v1/local/, so a closed private catalogue answers 404 for them too.
"""
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from users.permissions import IsVerifiedDealer

from .csv_import import OK, read_file, run_import, template_csv
from .serializers import LocalListingOwnerSerializer
from .submission import SUBMIT_PERMISSIONS, SUBMIT_THROTTLES, submit_draft, submit_ready_drafts
from .throttles import enforce_throttles

CONFIRM_NEEDED = 'Без цієї відмітки чернетки не створюються.'


class ImportFileSerializer(serializers.Serializer):
    file = serializers.FileField(allow_empty_file=True, error_messages={'required': 'Оберіть CSV-файл.'})


class ImportCreateSerializer(ImportFileSerializer):
    """The declarations of the ordinary form, given once for all rows of the file."""
    agreed_to_rules = serializers.BooleanField(default=False)
    legal_confirmed = serializers.BooleanField(default=False)

    def validate(self, attrs):
        missing = {name: [CONFIRM_NEEDED] for name in ('agreed_to_rules', 'legal_confirmed') if not attrs[name]}
        if missing:
            raise serializers.ValidationError(missing)
        return attrs


class ImportRowErrorSerializer(serializers.Serializer):
    column = serializers.CharField(allow_blank=True)
    message = serializers.CharField()


class ImportRowSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    title = serializers.CharField(allow_blank=True)
    status = serializers.ChoiceField(choices=['ok', 'duplicate', 'error'])
    errors = ImportRowErrorSerializer(many=True)
    listing_id = serializers.IntegerField(allow_null=True)


class ImportResultSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    ok = serializers.IntegerField()
    unknown_columns = serializers.ListField(child=serializers.CharField())
    rows = ImportRowSerializer(many=True)


class _ImportView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsVerifiedDealer, *SUBMIT_PERMISSIONS]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'listing_import'

    def import_file(self, request, serializer_class, *, dry_run):
        serializer = serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        rows, unknown = read_file(serializer.validated_data['file'])
        # a check has no tick boxes yet: it answers what is wrong with the file itself
        confirmations = {'agreed_to_rules': True, 'legal_confirmed': True}
        results = run_import(request.user, rows, confirmations=confirmations, dry_run=dry_run)
        return Response({
            'total': len(results), 'ok': sum(row['status'] == OK for row in results),
            'unknown_columns': unknown, 'rows': results,
        })


class ImportCheckView(_ImportView):
    @extend_schema(tags=['local'], summary='Перевірити CSV з оголошеннями (нічого не зберігає)',
                   request=ImportFileSerializer, responses=ImportResultSerializer)
    def post(self, request):
        return self.import_file(request, ImportFileSerializer, dry_run=True)


class ImportCreateView(_ImportView):
    @extend_schema(tags=['local'], summary='Create drafts from a CSV (only the rows without errors)',
                   request=ImportCreateSerializer, responses=ImportResultSerializer)
    def post(self, request):
        return self.import_file(request, ImportCreateSerializer, dry_run=False)


class ImportTemplateView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsVerifiedDealer]

    @extend_schema(tags=['local'], summary='CSV template for uploading ads',
                   responses={(200, 'text/csv'): OpenApiTypes.STR})
    def get(self, request):
        response = HttpResponse(template_csv(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="autoforyou-listings.csv"'
        return response


class SubmitDraftView(APIView):
    permission_classes = [permissions.IsAuthenticated, *SUBMIT_PERMISSIONS]
    throttle_classes = [UserRateThrottle, *SUBMIT_THROTTLES]

    def check_throttles(self, request):
        enforce_throttles(self.get_throttles(), request, self)

    @extend_schema(tags=['local'], summary='Надіслати чернетку на модерацію', request=None,
                   responses=LocalListingOwnerSerializer)
    def post(self, request, pk):
        listing = submit_draft(request.user, pk)
        return Response(LocalListingOwnerSerializer(listing, context={'request': request}).data)


class SubmitReadySerializer(serializers.Serializer):
    after = serializers.IntegerField(required=False, default=0, min_value=0)


class _SubmitRowSerializer(serializers.Serializer):
    listing_id = serializers.IntegerField()
    title = serializers.CharField()
    status = serializers.ChoiceField(choices=['ok', 'error'])
    message = serializers.CharField(allow_blank=True)


class SubmitReadyResultSerializer(serializers.Serializer):
    rows = _SubmitRowSerializer(many=True)
    next_after = serializers.IntegerField()
    remaining = serializers.IntegerField()


class SubmitReadyDraftsView(APIView):
    """Every row passes the submission rates inside, so the request itself has only the general one."""
    permission_classes = [permissions.IsAuthenticated, IsVerifiedDealer, *SUBMIT_PERMISSIONS]
    throttle_classes = [UserRateThrottle]

    @extend_schema(tags=['local'], summary='Надіслати всі готові чернетки на модерацію (пачкою)',
                   request=SubmitReadySerializer, responses=SubmitReadyResultSerializer)
    def post(self, request):
        serializer = SubmitReadySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(submit_ready_drafts(request.user, serializer.validated_data['after']))
