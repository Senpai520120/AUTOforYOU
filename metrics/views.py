from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from core.throttles import is_internal_ssr_request

from .serializers import AgentVisitSerializer, MetricEventSerializer
from .services import record_metric


@extend_schema(
    tags=['metrics'],
    summary='Client-side counter event',
    description='Only the public keys: page visits, clicks and lead form events. No personal data; IP and user-agent '
        'are not stored. 204 with no body.',
    request=MetricEventSerializer,
    responses={204: None, 400: None, 429: None},
)
class MetricEventView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []  # no session and no CSRF; the user is not identified
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'metrics_event'

    def post(self, request):
        serializer = MetricEventSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        record_metric(serializer.validated_data['key'])
        return Response(status=status.HTTP_204_NO_CONTENT)


class IsInternalSsr(permissions.BasePermission):
    def has_permission(self, request, view):
        return is_internal_ssr_request(request)


@extend_schema(exclude=True)
class AgentVisitView(APIView):
    """Agent traffic counter (12.6), called by the Next.js proxy with the internal key; nginx strips that header."""
    permission_classes = [IsInternalSsr]
    authentication_classes = []
    throttle_classes = []  # every call comes from one container address and carries the key

    def post(self, request):
        serializer = AgentVisitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        record_metric(serializer.validated_data['key'])
        return Response(status=status.HTTP_204_NO_CONTENT)
