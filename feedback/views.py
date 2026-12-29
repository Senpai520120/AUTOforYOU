import logging
from collections.abc import Mapping

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from core.throttles import FailOpenScopedRateThrottle, _alert_once, cache_errors
from integrations.captcha import HONEYPOT_FIELD, require_captcha

from .serializers import ContactMessageCreateSerializer
from .services import create_message

logger = logging.getLogger(__name__)

CACHE_DOWN = {'detail': 'Тимчасово недоступно, спробуйте пізніше'}


@extend_schema(
    tags=['feedback'], summary='Feedback form',
    description='Guest or logged-in user. Order: throttle, honeypot (filled in: silent 204 without a record), captcha '
                '(400 captcha_failed), fields. The response has no data; '
                'the submission cannot be read through the API.',
    request=ContactMessageCreateSerializer,
    responses={204: None, 400: OpenApiResponse(description='Field error or captcha_failed'),
               429: OpenApiResponse(description='Request limit'),
               503: OpenApiResponse(description='Cache unavailable, captcha cannot be checked')},
)
class ContactMessageCreateView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [FailOpenScopedRateThrottle]
    throttle_scope = 'feedback'

    def post(self, request):
        data = request.data
        if not isinstance(data, Mapping):
            raise ValidationError({'non_field_errors': ['Очікується JSON-обʼєкт.']})
        if data.get(HONEYPOT_FIELD):
            logger.warning('feedback.honeypot_hit')
            return Response(status=status.HTTP_204_NO_CONTENT)
        try:
            require_captcha(request, data, point='feedback')
        except cache_errors() as exc:
            # As for leads (10.16): the throttle fails open, the captcha does not.
            logger.warning('feedback.captcha_cache_down (%s)', type(exc).__name__)
            _alert_once()
            return Response(CACHE_DOWN, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        serializer = ContactMessageCreateSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        create_message(request.user, serializer.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)
