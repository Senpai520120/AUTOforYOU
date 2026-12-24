from django.conf import settings
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .kinds import available_kinds
from .models import SavedSearch
from .serializers import SavedSearchSerializer


class AnyKindOpen(BasePermission):
    """404 for everyone, anonymous included, while no catalog with saved searches is open."""

    def has_permission(self, request, view):
        if not available_kinds():
            raise NotFound()
        return True


def _own_searches(user):
    return SavedSearch.objects.filter(user=user, kind__in=available_kinds())


class SavedSearchListView(APIView):
    permission_classes = [AnyKindOpen, IsAuthenticated]
    serializer_class = SavedSearchSerializer
    pagination_class = PageNumberPagination

    @extend_schema(responses=SavedSearchSerializer(many=True))
    def get(self, request):
        # 05-Q21: paginated list (DRF default pagination: count / next / previous / results)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(_own_searches(request.user), request, view=self)
        return paginator.get_paginated_response(SavedSearchSerializer(page, many=True).data)

    @extend_schema(request=SavedSearchSerializer, responses={201: SavedSearchSerializer})
    def post(self, request):
        sr = SavedSearchSerializer(data=request.data, context={'request': request})
        sr.is_valid(raise_exception=True)
        obj = sr.save(user=request.user)
        return Response(SavedSearchSerializer(obj).data, status=status.HTTP_201_CREATED)


class SavedSearchConfigView(APIView):
    """GET /saved-searches/config/: texts and limits for the UI instead of hard-coded copies (10-C6)."""
    permission_classes = [AnyKindOpen, IsAuthenticated]

    def get(self, request):
        return Response({
            'schedule_text': settings.SAVED_SEARCH_SCHEDULE_TEXT,
            'max_per_user': settings.SAVED_SEARCH_MAX_PER_USER,
            'lot_schedule_text': (
                f'Нові лоти перевіряються кожні {settings.LOT_ALERTS_INTERVAL_MINUTES} хв. '
                f'Ліміт повідомлень на добу: {settings.LOT_ALERTS_MAX_PER_DAY}.'),
        })


class SavedSearchDetailView(APIView):
    permission_classes = [AnyKindOpen, IsAuthenticated]

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        obj = get_object_or_404(_own_searches(request.user), pk=pk)
        obj.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=SavedSearchSerializer(partial=True), responses=SavedSearchSerializer)
    def patch(self, request, pk):
        obj = get_object_or_404(_own_searches(request.user), pk=pk)
        sr = SavedSearchSerializer(obj, data=request.data, partial=True, context={'request': request})
        sr.is_valid(raise_exception=True)
        sr.save()
        return Response(SavedSearchSerializer(obj).data)
