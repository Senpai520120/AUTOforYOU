"""Receiving frontend errors (task 7.6, 08-Q17): error.tsx, global-error.tsx and SSR (instrumentation.ts).

No session and no CSRF (it changes nothing in the DB), client_errors limit per IP, body up to 4 KB.
The stack and user data are not accepted; the text goes through scrub, the path without query.
"""
from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers, status
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from core.logging_filters import scrub
from core.monitoring import capture_message
from core.throttles import MIN_INTERNAL_SSR_KEY_LENGTH, is_internal_ssr_request

MAX_BODY_BYTES = 4096


class ClientErrorSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=500)
    digest = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    path = serializers.CharField(max_length=300, required=False, allow_blank=True, default='')
    component = serializers.ChoiceField(choices=['frontend', 'frontend-ssr'], default='frontend')

    def validate_path(self, value):
        return value.split('?', 1)[0].split('#', 1)[0]


class _SizeLimitedJSONParser(JSONParser):
    def parse(self, stream, media_type=None, parser_context=None):
        request = (parser_context or {}).get('request')
        try:
            length = int(request.META.get('CONTENT_LENGTH') or 0) if request is not None else 0
        except (TypeError, ValueError):
            length = 0  # non-numeric header: the size is checked by reading the stream below
        if length > MAX_BODY_BYTES:
            from rest_framework.exceptions import ParseError
            raise ParseError('Тіло запиту завелике.')
        data = stream.read(MAX_BODY_BYTES + 1) if stream is not None else b''
        if len(data) > MAX_BODY_BYTES:
            from rest_framework.exceptions import ParseError
            raise ParseError('Тіло запиту завелике.')
        import io
        return super().parse(io.BytesIO(data), media_type, parser_context)


def _is_ssr_request(request) -> bool:
    """True if a "frontend-ssr" report really comes from the Next server.

    With INTERNAL_SSR_KEY configured the key decides; otherwise the old heuristic: the SSR client talks to the
    backend directly, so the request has no X-Forwarded-For (nginx always adds it).
    """
    if len(getattr(settings, 'INTERNAL_SSR_KEY', '') or '') >= MIN_INTERNAL_SSR_KEY_LENGTH:
        return is_internal_ssr_request(request)
    return not request.META.get('HTTP_X_FORWARDED_FOR')


@extend_schema(
    tags=['monitoring'],
    summary='Frontend error report',
    description='204 for valid data, even if monitoring is disabled. client_errors limit per IP, body up to 4 KB.',
    request=ClientErrorSerializer,
    responses={204: None, 400: None, 429: None},
)
class ClientErrorView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []  # no cookie session: no CSRF needed, the user is not identified
    parser_classes = [_SizeLimitedJSONParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'client_errors'

    def post(self, request):
        serializer = ClientErrorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        # frontend-ssr sends only from Next inside the network (backend:8000, without nginx and X-Forwarded-For).
        # A request through nginx (with XFF) cannot pass itself off as SSR.
        component = data['component']
        if component == 'frontend-ssr' and not _is_ssr_request(request):
            component = 'frontend'
        capture_message(
            f'Frontend error: {scrub(data["message"])}',
            level='error',
            extra={'component': component, 'path': scrub(data['path']), 'digest': data['digest']},
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
